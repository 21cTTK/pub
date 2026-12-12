"""Capture a private snapshot, hand off a review and pin the chosen approval."""
import os
from pathlib import Path
import tempfile

import pubtext
from pubaudit import save
from pubcore import DEV, PubError, last_delivery, target_of
from pubfs import atomic_write, digest, regular, sync_dir
from pubgit import active_operation, blob, branch, entry, git, oid, output, ref, store_blob


def text_bytes(data, name):
    try:
        pubtext.unpack(data)
    except ValueError as error:
        raise PubError(f"{name}: {error}") from error
    return data


def checked_staging(audit):
    """Reject unfinished work and return whether the index has staged changes."""
    operation = active_operation(audit)
    if operation:
        raise PubError(f"{operation}: finish or abort the Git operation first. The review stays open.")

    # One read-only status covers conflicts, untracked files and both sides
    # of the index. With renames disabled each NUL record starts with XY.
    status = output(audit, "--no-optional-locks", "status", "--porcelain=v1", "-z",
                    "--no-renames", "--untracked-files=normal", "--ignore-submodules=none")
    codes = {record[:2] for record in status.split(b"\0") if record}
    if codes.intersection({b"DD", b"AU", b"UD", b"UA", b"DU", b"AA", b"UU"}):
        raise PubError("Resolve and stage the conflicted paths before continuing.")
    if any(code[1:] != b" " for code in codes):
        raise PubError("Unstaged or untracked changes. Inspect git status and stage or restore them.")
    return bool(codes)


def snapshot(m, state, source):
    """Return the old dev tip and immutable input commit, reusing identical bytes."""
    old = ref(m.audit, DEV)
    if old != state["source_head"]:
        raise PubError(f"dev moved since the last capture (expected {state['source_head']}, found {old}). "
                       "Preserve any independent work and restore the recorded dev tip to resume.")
    filename = state["file"]
    raw = store_blob(m.audit, source)
    if old and entry(m.audit, old, filename)[1] == raw:
        return old, old
    record = b"100644 blob " + raw.encode() + b"\t" + os.fsencode(filename) + b"\0"
    tree = oid(m.audit, "mktree", "-z", data=record)
    parents = ["-p", old] if old else []
    commit = oid(m.audit, "-c", "user.name=pub", "-c", "user.email=pub@localhost",
                 "commit-tree", tree, *parents, "-m", f"Capture {m.name}")
    return old, commit


def import_source(m, state, source_path):
    if checked_staging(m.audit):
        raise PubError("The audit index already has changes. Save them before starting a new review.")
    source = text_bytes(regular(source_path), m.source)
    m.dest.parent.mkdir(parents=True, exist_ok=True)
    before = regular(m.dest, optional=True)
    latest = last_delivery(m, state) or {}
    old, commit = snapshot(m, state, source)
    previous = store_blob(m.audit, before) if before is not None else None

    # Both objects must survive GC before the journal can reference them.
    pins = [f"update refs/pub/inputs/{commit} {commit}"]
    if previous:
        pins.append(f"update refs/pub/before/{previous} {previous}")
    git(m.audit, "update-ref", "--stdin", data=("\n".join(pins) + "\n").encode())
    state["pending"] = {
        "phase": "PREPARING", "original": m.name, "edition": m.edition,
        "destination": m.relative, "file": state["file"], "source": commit,
        "source_old": old, "base": latest.get("source"),
        "release_base": latest.get("approved"), "before": previous,
    }
    save(m, state)


def edition_checkout(m, p):
    """Start from the last delivery, preserving a conventional branch that has moved."""
    audit = m.audit
    release = p["release_base"]
    name = "refs/heads/" + m.release
    tip = ref(audit, name)
    if not release and not tip:
        if branch(audit) != name:
            git(audit, "switch", "-q", "--orphan", m.release)
        return None
    if release and tip and tip != release:
        if branch(audit) or ref(audit, "HEAD") != release:
            git(audit, "checkout", "-q", "--no-overwrite-ignore", "--detach", release)
        return release
    if not tip:
        git(audit, "checkout", "-q", "--no-overwrite-ignore", "-b", m.release, release)
    elif branch(audit) != name:
        git(audit, "checkout", "-q", "--no-overwrite-ignore", m.release)
    return release or tip


def advance_source(m, state):
    """A retry may find dev already advanced to the pinned snapshot."""
    p = state["pending"]
    tip = ref(m.audit, DEV)
    if tip != p["source"]:
        if tip != p["source_old"]:
            raise PubError("dev changed during capture. Preserve the branch and restore its recorded tip.")
        git(m.audit, "update-ref", DEV, p["source"], tip or "0" * len(p["source"]))
    state["source_head"] = p["source"]


def merge_candidate(m, p):
    """Return file mode, candidate bytes and the (stage, blob) index entries."""
    mode, incoming = entry(m.audit, p["source"], p["file"])
    if p["release_base"] is None:
        return mode, blob(m.audit, incoming), [(0, incoming)]
    mode, ours = entry(m.audit, p["release_base"], p["file"])
    if p["source"] == p["base"] or incoming == ours:
        return mode, blob(m.audit, ours), [(0, ours)]
    _, base = entry(m.audit, p["base"], p["file"])
    if base in (ours, incoming):
        # A byte-identical side needs no text conversion or merge process.
        chosen = incoming if base == ours else ours
        return mode, blob(m.audit, chosen), [(0, chosen)]

    theirs = blob(m.audit, incoming)
    versions = [pubtext.unpack(data) for data in (blob(m.audit, ours), blob(m.audit, base), theirs)]
    ours_bom, base_bom, incoming_bom = [bom for _, bom in versions]
    chosen_bom = incoming_bom if ours_bom == base_bom else ours_bom
    with tempfile.TemporaryDirectory(dir=m.state_dir) as d:
        paths = [Path(d) / n for n in ("approved", "previous-private", "incoming-private")]
        for path, (contents, _) in zip(paths, versions):
            path.write_bytes(contents)
        result = git(m.audit, "merge-file", "-p", "-L", "approved", "-L", "previous-private",
                     "-L", "incoming-private", "--", *paths, ok=range(128))
    conflicts = [(1, base), (2, ours), (3, incoming)]
    try:
        candidate = pubtext.pack(result.stdout, chosen_bom)
    except UnicodeError:
        # Mixed encodings need an author's choice. Every raw version remains in the index.
        return mode, theirs, conflicts
    if result.returncode or len({ours_bom, base_bom, incoming_bom}) == 3:
        return mode, candidate, conflicts
    return mode, candidate, [(0, store_blob(m.audit, candidate))]


def write_index(m, p, starting_tree, mode, stages):
    """Prepare a separate index without disturbing the author's live staging area."""
    index = m.state_dir / "next-index"
    index.unlink(missing_ok=True)
    git(m.audit, "read-tree", starting_tree or "--empty", index_file=index)
    name = os.fsencode(p["file"])
    records = [b"0 " + b"0" * len(p["source"]) + b"\t" + name]
    records.extend(f"{mode} {obj} {stage}\t".encode() + name for stage, obj in stages)
    git(m.audit, "update-index", "-z", "--index-info", index_file=index, data=b"\0".join(records) + b"\0")
    with index.open("rb") as fd:
        os.fsync(fd.fileno())


def prepare_candidate(m, state):
    p = state["pending"]
    if checked_staging(m.audit):
        raise PubError("The audit index changed during preparation. Preserve it before retrying.")
    starting_tree = edition_checkout(m, p)
    advance_source(m, state)
    mode, content, stages = merge_candidate(m, p)
    work = m.audit / p["file"]
    old_work = regular(work, optional=True)
    entries = output(m.audit, "ls-files", "--stage", "-z")
    name = os.fsencode(p["file"])
    if old_work is not None and not any(record.partition(b"\t")[2] == name for record in entries.split(b"\0")):
        raise PubError(f"An existing audit file occupies {work}")

    write_index(m, p, starting_tree, mode, stages)
    atomic_write(m.state_dir / "next-file", content, 0o755 if mode == "100755" else 0o644)
    p.update(phase="HANDOFF", work_before=digest(old_work), index_before=digest(entries))
    save(m, state)


def handoff(m, state):
    """Each rename consumes its payload so retries preserve later author edits."""
    p = state["pending"]
    candidate = m.state_dir / "next-file"
    if candidate.exists():
        work = m.audit / p["file"]
        if digest(regular(work, optional=True)) != p["work_before"]:
            raise PubError(f"The audit file changed before handoff. Preserve your edit and restore {work}.")
        os.replace(candidate, work)
        sync_dir(m.audit)
        sync_dir(m.state_dir)
    index = m.state_dir / "next-index"
    if index.exists():
        if digest(output(m.audit, "ls-files", "--stage", "-z")) != p["index_before"]:
            raise PubError("The audit index changed before handoff. Preserve it and restore its starting entries.")
        os.replace(index, m.audit / ".git/index")
        sync_dir(m.audit / ".git")
        sync_dir(m.state_dir)
    p["phase"] = "REVIEWING"
    save(m, state)


def prepare(m, state):
    if state["pending"]["phase"] == "PREPARING":
        prepare_candidate(m, state)
    if state["pending"]["phase"] == "HANDOFF":
        handoff(m, state)


def approval_target(m, current_branch):
    """Detach a generated approval from dev or another edition's release branch."""
    if not current_branch or current_branch == DEV:
        return "HEAD"
    if current_branch.startswith("refs/heads/rls/") and current_branch != "refs/heads/" + m.release:
        return "HEAD"
    return current_branch


def select_approval(m, state):
    p = state["pending"]
    audit = m.audit
    staged = checked_staging(audit)
    head = ref(audit, "HEAD")
    current_branch = branch(audit)

    # Validate the exact immutable tree once, before creating any commit.
    tree = oid(audit, "write-tree") if staged else head
    _, candidate_blob = entry(audit, tree, p["file"])
    selected_bytes = text_bytes(blob(audit, candidate_blob), p["file"])
    if regular(audit / p["file"], optional=True) != selected_bytes:
        raise PubError("Unstaged mapped file changes. Stage or restore the file before continuing.")
    if staged:
        parents = ["-p", head] if head else []
        chosen = oid(audit, "commit-tree", tree, *parents, "-m", f"Approve {m.relative}")
        move = approval_target(m, current_branch)
    else:
        chosen, move = head, None
    target = m.target
    if ref(audit, m.approval_ref(chosen)) or any(
            target_of(r) == target and r["approved"] == chosen for r in state["history"]):
        raise PubError(f"Already approved for {m.relative}: {chosen}. For unchanged bytes, create an empty commit.")

    git(audit, "update-ref", "refs/pub/candidates/" + chosen, chosen)
    p.update(phase="APPROVING", approved=chosen, move=move, old_head=head, checked_branch=current_branch)
    save(m, state)


def pin_approval(m, state):
    """Move candidate to permanent approval and update compatible heads atomically."""
    p = state["pending"]
    chosen = p["approved"]
    pin = m.approval_ref(chosen)
    if not ref(m.audit, pin):
        commands = [f"create {pin} {chosen}", f"delete refs/pub/candidates/{chosen} {chosen}"]
        move = p["move"]
        # An author who moved HEAD after an interrupted approval keeps that move.
        if move and (move != "HEAD" or branch(m.audit) == p["checked_branch"]) and ref(m.audit, move) == p["old_head"]:
            if move == "HEAD":
                commands.append("option no-deref")
            commands.append(f"update {move} {chosen} " + (p["old_head"] or "0" * len(chosen)))
        release = "refs/heads/" + m.release
        if p["release_base"] is None and move != release and ref(m.audit, release) is None:
            commands.append(f"create {release} {chosen}")
        git(m.audit, "update-ref", "--stdin", data=os.fsencode("\n".join(commands) + "\n"))
    p["phase"] = "DELIVERING"
    save(m, state)

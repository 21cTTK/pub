"""Deliver one immutable approval and retain any competing public edit."""
import ctypes
import difflib
import errno
import os
from pathlib import Path
import stat
import sys
import tempfile

from pubaudit import save
from pubcore import MANIFEST, SLOT_PREFIX, PubError
from pubfs import regular, sync_dir
from pubgit import blob, entry, git_dir, ignored_paths, private_path
from pubmanifest import mappings
from pubparents import audit_inventory, parents_for


def exchange(left, right):
    """Swap files atomically. A regular rename would discard a competing edit."""
    libc = ctypes.CDLL(None, use_errno=True)
    if hasattr(libc, "renameat2"):
        result = libc.renameat2(-100, os.fsencode(left), -100, os.fsencode(right), 2)
    elif hasattr(libc, "renamex_np"):
        result = libc.renamex_np(os.fsencode(left), os.fsencode(right), 2)
    else:
        raise PubError("This filesystem needs atomic rename exchange to replace an existing destination.")
    if result:
        code = ctypes.get_errno()
        if code in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP, errno.EXDEV):
            raise PubError("The destination filesystem must support atomic rename exchange.")
        raise OSError(code, os.strerror(code), str(right))
    sync_dir(left.parent)
    if right.parent != left.parent:
        sync_dir(right.parent)


def fingerprint(path):
    info = path.lstat()
    return [info.st_dev, info.st_ino]


def changed(m, before, current):
    lines = difflib.diff_bytes(difflib.unified_diff, (before or b"").splitlines(True),
                               (current or b"").splitlines(True), b"public at review start", b"public now")
    for line in lines:
        print(line.decode("utf-8", "backslashreplace").rstrip("\n"), file=sys.stderr)
    raise PubError(f"Export paused: {m.relative} changed during review. Save the intervening edit, "
                   "restore the starting contents (or absence), then retry --continue.")


def public_contents(m):
    try:
        return regular(m.dest, optional=True)
    except (OSError, PubError) as error:
        raise PubError(f"Export paused: {m.relative} cannot be read as a regular file. Preserve it "
                       "and restore the starting destination before retrying.") from error


def protected_paths(root):
    """Collect file and directory probes for a proposed public .gitignore."""
    inventory = audit_inventory(root, parents_for(root))
    targets = mappings(root, inventory=inventory).values()
    files = {root / MANIFEST}
    for directory in {m.dest.parent for m in targets}:
        files.add(directory / (SLOT_PREFIX + "probe.git"))
        # An existing randomized slot can contain an independent public edit.
        files.update(directory.glob(SLOT_PREFIX + "*.git"))
    files.update(source.resolve() for source in {m.source for m in targets})
    audits = set(inventory) | {m.audit for m in targets}
    return sorted((path.relative_to(root), directory)
                  for paths, directory in ((files, False), (audits, True))
                  for path in paths if path.is_relative_to(root))


def check_new_ignore_rules(m, approved):
    """Evaluate the proposed .gitignore in isolation before making it public."""
    if m.dest.name != ".gitignore":
        return
    checks = protected_paths(m.root)
    with tempfile.TemporaryDirectory(dir=m.state_dir) as tmp:
        model = Path(tmp)
        for directory in {d for path, _ in checks for d in path.parents}:
            (model / directory).mkdir(parents=True, exist_ok=True)
            ignore = m.root / directory / ".gitignore"
            data = approved if ignore == m.dest else regular(ignore, optional=True)
            if data is not None:
                (model / directory / ".gitignore").write_bytes(data)

        probes = {"./" + str(path) + ("/" if directory else ""): path for path, directory in checks}
        covered = ignored_paths(model, probes, git_directory=git_dir(m.root))
        for probe, path in probes.items():
            if probe not in covered:
                raise PubError(f"The approved .gitignore would expose {path}. Protect it in Git's "
                               "local exclude file and retry the pending delivery.")


def allocate_slot(m, state, mode):
    """Persist a reservation before any approved bytes reach the public directory."""
    fd, name = tempfile.mkstemp(dir=m.dest.parent, prefix=SLOT_PREFIX, suffix=".git")
    path = Path(name)
    with os.fdopen(fd, "wb") as handle:
        info = os.fstat(handle.fileno())
        inode = [info.st_dev, info.st_ino]
        try:
            private_path(m.root, path)
        except BaseException:
            if fingerprint(path) == inode:
                path.unlink()
            raise
        state["pending"].update(phase="WRITING", slot=path.name, slot_inode=inode, mode=mode)
        sync_dir(path.parent)
        # A failed save may already have installed the journal. Retain its slot.
        save(m, state)


def delivery_slot(m, p):
    name = p["slot"]
    if Path(name).name != name or not name.startswith(SLOT_PREFIX) or not name.endswith(".git"):
        raise PubError("Invalid delivery slot in the audit journal")
    path = m.dest.parent / name
    private_path(m.root, path)
    return path


def write_slot(m, state, path, approved):
    p = state["pending"]
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "wb") as handle:
        info = os.fstat(handle.fileno())
        if [info.st_dev, info.st_ino] != p["slot_inode"] or not stat.S_ISREG(info.st_mode):
            raise PubError(f"The reserved delivery file changed. Preserve it at {path} before recovery.")
        handle.truncate(0)
        handle.write(approved)
        handle.flush()
        os.fchmod(handle.fileno(), p["mode"])
        os.fsync(handle.fileno())
    p["phase"] = "INSTALLING"
    save(m, state)


def publish_slot(m, slot, inode, approved, before):
    """Install without overwriting an unseen edit, even on first publication."""
    current = public_contents(m)
    # On an interrupted exchange the slot already holds the displaced inode.
    if fingerprint(slot) != inode or current == approved:
        return
    if current != before:
        changed(m, before, current)
    check_new_ignore_rules(m, approved)
    if before is not None:
        exchange(slot, m.dest)
        return
    try:
        os.link(slot, m.dest)
        sync_dir(m.dest.parent)
    except FileExistsError:
        current = public_contents(m)
        if current != approved:
            changed(m, before, current)


def verify_displaced(m, state, slot, before):
    p = state["pending"]
    try:
        displaced = regular(slot)
    except (OSError, PubError):
        displaced = None
    if displaced == before:
        return
    # Roll back a last-instant edit if our installed inode is still there.
    # Otherwise keep the competing edit at the slot for manual recovery.
    if m.dest.exists() and fingerprint(m.dest) == p["slot_inode"]:
        exchange(slot, m.dest)
    p["phase"] = "DELIVERING"
    save(m, state)
    raise PubError(f"Export paused: a concurrent public edit was preserved. Inspect "
                   f"{m.dest} and {slot}, then restore the starting destination to retry.")


def verify_destination(m, state, approved, before):
    current = public_contents(m)
    if current != approved:
        state["pending"]["phase"] = "DELIVERING"
        save(m, state)
        changed(m, before, current)


def install(m, state, slot, approved, before):
    p = state["pending"]
    publish_slot(m, slot, p["slot_inode"], approved, before)
    if before is not None and fingerprint(slot) != p["slot_inode"]:
        verify_displaced(m, state, slot, before)
    verify_destination(m, state, approved, before)
    p.update(phase="CLEANUP", cleanup_inode=fingerprint(slot))
    save(m, state)


def cleanup(m, state, slot, approved, before):
    p = state["pending"]
    if os.path.lexists(slot) and fingerprint(slot) == p["cleanup_inode"]:
        expected = approved if p["cleanup_inode"] == p["slot_inode"] else before
        if regular(slot, optional=True) == expected:
            slot.unlink()
            sync_dir(slot.parent)
        else:
            print(f"An independent edit was preserved at {slot}.", file=sys.stderr)
    verify_destination(m, state, approved, before)


def record_delivery(m, state):
    """Only a verified delivery may advance this edition's baseline."""
    p = state["pending"]
    receipt = {key: p[key] for key in ("original", "edition", "destination", "source", "approved", "file")}
    receipt["phase"] = "DELIVERED"
    state["history"].append(receipt)
    state["pending"] = None
    save(m, state)
    print(f"Delivered {receipt['approved']} to {m.relative}")


def deliver(m, state):
    """Resume from the journal, using only pinned bytes throughout."""
    p = state["pending"]
    mode, obj = entry(m.audit, p["approved"], p["file"])
    approved = blob(m.audit, obj)
    before = blob(m.audit, p["before"]) if p["before"] is not None else None
    try:
        m.guard()
    except PubError as error:
        raise PubError(f"Export paused: {error}") from error

    if p["phase"] == "DELIVERING":
        current = public_contents(m)
        if current == approved:
            return record_delivery(m, state)
        if current != before:
            changed(m, before, current)
        check_new_ignore_rules(m, approved)
        perms = 0o755 if mode == "100755" else 0o644
        if current is not None:
            perms = stat.S_IMODE(m.dest.stat().st_mode) & 0o777
        m.dest.parent.mkdir(parents=True, exist_ok=True)
        allocate_slot(m, state, perms)

    slot = delivery_slot(m, p)
    if p["phase"] == "WRITING":
        write_slot(m, state, slot, approved)
    if p["phase"] == "INSTALLING":
        install(m, state, slot, approved, before)
    if p["phase"] != "CLEANUP":
        raise PubError(f"Unexpected delivery phase: {p['phase']}")
    cleanup(m, state, slot, approved, before)
    record_delivery(m, state)

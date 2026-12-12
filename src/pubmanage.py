"""Initialize a public checkout, configure discovery, or remove its publication state."""
from dataclasses import dataclass
import json
import os
import re
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import tomllib
import uuid

from pubcore import MANIFEST, SLOT_PREFIX, PubError
from pubfs import atomic_write, digest, regular, sync_dir
from pubgit import ignored_paths, output, private_path, private_paths, verify_audit
from pubparents import (audit_identity, audit_inventory, guard_audits, normalize, parent_path, parents_for,
                        path_arg, save_parents)

TEMPLATE = b"""# Replace this example with the Original and destinations you want to publish.
[[file]]
name = "notes"
src = "~/private/notes.md"

    [[file.edition]]
    name = "default"
    dst = "articles/notes.md"
"""
LEGACY = "publish.toml"


def initialized(root):
    path = root / MANIFEST
    if not path.is_file() or path.is_symlink():
        raise PubError(f"Run pub init in {root} first")
    private_path(root, path)


def change_parents(root, cwd, action, values):
    initialized(root)
    current = parents_for(root)
    if action == "ls":
        print(*current, sep="\n")
        return
    paths = [parent_path(cwd, v) for v in values]
    if action == "rm":
        if any(p not in current for p in paths):
            raise PubError("Unregistered audit parent. See pub audit-parent ls.")
        chosen = [p for p in current if p not in paths] or [root]
    else:
        chosen = normalize((current if action == "add" else []) + paths)
    install_parents(root, chosen)


def install_parents(root, parents):
    for path in parents:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    save_parents(root, parents)
    print("Audit parents")
    print(*parents, sep="\n")


def ask_parents(cwd, current):
    print("Current audit parents: " + ", ".join(map(str, current)), file=sys.stderr)
    print("Enter one audit parent per line. A blank line keeps the list or finishes your new list.", file=sys.stderr)
    paths = []
    while True:
        print("Audit parent: ", end="", file=sys.stderr, flush=True)
        line = sys.stdin.readline()
        if not line or not line.strip():
            return normalize(paths or current)
        paths.append(parent_path(cwd, line.strip()))


def migrate_mapping(raw, spec):
    """Keep v1 values and comments while generating indented edition tables."""
    originals = spec.get("file", [])
    has_hints = any("audit_parent" in item for item in originals)
    for item in originals:
        item.pop("audit_parent", None)
    obsolete = rb"^\s*(?:audit_parent|'audit_parent'|\"audit_parent\")\s*="
    clean = raw
    if has_hints:
        clean = b"".join(line for line in raw.splitlines(keepends=True) if not re.match(obsolete, line))
    if tomllib.loads(clean.decode("utf-8")) != spec:
        raise PubError(f"Could not migrate this {LEGACY} layout. Preserve it and create {MANIFEST} manually.")
    lines = []
    edition = False
    for line in clean.splitlines(keepends=True):
        stripped = line.lstrip(b" \t")
        if stripped.startswith(b"["):
            edition = bool(re.match(rb"\[\[\s*file\s*\.\s*edition\s*\]\]\s*(?:#|$)", stripped))
        if edition and line == stripped and (line.startswith(b"[[") or re.match(rb"(?:name|dst)\s*=", line)):
            line = b"    " + line
        lines.append(line)
    formatted = b"".join(lines)
    # A header-like line can also be text inside a multiline TOML string.
    return formatted if tomllib.loads(formatted.decode("utf-8")) == spec else clean


@dataclass(frozen=True)
class Migration:
    original: bytes
    translated: bytes


def _legacy_mapping(root, current, expected):
    """Return the old and translated bytes, or None for an unrelated publish.toml."""
    path = root / LEGACY
    if expected is None:
        if current is not None or path.is_symlink() or not path.is_file():
            return None
        if LEGACY not in ignored_paths(root, [LEGACY]) or output(root, "ls-files", "-z", "--", LEGACY):
            return None
    elif path.is_symlink():
        raise PubError(f"{LEGACY} became a symlink during migration.")
    elif not path.exists():
        # The last attempt may have removed the old file but left the marker.
        if current is None:
            raise PubError(f"Restore the mapping to resume migration from {LEGACY}.")
        return None

    original = regular(path)
    if expected is not None and expected != digest(original).encode():
        raise PubError(f"{LEGACY} changed during migration. Both mappings were preserved.")
    try:
        spec = tomllib.loads(original.decode("utf-8"))
    except ValueError:
        spec = {}
    files = spec.get("file")
    if not isinstance(files, list) or not all(
            isinstance(f, dict) and "src" in f and "edition" in f for f in files):
        if expected is not None:
            raise PubError(f"Restore the original {LEGACY} to resume migration.")
        return None
    private_path(root, path)
    translated = migrate_mapping(original, spec)
    if current is not None and current != translated:
        raise PubError(f"{MANIFEST} changed during migration. Both mappings were preserved.")
    return Migration(original, translated)


def _ensure_ignore_rules(root):
    """Append only missing or ineffective rules, preserving line endings."""
    ignore = root / ".gitignore"
    content = regular(ignore, optional=True) or b""
    probe = SLOT_PREFIX + "probe.git"
    rules = {MANIFEST: b"/" + MANIFEST.encode(), probe: b"*.git"}
    existing = set(content.splitlines())
    effective = ignored_paths(root, [name for name, rule in rules.items() if rule in existing])
    missing = [rule for name, rule in rules.items() if name not in effective]
    if missing:
        newline = b"\r\n" if b"\r\n" in content else b"\n"
        sep = newline if content and not content.endswith(b"\n") else b""
        flags = os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW
        with os.fdopen(os.open(ignore, flags, 0o644), "ab") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise PubError(f"Expected a regular file at {ignore}")
            handle.write(sep + newline.join(missing) + newline)
            handle.flush()
            os.fsync(handle.fileno())
        sync_dir(root)
    private_paths(root, [(root / MANIFEST, False), (root / probe, False)])


def _create_manifest(root, content):
    """A hard link installs the complete mapping only if the name is still free."""
    with tempfile.NamedTemporaryFile(dir=root, prefix=".pub-init-", suffix=".git") as tmp:
        private_path(root, Path(tmp.name))
        tmp.write(content)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, root / MANIFEST)
        sync_dir(root)


def _record_legacy_owners(root):
    audits = audit_inventory(root, [root])
    guard_audits(root, audits)
    for path in audits:
        owner = path / ".git/pub/public-root"
        if not owner.exists():
            atomic_write(owner, os.fsencode(root))


def init(root, cwd, requested, *, git_directory):
    dest = root / MANIFEST
    if dest.is_symlink():
        raise PubError("Expected a regular publication mapping file")
    if output(root, "ls-files", "-z", "--", MANIFEST):
        raise PubError(f"The public index tracks {MANIFEST}. Remove it from the index first.")
    current = regular(dest, optional=True)
    marker = git_directory / "pub-init-v1"
    expected = regular(marker, optional=True)
    legacy = _legacy_mapping(root, current, expected)
    parents = (normalize(parent_path(cwd, value) for value in requested) if requested
               else ask_parents(cwd, parents_for(root)))

    _ensure_ignore_rules(root)
    if legacy and expected is None:
        atomic_write(marker, digest(legacy.original).encode())
    if current is None:
        _create_manifest(root, legacy.translated if legacy else TEMPLATE)
    if legacy:
        _record_legacy_owners(root)
    install_parents(root, parents)

    # Check both versions again. The user can edit either file during the prompt.
    if legacy:
        old = root / LEGACY
        private_paths(root, [(old, False), (dest, False)])
        if regular(old) != legacy.original or regular(dest) != legacy.translated:
            raise PubError("A mapping changed during migration. Both versions were preserved.")
        old.unlink()
        sync_dir(root)
    if expected is not None or legacy:
        marker.unlink()
        sync_dir(marker.parent)
    print(f"Initialized {dest}")


def _clear_targets(root, cwd, target):
    """Resolve --clear only against the registered, owned inventory."""
    parents = parents_for(root)
    if target == "all":
        return audit_inventory(root, parents)
    chosen = path_arg(cwd, target)
    if chosen in parents:
        return audit_inventory(root, [chosen])
    by_name = target == Path(target).name and not os.path.lexists(chosen)
    if not by_name and not any(p in chosen.parents for p in parents):
        raise PubError(f"Clear target is outside the registered audit parents: {chosen}")

    found = audit_inventory(root, parents)
    if by_name:
        matches = [path for path in found if path.name == target]
        if len(matches) > 1:
            raise PubError(f"Ambiguous audit name {target!r}. Supply its path.")
        if matches:
            chosen = matches[0]
    if chosen not in found:
        raise PubError("Clear target must be a registered audit parent or an owned audit repository")
    return [chosen]


def clear_selection(root, cwd, target):
    selected = sorted(_clear_targets(root, cwd, target))
    trash = [path.with_name(".pub-clear-" + uuid.uuid4().hex + ".git") for path in selected]
    guard_audits(root, selected + trash)
    plans = []
    for path, slot in zip(selected, trash):
        verify_audit(path)
        info = path.lstat()
        plans.append({"path": str(path), "owner": str(root), "inode": [info.st_dev, info.st_ino],
                      "trash": str(slot)})
    return plans


def _verify_directory(path, inode):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or [info.st_dev, info.st_ino] != inode:
        raise PubError(f"Removal paused. The directory at {path} has changed.")


def remove_audit(root, item):
    original, trash = Path(item["path"]), Path(item["trash"])
    if (item["owner"] != str(root) or not original.is_absolute() or original.resolve() != original
            or not original.name.endswith("-pub.git") or trash.parent != original.parent
            or not re.fullmatch(r"\.pub-clear-[0-9a-f]{32}\.git", trash.name)):
        raise PubError("Invalid audit path in the pending removal journal")
    if not os.path.lexists(trash):
        if not os.path.lexists(original):
            return
        _verify_directory(original, item["inode"])
        audit = audit_identity(original)
        if not audit or audit.owner != root:
            raise PubError(f"Removal paused. Audit ownership changed at {original}.")
        guard_audits(root, [original, trash])
        verify_audit(original)
        original.rename(trash)
        sync_dir(trash.parent)

    # An interrupted rmtree can already have deleted some of the audit metadata.
    _verify_directory(trash, item["inode"])
    shutil.rmtree(trash)
    sync_dir(trash.parent)
    print(f"Cleared {original}")


def _removal_journal(root, cwd, clear, marker):
    requested = str(path_arg(cwd, clear)) if clear not in (None, "all") else clear
    raw = regular(marker, optional=True)
    if raw is not None:
        journal = json.loads(raw)
        if not isinstance(journal, dict) or not isinstance(journal.get("audits"), list):
            raise PubError("Invalid pending removal journal.")
        if journal["root"] != str(root) or journal["selection"] != requested:
            raise PubError("Retry the interrupted pub kys with the same --clear selection.")
        return journal

    data = regular(root / MANIFEST, optional=True)
    if data is not None:
        initialized(root)
    plans = clear_selection(root, cwd, clear) if clear is not None else []
    journal = {"root": str(root), "selection": requested, "audits": plans, "manifest": digest(data)}
    atomic_write(marker, json.dumps(journal).encode())
    return journal


def _check_manifest(root, expected):
    path = root / MANIFEST
    if not os.path.lexists(path):
        return False
    private_path(root, path)
    if digest(regular(path)) != expected:
        raise PubError(f"Removal paused. {MANIFEST} changed since pub kys began.")
    return True


def kys(root, cwd, clear, *, git_directory):
    marker = git_directory / "pub-kys.json"
    journal = _removal_journal(root, cwd, clear, marker)
    if journal["audits"]:
        _check_manifest(root, journal["manifest"])
        for item in journal["audits"]:
            remove_audit(root, item)
    if _check_manifest(root, journal["manifest"]):
        (root / MANIFEST).unlink()
        sync_dir(root)
    save_parents(root, [])
    marker.unlink()
    sync_dir(marker.parent)
    print(f"Removed pub configuration for {root}")

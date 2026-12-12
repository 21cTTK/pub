"""Per-checkout audit parents, recursive discovery and private repository ownership."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys
import tomllib

from pubcore import STATE_VERSION, PubError
from pubfs import atomic_write, file_lock, regular
from pubgit import git, private_paths, worktree


def config_dir():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return (base if base.is_absolute() else Path.home() / ".config") / "pub"


def _absolute_path(value):
    return isinstance(value, str) and "\0" not in value and Path(value).is_absolute()


def _read_settings(path):
    raw = regular(path, optional=True)
    if raw is None:
        return None, {}
    spec = tomllib.loads(raw.decode("utf-8"))
    checkouts = spec.get("checkout", [])
    if set(spec) - {"checkout"} or not isinstance(checkouts, list):
        raise PubError(f"Invalid audit parent configuration in {path}")
    config = {}
    for item in checkouts:
        if not isinstance(item, dict):
            raise PubError(f"Invalid checkout in {path}")
        root, paths = item.get("root"), item.get("parents")
        if (not _absolute_path(root) or root in config or not isinstance(paths, list)
                or not paths or not all(map(_absolute_path, paths))):
            raise PubError(f"Invalid audit parent entry in {path}")
        config[root] = paths
    return raw, config


def save_parents(root, parents):
    directory = config_dir()
    with file_lock(directory / ".pubconfig.lock"):
        target = directory / ".pubconfig"
        previous, items = _read_settings(target)
        key = str(root)
        if list(parents) == [root] or not parents:
            items.pop(key, None)
        else:
            items[key] = list(map(str, parents))
        rows = [f"[[checkout]]\nroot = {json.dumps(k, ensure_ascii=False)}\n"
                f"parents = {json.dumps(v, ensure_ascii=False)}\n" for k, v in sorted(items.items())]
        raw = "\n".join(rows).encode()
        if previous != raw:
            atomic_write(target, raw)


def parents_for(root):
    _, entries = _read_settings(config_dir() / ".pubconfig")
    return normalize(map(Path, entries.get(str(root), [root])), warn=False)


def path_arg(cwd, value):
    if not value or any(ord(c) < 32 for c in value):
        raise PubError("Expected a nonempty path")
    supplied = cwd / Path(value).expanduser()
    lexical = Path(os.path.abspath(supplied))
    if supplied.resolve() != lexical or lexical.resolve() != lexical:
        raise PubError(f"Path crosses a symlink: {lexical}")
    return lexical


def parent_path(cwd, value):
    path = path_arg(cwd, value)
    if any(part.lower().endswith(".git") for part in path.parts):
        raise PubError(f"Choose an audit parent outside Git metadata and audit checkouts: {path}")
    if path.exists() and not path.is_dir():
        raise PubError(f"Audit parent is not a directory: {path}")
    return path


def normalize(paths, warn=True):
    distinct = dict.fromkeys(paths)
    result = []
    for path in distinct:
        ancestor = next((p for p in reversed(path.parents) if p in distinct), None)
        if ancestor:
            if warn:
                print(f"Warning: ignoring nested audit parent {path}. Already covered by {ancestor}.", file=sys.stderr)
        else:
            result.append(path)
    return result


def _enclosing_checkout(directory):
    result = git(directory, "rev-parse", "--show-toplevel", ok=(0, 128))
    if result.returncode:
        return None
    return Path(os.fsdecode(result.stdout.rstrip(b"\n"))).resolve()


def guard_audits(root, audits):
    """Check each path, resolving shared enclosing checkouts once per batch."""
    directories = {}
    for audit in dict.fromkeys(audits):
        if audit.is_symlink() or audit.resolve() != audit:
            raise PubError(f"Audit path crosses a symlink: {audit}")
        parent = audit.parent
        while not parent.exists():
            parent = parent.parent
        directories.setdefault(parent, []).append(audit)

    # An external parent can belong to another checkout. Its own ignore
    # rules and index must protect the private files there too.
    grouped = {}
    for parent, paths in directories.items():
        enclosing = _enclosing_checkout(parent)
        if parent.is_relative_to(root) and enclosing != root:
            raise PubError(f"Audit path crosses a nested repository at {parent}")
        if enclosing is not None:
            grouped.setdefault(enclosing, []).extend((path, True) for path in paths)
    for enclosing, paths in grouped.items():
        private_paths(enclosing, paths)


@dataclass(frozen=True)
class Audit:
    path: Path
    original: str
    src: str
    owner: Path


def audit_identity(path):
    marker = path / ".git/pub/state.json"
    if not marker.is_file():
        return None
    if path.resolve() != path or marker.resolve() != marker:
        raise PubError(f"Unexpected symlink in audit metadata at {path}")
    state = json.loads(regular(marker))
    if (not isinstance(state, dict) or state.get("version") != STATE_VERSION
            or not isinstance(state.get("original"), str) or not _absolute_path(state.get("src"))):
        raise PubError(f"Invalid pub audit state at {path}")
    owner = state.get("public_root")
    if owner is None:
        # pub init records the owner of v1 audits before they may be relocated.
        marker_owner = regular(path / ".git/pub/public-root", optional=True)
        if marker_owner is not None:
            owner = os.fsdecode(marker_owner)
        else:
            enclosing = _enclosing_checkout(path.parent)
            if enclosing is None:
                return None
            owner = str(enclosing)
    if not _absolute_path(owner):
        raise PubError(f"Invalid audit owner at {path}")
    return Audit(path, state["original"], state["src"], Path(owner))


def checkout_root(cwd):
    root = worktree(cwd)
    audit = audit_identity(root)
    if audit is None:
        if (root / ".git/pub/state.json").exists():
            raise PubError(f"Audit checkout has no verifiable public owner: {root}")
        return root
    if not audit.owner.is_dir() or worktree(audit.owner) != audit.owner:
        raise PubError(f"Public checkout for {root} is unavailable: {audit.owner}")
    if not any(p in root.parents for p in parents_for(audit.owner)):
        raise PubError(f"Audit checkout is outside its configured audit parents: {root}")
    return audit.owner


class AuditInventory(Mapping):
    """A discovery snapshot indexed by both path and Original identity."""

    def __init__(self, audits):
        self._paths = {audit.path: audit for audit in audits}
        self._identities = {}
        for path, audit in self._paths.items():
            self._identities.setdefault((audit.original, audit.src), []).append(path)

    def __getitem__(self, path):
        return self._paths[path]

    def __iter__(self):
        return iter(self._paths)

    def __len__(self):
        return len(self._paths)

    def find(self, name, source):
        matches = self._identities.get((name, str(source)), ())
        if len(matches) > 1:
            paths = ", ".join(map(str, sorted(matches)))
            raise PubError(f"Ambiguous audit repositories for {name!r}: {paths}")
        return matches[0] if matches else None


def _owned_audits(root, parent):
    """Prune nested repositories and symlinks. Surface scan failures to the caller."""
    if parent.resolve() != parent or not parent.is_dir():
        raise PubError(f"Audit parent is unavailable: {parent}")
    pending = [parent]
    while pending:
        directory = pending.pop()
        if directory.is_symlink():
            continue
        with os.scandir(directory) as entries:
            for entry in entries:
                if not entry.is_dir(follow_symlinks=False):
                    continue
                path = Path(entry.path)
                if entry.name.endswith("-pub.git"):
                    audit = audit_identity(path)
                    if audit and audit.owner == root:
                        yield audit
                elif not entry.name.endswith(".git") and (path == root or not os.path.lexists(path / ".git")):
                    pending.append(path)


def audit_inventory(root, parents):
    return AuditInventory(audit for parent in parents for audit in _owned_audits(root, parent))


def audit_location(root, parents, inventory, name, source, assigned):
    existing = inventory.find(name, source)
    if existing:
        return existing
    basename = source.name + "-pub.git"
    for parent in parents:
        path = parent / basename
        if path in assigned or path in inventory:
            continue
        # An unmarked directory may be an interrupted initialization. load()
        # checks the intent before touching it. Never adopt a foreign journal.
        if not os.path.lexists(path) or not (path / ".git/pub/state.json").exists():
            return path
    scope = hashlib.sha256(os.fsencode(str(root) + "\0" + name)).hexdigest()[:16]
    return parents[0] / ("pub-" + scope) / basename

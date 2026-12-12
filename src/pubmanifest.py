"""Resolve the private manifest into publication targets and check their paths."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import tomllib

from pubcore import MANIFEST, SLOT_PREFIX, PubError
from pubfs import regular
from pubgit import git, guard_index, output, private_path
from pubparents import audit_inventory, audit_location, guard_audits, parents_for


@dataclass(frozen=True)
class Mapping:
    root: Path
    name: str
    source: Path
    audit: Path
    edition: str
    dest: Path

    @property
    def release(self):
        return "rls/" + self.edition

    @property
    def relative(self):
        return self.dest.relative_to(self.root).as_posix()

    @property
    def state_dir(self):
        return self.audit / ".git/pub"

    def approval_ref(self, commit):
        scope = hashlib.sha256(os.fsencode(self.edition + "\0" + self.relative)).hexdigest()
        return f"refs/pub/approvals/{scope}/{commit}"

    @property
    def target(self):
        """Delivery history is scoped to this pair within one audit."""
        return self.edition, self.relative

    def guard(self, check_destination=True):
        guard_targets(self.root, [self])
        if check_destination:
            self.check_destination()

    def check_destination(self):
        if self.dest.is_symlink():
            raise PubError(f"Expected ordinary public and audit paths for {self.relative}")
        private_path(self.root, self.dest.parent / (SLOT_PREFIX + "probe.git"))
        if self.dest.exists() and not self.dest.is_file():
            raise PubError(f"Expected a regular public destination at {self.relative}")
        index = output(self.root, "ls-files", "--stage", "-z", "--", self.relative)
        for line in index.split(b"\0"):
            if line and (line.split(b"\t", 1)[1] != os.fsencode(self.relative)
                         or not line.startswith((b"100644 ", b"100755 "))):
                raise PubError(f"Public index has a directory, symlink or Git link at {self.relative}")


def guard_targets(root, targets):
    """One preflight per operation. Never cache these live checks across writes."""
    private_path(root, root / MANIFEST)
    destinations, audits, checked = set(), set(), set()
    for target in targets:
        destinations.add(target.dest)
        audits.add(target.audit)
        for parent in target.dest.parents:
            if parent == root or parent in checked:
                break
            if parent.is_symlink() or os.path.lexists(parent / ".git"):
                raise PubError(f"Public path crosses a symlink or nested repository at {parent}")
            checked.add(parent)
    guard_index(root, destinations)
    guard_audits(root, audits)


def relative_path(value, label):
    if not isinstance(value, str) or not value or "\0" in value:
        raise PubError(f"Expected a relative {label} path")
    path = Path(value)
    if (path.is_absolute() or not path.parts
            or any(p.lower() in (".git", "..") or p.startswith(SLOT_PREFIX) for p in path.parts)):
        raise PubError(f"Expected a relative {label} inside the public checkout")
    return path


def required(item, key):
    value = item.get(key) if isinstance(item, dict) else None
    if not isinstance(value, str) or not value.strip() or any(ord(c) < 32 for c in value):
        raise PubError(f"Expected a nonempty {key!r} in {MANIFEST}")
    return value


class Reservations:
    """Reject exact, parent and child collisions in time proportional to path depth."""

    def __init__(self):
        self.paths = set()
        self.ancestors = set()

    def overlaps(self, path):
        return path in self.paths or path in self.ancestors or not self.paths.isdisjoint(path.parents)

    def add(self, path, detail="Overlapping destinations or private paths"):
        if self.overlaps(path):
            raise PubError(f"{detail} at {path}")
        self.paths.add(path)
        self.ancestors.update(path.parents)


def read_originals(root):
    """Read the private manifest without walking audit parents."""
    manifest = root / MANIFEST
    if not os.path.lexists(manifest):
        raise PubError(f"Run pub init in {root} to create {MANIFEST}")
    private_path(root, manifest)
    try:
        spec = tomllib.loads(regular(manifest).decode("utf-8"))
    except FileNotFoundError as error:
        raise PubError(f"Create the ignored TOML mapping file {manifest}") from error
    originals = spec.get("file", [])
    if not isinstance(originals, list):
        raise PubError(f"Use [[file]] entries in {MANIFEST}")
    if not originals and spec:
        raise PubError(f"Expected [[file]] in {MANIFEST}")
    return originals


def mappings(root, *, inventory=None):
    """Return all (Original, edition) targets in manifest order."""
    originals = read_originals(root)
    parents = parents_for(root)
    if inventory is None:
        inventory = audit_inventory(root, parents)
    result = {}
    used = Reservations()
    used.add(root / MANIFEST)
    names, sources, assigned, valid_labels = set(), set(), set(), set()
    for item in originals:
        name = required(item, "name")
        source = Path(os.path.abspath(root / Path(required(item, "src")).expanduser()))
        if name in names or source in sources:
            raise PubError(f"Duplicate Original name or src for {name!r}")
        names.add(name)
        sources.add(source)
        if "audit_parent" in item:
            raise PubError("Set audit parents with pub audit-parent and remove the per-file audit_parent field.")
        audit = audit_location(root, parents, inventory, name, source, assigned)
        assigned.add(audit)
        used.add(audit, "Overlapping audit path")
        for label, relative in editions_for(root, name, item.get("edition"), valid_labels):
            dest = root / relative
            used.add(dest)
            result[name, label] = Mapping(root, name, source, audit, label, dest)
    if any(used.overlaps(source) for source in sources):
        raise PubError("An Original aliases a public destination or private audit path")
    return result


def editions_for(root, name, editions, valid_labels):
    if not isinstance(editions, list) or not editions:
        raise PubError(f"Define at least one [[file.edition]] for {name!r}")
    branches = Reservations()
    for edition in editions:
        label = required(edition, "name")
        if label not in valid_labels:
            if git(root, "check-ref-format", "refs/heads/rls/" + label, ok=(0, 1)).returncode:
                raise PubError(f"Invalid Git branch name for edition {label!r} of {name!r}")
            valid_labels.add(label)
        # Git cannot store both refs/heads/rls/notes and refs/heads/rls/notes/full.
        branches.add(Path(label), f"Duplicate or overlapping edition names for {name!r}")
        yield label, relative_path(required(edition, "dst"), "destination")


def import_path(m, entries):
    """Check live path and inode aliases before importing any private bytes."""
    source = m.source.resolve(strict=True)
    paths = {m.root / MANIFEST}
    originals = {other.source for other in entries.values()}
    for other in entries.values():
        paths.update((other.dest, other.audit))
    seen_paths, seen_inodes = set(), set()
    for original in originals:
        resolved = original.resolve()
        if (resolved in seen_paths or resolved in paths or not paths.isdisjoint(resolved.parents)
                or (resolved.is_relative_to(m.root) and ".git" in resolved.relative_to(m.root).parts)):
            raise PubError("An Original aliases another Original, a public path or Git metadata")
        seen_paths.add(resolved)
        try:
            info = resolved.stat()
        except FileNotFoundError:
            continue
        inode = (info.st_dev, info.st_ino)
        if inode in seen_inodes:
            raise PubError("Two Originals share an inode")
        seen_inodes.add(inode)
    public_inodes = set()
    for path in paths:
        try:
            info = path.stat()
        except FileNotFoundError:
            continue
        inode = (info.st_dev, info.st_ino)
        if inode in seen_inodes or inode in public_inodes:
            raise PubError("Mapped public files, Originals or audit paths share an inode")
        public_inodes.add(inode)
    if source.is_relative_to(m.root):
        private_path(m.root, source)
    return source

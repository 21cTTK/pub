"""Private v2 journal, per-target exclusion and resumable audit initialization."""
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path

from pubcore import DELIVERY_PHASES, REVIEW_PHASES, STATE_VERSION, PubError
from pubfs import atomic_write, digest, file_lock, regular
from pubgit import git, git_dir, verify_audit
from pubparents import config_dir


def lock_key(path):
    return digest(os.fsencode(path))


@contextmanager
def locked(mapping, git_directory=None):
    """Hold the audit and destination locks, yielding the initialization marker."""
    locks = (git_directory or git_dir(mapping.root)) / "pub-locks"
    cross_checkout = config_dir() / "locks"
    key = lock_key(mapping.audit)
    paths = {cross_checkout / key, locks / key, locks / lock_key(mapping.dest)}
    with ExitStack() as stack:
        for path in sorted(paths):
            try:
                stack.enter_context(file_lock(path, blocking=False))
            except BlockingIOError as error:
                raise PubError(f"Another pub command is running for {mapping.name} or {mapping.relative}") from error
        yield locks / (key + ".initializing")


def save(mapping, state):
    state["public_root"] = str(mapping.root)
    atomic_write(mapping.state_dir / "state.json", json.dumps(state, ensure_ascii=True).encode() + b"\n")


def read_state(mapping, path):
    verify_audit(mapping.audit)
    state = json.loads(regular(path))
    if (not isinstance(state, dict) or state.get("version") != STATE_VERSION
            or state.get("original") != mapping.name or state.get("src") != str(mapping.source)
            or state.get("public_root", str(mapping.root)) != str(mapping.root)):
        raise PubError("The audit repository belongs to a different Original or format")
    filename = state["file"]
    if (not isinstance(filename, str) or Path(filename).name != filename
            or filename.lower() in ("", ".", "..", ".git")):
        raise PubError("Invalid internal file path in the audit repository")
    if not isinstance(state.get("history"), list) or "source_head" not in state:
        raise PubError(f"Invalid publication journal at {path}")
    pending = state["pending"]
    if pending is not None and (
            not isinstance(pending, dict) or pending.get("file") != filename
            or pending.get("original") != mapping.name or pending.get("phase") not in REVIEW_PHASES | DELIVERY_PHASES):
        raise PubError(f"Invalid pending transaction in {path}")
    return state


def load(mapping, intent, create=False):
    """Read under locked(). Only a matching initialization intent permits a retry."""
    audit = mapping.audit
    if audit.is_symlink() or (audit / ".git").is_symlink() or mapping.state_dir.is_symlink():
        raise PubError("Unexpected symlink in the audit repository")
    path = mapping.state_dir / "state.json"
    if path.is_file():
        return read_state(mapping, path)
    owner = regular(intent, optional=True)
    if owner is not None and owner != os.fsencode(mapping.root):
        raise PubError(f"Unexpected initialization owner for {audit}")
    if owner is None and audit.exists():
        raise PubError(f"Existing directory {audit} is not a pub audit repository")
    if not create:
        return None
    audit.parent.mkdir(parents=True, exist_ok=True)
    if owner is None:
        atomic_write(intent, os.fsencode(mapping.root))
    audit.mkdir(mode=0o700, exist_ok=owner is not None)
    initialize(mapping)
    state = {"version": STATE_VERSION, "original": mapping.name, "src": str(mapping.source), "file": "content",
             "source_head": None, "history": [], "pending": None}
    save(mapping, state)
    intent.unlink(missing_ok=True)
    return state


def initialize(mapping):
    # Only creation needs the standalone textconv source from the zipapp.
    import inspect
    import pubtext

    audit = mapping.audit
    git(audit, "init", "--template=", "-q", "-b", mapping.release, ".")
    git(audit, "config", "core.autocrlf", "false")
    git(audit, "config", "core.fileMode", "true")
    git(audit, "config", "core.fsync", "committed")
    git(audit, "config", "gc.auto", "0")
    info = audit / ".git/info"
    info.mkdir(exist_ok=True)
    mapping.state_dir.mkdir(mode=0o700, exist_ok=True)
    atomic_write(mapping.state_dir / "textconv.py", inspect.getsource(pubtext).encode())
    git(audit, "config", "diff.pubtext.textconv", "python3 .git/pub/textconv.py")
    atomic_write(info / "attributes", b"* -text -filter -ident -working-tree-encoding !eol diff=pubtext\n")

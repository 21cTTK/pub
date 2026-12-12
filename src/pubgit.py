"""Git commands, repository verification and batched index and ignore checks."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess

from pubcore import PubError


OPERATIONS = {
    "rebase-merge": "REBASING",
    "rebase-apply": "REBASING",
    "MERGE_HEAD": "MERGING",
    "CHERRY_PICK_HEAD": "CHERRY-PICKING",
    "REVERT_HEAD": "REVERTING",
    "sequencer": "SEQUENCING",
}


def active_operation(audit):
    gd = audit / ".git"
    return next((label for path, label in OPERATIONS.items() if (gd / path).exists()), None)


def git(directory, *args, data=None, ok=(0,), index_file=None, literal_paths=True):
    # An invocation from a hook or another checkout must never redirect our objects
    # or index into the enclosing public repository.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")
           or k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))}
    env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    if index_file is not None:
        env["GIT_INDEX_FILE"] = str(index_file)
    pathspec_flags = ["--literal-pathspecs"] if literal_paths else []
    cmd = ["git", *pathspec_flags, "-c", "core.hooksPath=/dev/null",
           "-c", "core.fsmonitor=false", "-c", "commit.gpgSign=false",
           "-C", str(directory), *args]
    proc = subprocess.run(cmd, input=data, capture_output=True, env=env)
    if proc.returncode not in ok:
        detail = os.fsdecode(proc.stderr).strip()
        raise PubError(detail or f"git {args[0]} exited with status {proc.returncode}")
    return proc


def output(repo, *args, **kwargs):
    return git(repo, *args, **kwargs).stdout


def oid(repo, *args, **kwargs):
    return output(repo, *args, **kwargs).decode("ascii").strip()


def ref(repo, name):
    result = git(repo, "rev-parse", "--verify", "--quiet", name, ok=(0, 1))
    return result.stdout.decode("ascii").strip() or None


def branch(repo):
    value = git(repo, "symbolic-ref", "-q", "HEAD", ok=(0, 1)).stdout
    return os.fsdecode(value.rstrip(b"\n")) or None


def store_blob(repo, data):
    return oid(repo, "hash-object", "-w", "--no-filters", "--stdin", data=data)


def blob(repo, object_id):
    return output(repo, "cat-file", "blob", object_id)


def entry(repo, commit, name):
    if commit:
        line = output(repo, "ls-tree", "-z", commit, "--", name)
        if line:
            info, path = line.rstrip(b"\0").split(b"\t", 1)
            mode, kind, object_id = info.split()
            if path == os.fsencode(name) and kind == b"blob" and mode in (b"100644", b"100755"):
                return mode.decode(), object_id.decode()
    raise PubError(f"Restore the mapped regular file {name!r} and stage or commit it before continuing.")


def verify_audit(audit):
    """An audit owns a real, unshared .git directory inside its own checkout."""
    gd = audit / ".git"
    if (audit.is_symlink() or gd.is_symlink() or not gd.is_dir()
            or any((gd / name).is_symlink() for name in ("pub", "objects", "refs", "index"))):
        raise PubError(f"Unexpected Git directory at {audit}")
    actual = output(audit, "rev-parse", "--path-format=absolute", "--git-dir",
                    "--git-common-dir", "--show-toplevel")
    expected = b"".join(os.fsencode(path) + b"\n" for path in (gd, gd, audit))
    if actual != expected:
        raise PubError(f"Unexpected Git directory at {audit}")


def guard_index(root, paths, *, private=False):
    """Reject indexed ancestors (including gitlinks) in one literal index query.

    Private paths must also have no indexed files at or below them. Only
    inspect affected top-level subtrees, even for deep destinations.
    """
    relative = {path.relative_to(root) for path in paths}
    ancestors = {os.fsencode(parent) for path in relative for parent in path.parents if parent.parts}
    if not ancestors and not private:
        return
    roots = {path.parts[0] for path in relative}
    # Very wide mappings can exceed the command-line size limit. An unfiltered
    # index read is equivalent because we still compare every name below.
    if sum(len(os.fsencode(name)) + 1 for name in roots) > 65536:
        roots.clear()
    indexed = output(root, "ls-files", "-z", "--", *roots)
    protected = {os.fsencode(path) for path in relative} if private else set()
    for raw in indexed.split(b"\0"):
        if raw in ancestors:
            raise PubError(f"Public index contains a file or Git link at {os.fsdecode(raw)}")
        while raw and private:
            if raw in protected:
                raise PubError(f"The public index tracks {os.fsdecode(raw)} or its contents. Remove it from the index first.")
            raw = raw.rpartition(b"/")[0]


def ignored_paths(root, paths, *, git_directory=None):
    """Check literal names in one call, optionally using a proposed worktree."""
    data = b"".join(os.fsencode(path) + b"\0" for path in paths)
    if not data:
        return set()
    options = [] if git_directory is None else ["--git-dir", str(git_directory), "--work-tree", str(root)]
    raw = output(root, *options, "check-ignore", "--no-index", "--stdin", "-z",
                 data=data, ok=(0, 1), literal_paths=False)
    return {os.fsdecode(path) for path in raw.split(b"\0") if path}


def private_paths(root, paths):
    """Check (absolute path, is_directory) pairs against the index and ignore rules."""
    targets = {path: "./" + str(path.relative_to(root)) + ("/" if directory else "")
               for path, directory in paths}
    if not targets:
        return
    guard_index(root, targets, private=True)
    ignored = ignored_paths(root, targets.values())
    for path, arg in targets.items():
        if arg not in ignored:
            raise PubError(f"Add an effective Git ignore rule for {path.relative_to(root)} before importing.")


def private_path(root, path, directory=False):
    private_paths(root, [(path, directory)])


def git_dir(root):
    return Path(os.fsdecode(output(root, "rev-parse", "--absolute-git-dir").rstrip(b"\n")))


def worktree(cwd):
    return Path(os.fsdecode(output(cwd, "rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve()

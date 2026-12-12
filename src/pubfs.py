"""Byte-preserving local file I/O, durability and process locks."""
from contextlib import contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import stat
import tempfile

from pubcore import PubError


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def sync_dir(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, payload, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            os.fchmod(handle.fileno(), mode)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(tmp, path)
            sync_dir(path.parent)
        finally:
            tmp.unlink(missing_ok=True)


def regular(path, optional=False):
    """Read a single regular inode without following a final symlink or blocking on a FIFO."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        if optional:
            return None
        raise
    with os.fdopen(fd, "rb") as handle:
        start = os.fstat(fd)
        if not stat.S_ISREG(start.st_mode):
            raise PubError(f"Expected a regular file at {path}")
        content = handle.read()
        end = os.fstat(fd)
        if (start.st_size, start.st_mtime_ns) != (end.st_size, end.st_mtime_ns):
            raise PubError(f"{path} changed during the read. Retry the command.")
        return content


@contextmanager
def file_lock(path, *, exclusive=True, blocking=True):
    """Use the kernel lock lifetime, never the presence of a lock file."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
    if not blocking:
        flags |= fcntl.LOCK_NB
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, flags)
        yield
    finally:
        os.close(fd)

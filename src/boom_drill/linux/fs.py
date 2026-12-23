"""Atomic POSIX filesystem writes and fcntl.flock locking utilities."""

from __future__ import annotations

import errno
import fcntl
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def _fsync_directory(directory: Path) -> None:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        dir_fd = os.open(directory, flags)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError as exc:
        if exc.errno not in {errno.EINVAL, errno.EBADF, errno.EROFS}:
            raise
    finally:
        os.close(dir_fd)


def atomic_write_bytes(
    target: Path,
    payload: bytes,
    *,
    mode: int = 0o644,
    fsync_dir: bool = True,
) -> Path:
    """Atomically write bytes to `target` via mkstemp -> fchmod -> fsync -> os.replace."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=str(target.parent),
    )
    tmp_path = Path(tmp_name)
    fd_closed = False
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as handle:
            fd_closed = True
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except BaseException:
        if not fd_closed:
            os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise

    if fsync_dir:
        _fsync_directory(target.parent)
    return target


def atomic_write_text(
    target: Path,
    text: str,
    *,
    encoding: str = "utf-8",
    mode: int = 0o644,
    fsync_dir: bool = True,
) -> Path:
    """Atomically write UTF-8 text to `target`."""
    return atomic_write_bytes(
        target,
        text.encode(encoding),
        mode=mode,
        fsync_dir=fsync_dir,
    )


@contextmanager
def file_lock(lock_path: Path, *, mode: int = 0o600) -> Iterator[None]:
    """Acquire an exclusive POSIX `fcntl.flock` lock on `lock_path`."""
    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, mode)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


__all__ = [
    "atomic_write_bytes",
    "atomic_write_text",
    "file_lock",
]

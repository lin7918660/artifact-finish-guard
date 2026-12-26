"""Read only explicit local regular files, with a bounded content digest budget."""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path
from typing import Sequence

from .core import MAX_ARTIFACTS

MAX_BYTES_PER_ARTIFACT = 8 * 1024 * 1024
MAX_BYTES_PER_SCAN = 16 * 1024 * 1024


class ArtifactError(ValueError):
    """A snapshot is not safely verifiable; never count it as progress."""


def validate_names(names: Sequence[str]) -> None:
    if not names or len(names) > MAX_ARTIFACTS or len(set(names)) != len(names):
        raise ArtifactError("one to sixteen unique artifact paths required")
    for name in names:
        # Require portable explicit relative paths, not patterns or directories.
        if (not isinstance(name, str) or not name or "\\" in name or ":" in name
                or name.startswith("/") or any(p in ("", ".", "..") for p in name.split("/"))):
            raise ArtifactError("artifact paths must be normalized relative file paths")


def snapshot(root: Path, names: Sequence[str]) -> dict[str, str]:
    validate_names(names)
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ArtifactError("artifact root must be an existing directory")
    root = root.resolve(strict=True)
    found = {}
    total = 0
    for name in names:
        path = root
        try:
            for part in name.split("/"):
                path = path / part
                if path.is_symlink():
                    raise ArtifactError("symbolic links are not valid evidence")
            info = path.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise ArtifactError("artifact inspection failed") from None
        if not stat.S_ISREG(info.st_mode):
            raise ArtifactError("artifact must be a regular file")
        if info.st_size == 0:
            continue
        if info.st_size > MAX_BYTES_PER_ARTIFACT or total + info.st_size > MAX_BYTES_PER_SCAN:
            raise ArtifactError("artifact hash budget exceeded; use a compact manifest")
        digest = hashlib.sha256()
        read = 0
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(fd, "rb") as stream:
                start = os.fstat(stream.fileno())
                if not stat.S_ISREG(start.st_mode) or (start.st_dev, start.st_ino) != (info.st_dev, info.st_ino):
                    raise ArtifactError("artifact changed during open")
                while True:
                    chunk = stream.read(65536)
                    if not chunk:
                        break
                    read += len(chunk)
                    if read > MAX_BYTES_PER_ARTIFACT or total + read > MAX_BYTES_PER_SCAN:
                        raise ArtifactError("artifact exceeded hash budget")
                    digest.update(chunk)
                end = os.fstat(stream.fileno())
            # Reject unstable reads rather than wrongly marking partial output.
            if (start.st_size, start.st_mtime_ns, start.st_ctime_ns) != (
                    end.st_size, end.st_mtime_ns, end.st_ctime_ns) or read != end.st_size:
                raise ArtifactError("artifact changed during hash; retry on a stable snapshot")
            if read:
                found[name] = digest.hexdigest()
                total += read
        except OSError:
            raise ArtifactError("artifact read failed") from None
    return found

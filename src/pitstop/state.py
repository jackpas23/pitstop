"""Durable run state: atomic on disk, advisory-locked across processes.

Everything the driver knows lives in one JSON file. That is deliberate. The
whole point of this tool is that the agent's conversation is disposable, so the
run state is the only thing that survives a clear, and a half-written run file
would lose work that a summariser would at least have guessed at.

So writes go through a temp file and a rename, which is atomic on POSIX, and
every read-modify-write holds an advisory lock on a sidecar file. Readers that
only want to look take no lock: a torn read is impossible because a reader
either sees the old inode or the new one, never a partial file.
"""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

#: Directory created in the project root. Holds the run file and the lock.
STATE_DIRNAME = ".pitstop"
RUN_FILENAME = "run.json"
LOCK_FILENAME = "run.lock"
#: Bumped when the on-disk shape changes in a way older code cannot read.
SCHEMA_VERSION = 1


class StateError(RuntimeError):
    """A run file is missing, unreadable, or written by an incompatible version."""


def state_dir(root: Path) -> Path:
    return root / STATE_DIRNAME


def run_path(root: Path) -> Path:
    return state_dir(root) / RUN_FILENAME


def lock_path(root: Path) -> Path:
    return state_dir(root) / LOCK_FILENAME


def exists(root: Path) -> bool:
    return run_path(root).is_file()


def atomic_write(path: Path, payload: Any) -> None:
    """Serialise to a temp file in the same directory, fsync, then rename.

    Same directory matters: rename is only atomic within a filesystem, and a
    temp file in /tmp can land on a different one. fsync before rename matters
    because a rename can be durable while the data it points at is not.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    descriptor, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def read(root: Path) -> dict[str, Any]:
    """Load the run file. Raises rather than inventing an empty run."""
    path = run_path(root)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise StateError(f"no pitstop run in {root}; start one with `pitstop init`") from error
    except OSError as error:
        raise StateError(f"could not read {path}: {error}") from error
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise StateError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise StateError(f"{path} does not hold a run object")
    version = payload.get("schema_version")
    if version != SCHEMA_VERSION:
        raise StateError(f"{path} has schema version {version!r}, this pitstop speaks {SCHEMA_VERSION}")
    return payload


def write(root: Path, run: dict[str, Any]) -> None:
    run["schema_version"] = SCHEMA_VERSION
    atomic_write(run_path(root), run)


@contextmanager
def file_lock(path: Path, *, wait: bool = True) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW, 0o600)) as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def locked(root: Path) -> Iterator[None]:
    """Hold the run lock for a read-modify-write.

    The lock file is never deleted. Unlinking a file another process has open
    gives both of them a lock on different inodes, which is the classic way to
    make a lock that does nothing.
    """
    with file_lock(lock_path(root)):
        yield


@contextmanager
def transaction(root: Path) -> Iterator[dict[str, Any]]:
    """Read, hand out for mutation, write back. Nothing is written if the body raises.

    This is the only supported way to change a run. A caller that writes without
    the lock can lose a concurrent hook's update, and the hooks fire often.
    """
    with locked(root):
        run = read(root)
        yield run
        write(root, run)

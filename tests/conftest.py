from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pitstop import queue, state, waiter


@pytest.fixture(autouse=True)
def no_detached_waiters(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Stop any test from leaving a real background process on the machine.

    `hook.main` spawns a detached waiter by design, and a test that called it
    spawned a real one pointed at a pytest temp directory about to be deleted.
    Two were found still alive after a suite had finished, polling a path that
    no longer existed. A test suite that litters processes is a reason not to
    run it.

    Tests that care about spawning assert against the returned list. The one
    test that needs the real thing calls `monkeypatch.undo()` first.
    """
    spawned: list[str] = []
    monkeypatch.setattr(waiter, "spawn", lambda root, generation: spawned.append(generation) or True)
    return spawned


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def run(root: Path) -> dict:
    payload = queue.new_run(briefing="Never commit.", project=str(root))
    state.write(root, payload)
    return payload


def seed(root: Path, count: int, **kwargs) -> dict:
    payload = queue.new_run(project=str(root), **kwargs)
    for index in range(count):
        queue.add(payload, queue.new_task(f"task {index}", f"do thing {index}"))
    state.write(root, payload)
    return payload

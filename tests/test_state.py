"""State is the only thing that survives a clear, so it has to survive everything else."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pitstop import queue, state


def test_read_without_a_run_names_the_fix(root: Path) -> None:
    with pytest.raises(state.StateError, match="pitstop init"):
        state.read(root)


def test_write_then_read_round_trips(root: Path) -> None:
    payload = queue.new_run(briefing="hello")
    state.write(root, payload)
    assert state.read(root)["briefing"] == "hello"


def test_write_stamps_the_schema_version(root: Path) -> None:
    state.write(root, queue.new_run())
    assert json.loads(state.run_path(root).read_text())["schema_version"] == state.SCHEMA_VERSION


def test_a_future_schema_is_refused_rather_than_guessed(root: Path) -> None:
    payload = queue.new_run()
    state.write(root, payload)
    raw = json.loads(state.run_path(root).read_text())
    raw["schema_version"] = state.SCHEMA_VERSION + 1
    state.run_path(root).write_text(json.dumps(raw))
    with pytest.raises(state.StateError, match="schema version"):
        state.read(root)


def test_corrupt_json_is_reported_not_swallowed(root: Path) -> None:
    state.write(root, queue.new_run())
    state.run_path(root).write_text("{not json")
    with pytest.raises(state.StateError, match="not valid JSON"):
        state.read(root)


def test_a_non_object_run_file_is_refused(root: Path) -> None:
    state.state_dir(root).mkdir(parents=True, exist_ok=True)
    state.run_path(root).write_text("[1, 2, 3]")
    with pytest.raises(state.StateError, match="does not hold a run object"):
        state.read(root)


def test_atomic_write_leaves_no_temp_files_behind(root: Path) -> None:
    for index in range(5):
        state.write(root, {**queue.new_run(), "n": index})
    leftovers = [p.name for p in state.state_dir(root).iterdir() if p.name.startswith(".tmp-")]
    assert leftovers == []


def test_a_failed_serialisation_does_not_destroy_the_previous_run(root: Path) -> None:
    state.write(root, queue.new_run(briefing="keep me"))
    with pytest.raises(TypeError):
        state.atomic_write(state.run_path(root), {"bad": object()})
    assert state.read(root)["briefing"] == "keep me"
    assert [p.name for p in state.state_dir(root).iterdir() if p.name.startswith(".tmp-")] == []


def test_transaction_writes_the_mutation(root: Path) -> None:
    state.write(root, queue.new_run())
    with state.transaction(root) as run:
        run["briefing"] = "changed"
    assert state.read(root)["briefing"] == "changed"


def test_transaction_writes_nothing_when_the_body_raises(root: Path) -> None:
    state.write(root, queue.new_run(briefing="original"))
    with pytest.raises(ZeroDivisionError), state.transaction(root) as run:
        run["briefing"] = "half-written"
        raise ZeroDivisionError
    assert state.read(root)["briefing"] == "original"


def test_the_lock_file_is_never_unlinked(root: Path) -> None:
    state.write(root, queue.new_run())
    with state.locked(root):
        first = os.stat(state.lock_path(root)).st_ino
    with state.locked(root):
        assert os.stat(state.lock_path(root)).st_ino == first


def test_exists_is_false_before_any_write(root: Path) -> None:
    assert not state.exists(root)
    state.write(root, queue.new_run())
    assert state.exists(root)

"""The hook fires on every turn. Its only hard requirement is doing no harm."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from pitstop import hook, machine, queue, state


def feed(monkeypatch: pytest.MonkeyPatch, payload: object) -> None:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    monkeypatch.setattr("sys.stdin", io.StringIO(text))


def test_no_run_file_exits_quietly(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    feed(monkeypatch, {"cwd": str(root), "session_id": "s1"})
    assert hook.main([]) == 0


def test_a_tick_is_driven_from_the_payload(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    run["phase"] = machine.CLEAR_SENT
    state.write(root, run)
    monkeypatch.setattr(machine, "is_live", lambda owner: False)
    feed(monkeypatch, {"cwd": str(root), "session_id": "fresh"})
    assert hook.main([]) == 0
    assert state.read(root)["session_id"] == "fresh"


def test_garbage_on_stdin_does_not_break_the_agent(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state.write(root, queue.new_run())
    feed(monkeypatch, "{not json at all")
    assert hook.main([]) == 0


def test_empty_stdin_is_a_valid_call(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state.write(root, queue.new_run())
    feed(monkeypatch, "")
    monkeypatch.chdir(root)
    assert hook.main([]) == 0


def test_a_non_object_payload_is_tolerated(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state.write(root, queue.new_run())
    feed(monkeypatch, [1, 2, 3])
    monkeypatch.chdir(root)
    assert hook.main([]) == 0


def test_a_corrupt_run_file_exits_zero(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state.write(root, queue.new_run())
    state.run_path(root).write_text("{ broken")
    feed(monkeypatch, {"cwd": str(root)})
    assert hook.main([]) == 0


def test_an_unexpected_error_is_recorded_not_raised(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state.write(root, queue.new_run())

    def explode(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(machine, "tick", explode)
    feed(monkeypatch, {"cwd": str(root)})
    assert hook.main([]) == 0
    assert "boom" in state.read(root)["last_hook_error"]


def test_project_root_prefers_the_payload(root: Path) -> None:
    assert hook.project_root({"cwd": str(root)}) == root


def test_project_root_falls_back_to_the_environment(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))
    assert hook.project_root({}) == root


def test_project_root_falls_back_to_cwd(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.delenv("PITSTOP_PROJECT_DIR", raising=False)
    monkeypatch.chdir(root)
    assert hook.project_root({}) == root


def test_the_hook_rebinds_the_run_to_its_own_pane(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A hook is spawned by the agent, so its pane is the agent's pane."""
    from pitstop.terminal import Owner

    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    run["phase"] = machine.RUNNING
    run["owner"] = {
        "socket": "/tmp/other",
        "pane": "%77",
        "pane_pid": 1,
        "pane_start": "1",
        "cli_pid": 2,
        "cli_start": "2",
    }
    state.write(root, run)

    mine = Owner(socket="/tmp/s", pane="%0", pane_pid=9, pane_start="3", cli_pid=8, cli_start="4")
    monkeypatch.setattr(machine, "discover_owner", lambda: mine)
    monkeypatch.setattr(machine, "is_live", lambda owner: False)
    feed(monkeypatch, {"cwd": str(root), "session_id": "s1"})
    assert hook.main([]) == 0
    assert state.read(root)["owner"]["pane"] == "%0"

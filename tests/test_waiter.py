"""The watcher that closes the gap between an edge-triggered hook and a level.

Found on a live Claude Code run. The agent settled its task, the Stop hook
fired while the busy marker was still painted so the pane read as mid-turn,
the lap was correctly deferred, and then the agent went idle with no event
left to notice it. The run sat in `prepared` next to a perfectly ready
terminal: three tasks, zero laps.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pitstop import machine, queue, state, waiter

OWNER = {"socket": "/tmp/s", "pane": "%1", "pane_pid": 10, "pane_start": "11", "cli_pid": 12, "cli_start": "13"}


def armed(root: Path, *, phase: str = machine.PREPARED) -> dict:
    run = queue.new_run()
    for name in ("a", "b"):
        queue.add(run, queue.new_task(name, "p"))
    run["owner"] = dict(OWNER)
    run["phase"] = phase
    state.write(root, run)
    return run


def test_it_acts_the_moment_the_terminal_becomes_ready(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole point: readiness arrives with no hook attached to it."""
    run = armed(root)
    sent: list[str] = []
    ready = {"now": False}
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    monkeypatch.setattr(machine, "readiness", lambda owner: (ready["now"], "ready" if ready["now"] else "busy"))
    monkeypatch.setattr(machine, "send", lambda owner, text: sent.append(text))

    assert waiter.watch(root, run["generation"], deadline=0.4) == "timeout"
    assert sent == []

    ready["now"] = True
    assert waiter.watch(root, run["generation"], deadline=2.0) == "acted"
    assert sent == ["/clear"]
    assert state.read(root)["phase"] == machine.CLEAR_SENT


def test_a_stale_generation_does_nothing(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A waiter from a finished lap must never clear the context of the next one."""
    armed(root)
    sent: list[str] = []
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    monkeypatch.setattr(machine, "readiness", lambda owner: (True, "ready"))
    monkeypatch.setattr(machine, "send", lambda owner, text: sent.append(text))

    assert waiter.watch(root, "a-generation-that-moved-on", deadline=2.0) == "superseded"
    assert sent == []


def test_it_exits_once_the_phase_stops_being_actionable(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = armed(root, phase=machine.RUNNING)
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    assert waiter.watch(root, run["generation"], deadline=2.0) == "settled"


def test_a_deleted_run_stops_the_waiter(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = armed(root)
    state.run_path(root).unlink()
    assert waiter.watch(root, run["generation"], deadline=2.0) == "gone"


def test_a_terminal_that_never_becomes_ready_gives_up_rather_than_polling_forever(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stall must stay visible in status, not become an immortal process."""
    run = armed(root)
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    monkeypatch.setattr(machine, "readiness", lambda owner: (False, "the pane shows a busy marker"))
    monkeypatch.setattr(waiter, "POLL_SECONDS", 0.02)
    assert waiter.watch(root, run["generation"], deadline=0.3) == "timeout"
    assert state.read(root)["phase"] == machine.PREPARED


def test_the_hook_leaves_exactly_one_waiter_per_generation(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A burst of hooks around one turn must not start a crowd of watchers."""
    from pitstop import hook

    armed(root)
    spawned: list[str] = []
    monkeypatch.setattr(waiter, "spawn", lambda r, g: spawned.append(g) or True)
    monkeypatch.setattr(hook.waiter, "spawn", lambda r, g: spawned.append(g) or True)
    monkeypatch.setattr(machine, "is_live", lambda owner: False)
    monkeypatch.setattr(machine, "discover_owner", lambda: (_ for _ in ()).throw(RuntimeError()))

    for _ in range(5):
        hook._leave_a_waiter(root)
    assert len(spawned) == 1


def test_a_new_generation_gets_its_own_waiter(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pitstop import hook

    armed(root)
    spawned: list[str] = []
    monkeypatch.setattr(hook.waiter, "spawn", lambda r, g: spawned.append(g) or True)

    hook._leave_a_waiter(root)
    with state.transaction(root) as run:
        run["generation"] = "a-brand-new-generation"
    hook._leave_a_waiter(root)
    assert len(spawned) == 2
    assert spawned[1] == "a-brand-new-generation"


def test_spawn_is_detached_so_a_hook_never_waits_on_it(root: Path) -> None:
    """A hook that blocks is a hook that holds up the agent."""
    import inspect

    source = inspect.getsource(waiter.spawn)
    assert "start_new_session=True" in source
    assert ".wait(" not in source and "communicate" not in source


def test_the_module_runs_as_a_script(root: Path) -> None:
    assert waiter.main([]) == 2
    assert waiter.main(["only-one-arg"]) == 2

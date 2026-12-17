"""The watcher that closes the gap between an edge-triggered hook and a level.

Found on a live Claude Code run. The agent settled its task, the Stop hook
fired while the busy marker was still painted so the pane read as mid-turn,
the lap was correctly deferred, and then the agent went idle with no event
left to notice it. The run sat in `prepared` next to a perfectly ready
terminal: three tasks, zero laps.
"""

from __future__ import annotations

import os
import signal
import subprocess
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

    for _ in range(5):
        hook._leave_a_waiter(root)
    assert len(spawned) == 1


def test_a_new_generation_gets_its_own_waiter(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pitstop import hook

    armed(root)
    spawned: list[str] = []
    monkeypatch.setattr(waiter, "spawn", lambda r, g: spawned.append(g) or True)

    hook._leave_a_waiter(root)
    with state.transaction(root) as run:
        run["generation"] = "a-brand-new-generation"
    hook._leave_a_waiter(root)
    assert len(spawned) == 2
    assert spawned[1] == "a-brand-new-generation"


def test_spawn_is_detached_so_a_hook_never_waits_on_it() -> None:
    """A hook that blocks is a hook that holds up the agent.

    Read from the module file rather than through `waiter.spawn`, because the
    autouse fixture replaces that attribute and introspecting it would check
    the stub instead of the code that ships.
    """
    source = Path(waiter.__file__).read_text(encoding="utf-8")
    body = source[source.index("def spawn(") : source.index("def watch(")]
    assert "start_new_session=True" in body
    assert ".wait(" not in body
    assert "communicate" not in body


def test_the_module_runs_as_a_script(root: Path) -> None:
    assert waiter.main([]) == 2
    assert waiter.main(["only-one-arg"]) == 2


def test_a_real_spawn_exits_promptly_when_the_run_is_gone(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The one test that runs the real detached path, so it is covered too.

    Pointed at a run that does not exist, which is what a deleted temp
    directory leaves behind. It must exit on its own rather than poll out its
    full deadline.
    """
    import subprocess
    import sys

    monkeypatch.undo()
    proc = subprocess.Popen(
        [sys.executable, "-m", "pitstop.waiter", str(root / "nowhere"), "some-generation"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
        pytest.fail("the waiter kept polling a run that does not exist")
    assert proc.returncode == 0


def test_the_real_spawn_starts_a_process_that_does_the_work(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The detached path itself, end to end, not the stub the fixture installs.

    A run that is already settled makes the waiter exit on its first look, so
    this covers spawning without waiting on a poll loop.
    """
    import time

    monkeypatch.undo()
    armed(root, phase=machine.RUNNING)
    assert waiter.spawn(root, state.read(root)["generation"]) is True

    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if not _waiters_for(root):
            break
        time.sleep(0.2)
    else:
        for pid in _waiters_for(root):
            os.kill(pid, signal.SIGTERM)
        pytest.fail("the spawned waiter did not exit on a settled run")


def test_the_real_spawn_reports_failure_rather_than_raising(monkeypatch: pytest.MonkeyPatch) -> None:
    """A hook must survive a machine that cannot fork."""
    monkeypatch.undo()

    def refuse(*args, **kwargs):
        raise OSError("cannot allocate memory")

    monkeypatch.setattr(waiter.subprocess, "Popen", refuse)
    assert waiter.spawn(Path("/nonexistent"), "a-generation") is False


def test_the_waiter_module_exits_cleanly_with_the_wrong_arity() -> None:
    assert waiter.main(["one", "two", "three"]) == 2


def _waiters_for(root: Path) -> list[int]:
    """Pids of waiter processes pointed at this root, and only this root.

    Uses `pgrep` rather than walking /proc, because macOS has no /proc. That
    is the same mistake the product itself made once, and it reached CI again
    through a test helper: a platform check belongs in one place, and a test
    that invents its own is a second place for it to be wrong.
    """
    found = subprocess.run(
        ["pgrep", "-f", f"pitstop.waiter {root}"], capture_output=True, text=True, timeout=10, check=False
    )
    return [int(line) for line in found.stdout.split() if line.isdigit()]


def test_a_run_deleted_mid_poll_stops_the_waiter(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The race the stray processes were sitting in: the directory goes away."""
    run = armed(root)
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    monkeypatch.setattr(machine, "readiness", lambda owner: (False, "busy"))

    def vanish(*args, **kwargs):
        raise state.StateError("the run file is gone")

    monkeypatch.setattr(machine, "tick", vanish)
    assert waiter.watch(root, run["generation"], deadline=2.0) == "gone"


def test_main_runs_a_watch_and_returns_zero(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = armed(root, phase=machine.RUNNING)
    seen: list[tuple] = []
    monkeypatch.setattr(waiter, "watch", lambda r, g, **k: seen.append((r, g)) or "settled")
    assert waiter.main([str(root), run["generation"]]) == 0
    assert seen == [(root, run["generation"])]
    assert os.environ["PITSTOP_PROJECT_DIR"] == str(root)

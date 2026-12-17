"""What happens when things go wrong in the middle, which is when state earns its keep.

A queue that only works on a clean run is a loop. These are the cases where
the conversation is gone and the file on disk is the only thing left: a killed
process, two hooks arriving at once, a run resumed from a different directory,
and a lap interrupted between settling a task and clearing the context.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from pitstop import cli, machine, queue, state

SRC = Path(__file__).resolve().parents[1] / "src"
OWNER = {"socket": "/tmp/s", "pane": "%1", "pane_pid": 10, "pane_start": "11", "cli_pid": 12, "cli_start": "13"}


def armed(root: Path, count: int = 4) -> dict:
    run = queue.new_run(briefing="Standing instruction.")
    for index in range(count):
        queue.add(run, queue.new_task(f"task-{index}", f"do {index}"))
    run["owner"] = dict(OWNER)
    run["phase"] = machine.RUNNING
    queue.start(run)
    state.write(root, run)
    return run


def test_a_run_survives_the_process_that_made_it(root: Path) -> None:
    """The conversation is disposable; the file is not."""
    armed(root)
    with state.transaction(root) as run:
        queue.settle(run, run["tasks"][0]["id"], queue.DONE, "finished before the crash")
        machine.prepare(run)

    # A different process entirely, with nothing inherited.
    script = f"""
import json, sys
from pathlib import Path
sys.path.insert(0, {str(SRC)!r})
from pitstop import state
run = state.read(Path({str(root)!r}))
print(json.dumps({{
    "phase": run["phase"],
    "cursor": run["cursor"],
    "done": [t["note"] for t in run["tasks"] if t["status"] == "done"],
}}))
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    recovered = json.loads(result.stdout)
    assert recovered["phase"] == machine.PREPARED
    assert recovered["cursor"] == 1
    assert recovered["done"] == ["finished before the crash"]


def test_a_lap_interrupted_between_settling_and_clearing_resumes_where_it_was(root: Path) -> None:
    """The one window where a crash could lose or repeat a task."""
    armed(root)
    with state.transaction(root) as run:
        queue.settle(run, run["tasks"][0]["id"], queue.DONE)
        machine.prepare(run)
        generation = run["generation"]

    reloaded = state.read(root)
    assert reloaded["phase"] == machine.PREPARED
    assert reloaded["generation"] == generation
    assert reloaded["tasks"][0]["status"] == queue.DONE
    assert reloaded["tasks"][1]["status"] == queue.PENDING
    assert queue.current(reloaded)["title"] == "task-1"


def test_a_crash_during_clear_sent_does_not_lose_the_task(root: Path) -> None:
    """Worst case: /clear went out and the process died before the new session."""
    armed(root)
    with state.transaction(root) as run:
        queue.settle(run, run["tasks"][0]["id"], queue.DONE)
        machine.prepare(run)
        run["phase"] = machine.CLEAR_SENT

    reloaded = state.read(root)
    assert reloaded["phase"] == machine.CLEAR_SENT
    # The next session id to arrive still completes the lap.
    assert machine.act(reloaded, session_id="a-session-after-the-crash") in {
        machine.RESUME_PENDING,
        machine.RUNNING,
    }
    assert reloaded["laps"] == 1


def test_concurrent_hooks_cannot_corrupt_the_run(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hooks fire around every turn, so simultaneous writers are the normal case."""
    armed(root, count=20)

    def settle(index: int) -> None:
        with state.transaction(root) as run:
            run.setdefault("concurrent", []).append(index)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(settle, range(40)))

    run = state.read(root)
    assert sorted(run["concurrent"]) == list(range(40)), "a write was lost"
    assert len(run["tasks"]) == 20


def test_two_processes_writing_at_once_keep_every_update(root: Path) -> None:
    """Threads share a lock object; separate processes exercise the real flock."""
    armed(root)
    script = f"""
import os, sys
from pathlib import Path
sys.path.insert(0, {str(SRC)!r})
from pitstop import state
with state.transaction(Path({str(root)!r})) as run:
    run.setdefault("procs", []).append(os.getpid())
"""
    procs = [subprocess.Popen([sys.executable, "-c", script]) for _ in range(6)]
    for proc in procs:
        assert proc.wait(timeout=30) == 0
    assert len(state.read(root)["procs"]) == 6, "a process lost its write"


def test_a_run_is_readable_from_any_working_directory(root: Path, tmp_path: Path, capsys) -> None:
    """`--root` is how a script queues work from somewhere else entirely."""
    armed(root)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    cwd = os.getcwd()
    try:
        os.chdir(elsewhere)
        assert cli.main(["--root", str(root), "status", "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["total"] == 4
    finally:
        os.chdir(cwd)


def test_an_empty_queue_is_complete_rather_than_stuck(root: Path, capsys) -> None:
    cli.main(["--root", str(root), "init"])
    capsys.readouterr()
    assert cli.main(["--root", str(root), "status", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["complete"] is True
    assert payload["total"] == 0


def test_a_task_prompt_survives_every_awkward_character(root: Path, capsys) -> None:
    """Briefs are built by string joining, so quoting bugs land in the agent's lap."""
    awkward = "Use 'single' and \"double\" quotes, a $VAR, a `backtick`, 100% and a \\backslash."
    cli.main(["--root", str(root), "init"])
    cli.main(["--root", str(root), "add", "awkward", "--prompt", awkward])
    cli.main(["--root", str(root), "start"])
    capsys.readouterr()
    cli.main(["--root", str(root), "brief"])
    assert awkward in capsys.readouterr().out


def test_a_unicode_prompt_round_trips_through_disk(root: Path, capsys) -> None:
    prompt = "Rename café.py to naïve.py, keep the emoji marker 🏁 in the docstring."
    cli.main(["--root", str(root), "init"])
    cli.main(["--root", str(root), "add", "unicode", "--prompt", prompt])
    cli.main(["--root", str(root), "start"])
    capsys.readouterr()
    cli.main(["--root", str(root), "brief"])
    assert prompt in capsys.readouterr().out


def test_a_very_large_queue_does_not_degrade_the_brief(root: Path) -> None:
    """A thousand tasks is a plausible monorepo sweep."""
    run = queue.new_run()
    for index in range(1000):
        queue.add(run, queue.new_task(f"file-{index}.py", f"Add type hints to file-{index}.py."))
    state.write(root, run)

    reloaded = state.read(root)
    assert len(reloaded["tasks"]) == 1000
    text = queue.brief(reloaded)
    assert "task 1 of 1000" in text
    assert len(text) < 4000, "the brief must not grow with the queue"

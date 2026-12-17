"""The whole loop, in a real tmux pane, with a real hook subprocess.

Everything else in this suite tests a piece. This drives the product: a queue
of tasks, an agent in a pane, and nobody touching the keyboard. If pitstop
types at the wrong moment, submits a partial line, clears a context that had
not settled, or stalls a lap, it shows up here and nowhere else.

The agent is `fixtures/fake_agent.py`, which implements the four things pitstop
actually depends on. The tmux, the hook process, the state machine and the
terminal driving are all real.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from pitstop import machine, queue, state, terminal

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")

FIXTURE = Path(__file__).parent / "fixtures" / "fake_agent.py"
SRC = Path(__file__).resolve().parents[1] / "src"
SUN_PATH_LIMIT = 100
SETTLE_TIMEOUT = 60.0


def _short_dir() -> Path:
    for base in ("/tmp", tempfile.gettempdir()):
        if Path(base).is_dir():
            candidate = Path(tempfile.mkdtemp(prefix="pse2e-", dir=base))
            if len(str(candidate)) + 12 <= SUN_PATH_LIMIT:
                return candidate
    pytest.skip("no temp directory short enough for a unix socket path")


class Harness:
    """A tmux server running the fake agent, with pitstop wired into it."""

    def __init__(self, root: Path, socket: str) -> None:
        self.root, self.socket = root, socket
        self.log = root / "agent.jsonl"
        self.owner: terminal.Owner | None = None

    def start(self) -> None:
        env = {
            **os.environ,
            "PYTHONPATH": str(SRC),
            "PYTHONUNBUFFERED": "1",
            "FAKE_AGENT_LOG": str(self.log),
            "PITSTOP_PROJECT_DIR": str(self.root),
            "PATH": f"{Path(sys.executable).parent}:{os.environ.get('PATH', '')}",
        }
        subprocess.run(
            [
                "tmux",
                "-S",
                self.socket,
                "new-session",
                "-d",
                "-x",
                "120",
                "-y",
                "40",
                "-s",
                "e2e",
                sys.executable,
                str(FIXTURE),
            ],
            cwd=str(self.root),
            env=env,
            check=True,
            timeout=20,
        )
        pane = subprocess.check_output(
            ["tmux", "-S", self.socket, "display-message", "-p", "-t", "e2e", "#{pane_id}"],
            text=True,
            timeout=10,
        ).strip()
        pane_pid = int(
            subprocess.check_output(
                ["tmux", "-S", self.socket, "display-message", "-p", "-t", pane, "#{pane_pid}"],
                text=True,
                timeout=10,
            ).strip()
        )
        marker = terminal.start_marker(pane_pid)
        self.owner = terminal.Owner(
            socket=self.socket,
            pane=pane,
            pane_pid=pane_pid,
            pane_start=marker,
            cli_pid=pane_pid,
            cli_start=marker,
        )
        self._await_idle()

    def _await_idle(self, limit: float = 20.0) -> None:
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if terminal.is_idle(self.owner):
                return
            time.sleep(0.05)
        pytest.fail(f"agent never reached an idle prompt; pane:\n{self.pane_text()}")

    def pane_text(self) -> str:
        return terminal.tmux(self.owner, "capture-pane", "-p", "-t", self.owner.pane)

    def events(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines() if line.strip()]

    def pump(self, limit: float = SETTLE_TIMEOUT) -> dict:
        """Let the loop run, driving the machine the way the hooks would.

        The fake agent fires the hooks itself; this adds the out-of-band ticks
        a real harness produces by firing on tool calls too, which is what
        gives a not-ready transition its next chance.
        """
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            run = state.read(self.root)
            if run["phase"] in {machine.COMPLETE, machine.ERROR}:
                return run
            machine.tick(self.root, session_id=run.get("session_id", ""))
            time.sleep(0.1)
        return state.read(self.root)

    def stop(self) -> None:
        subprocess.run(["tmux", "-S", self.socket, "kill-server"], capture_output=True, timeout=15)


@pytest.fixture
def harness():
    directory = _short_dir()
    root = directory / "project"
    root.mkdir()
    harness = Harness(root, str(directory / "s"))
    try:
        harness.start()
        yield harness
    finally:
        harness.stop()
        shutil.rmtree(directory, ignore_errors=True)


def queue_up(harness: Harness, titles: list[str], briefing: str = "") -> dict:
    run = queue.new_run(briefing=briefing, project=str(harness.root))
    for title in titles:
        queue.add(run, queue.new_task(title, f"Do the work described by {title}."))
    run["owner"] = harness.owner.as_dict()
    run["phase"] = machine.RUNNING
    queue.start(run)
    state.write(harness.root, run)
    return run


def test_the_agent_starts_at_an_idle_prompt(harness: Harness) -> None:
    assert terminal.is_idle(harness.owner)
    assert any(event["event"] == "session_start" for event in harness.events())


def test_a_three_task_queue_runs_itself_to_completion(harness: Harness) -> None:
    """The product. Three tasks, two clears, nobody at the keyboard."""
    queue_up(harness, ["alpha", "bravo", "charlie"], briefing="Standing instruction.")
    terminal.send(harness.owner, "begin")

    run = harness.pump()
    assert run["phase"] == machine.COMPLETE, f"stalled in {run['phase']}: {run.get('last_terminal_error')}"
    assert [task["status"] for task in run["tasks"]] == [queue.DONE] * 3
    assert run["laps"] == 2


def test_every_task_was_read_from_its_own_fresh_context(harness: Harness) -> None:
    """A clear must land between each brief, or the queue is just a loop."""
    queue_up(harness, ["alpha", "bravo", "charlie"])
    terminal.send(harness.owner, "begin")
    harness.pump()

    timeline = [event["event"] for event in harness.events() if event["event"] in {"read_brief", "cleared"}]
    assert timeline == ["read_brief", "cleared", "read_brief", "cleared", "read_brief"]


def test_each_brief_names_a_different_task(harness: Harness) -> None:
    queue_up(harness, ["alpha", "bravo", "charlie"])
    terminal.send(harness.owner, "begin")
    harness.pump()

    titles = [event["title"] for event in harness.events() if event["event"] == "read_brief"]
    assert titles == ["alpha", "bravo", "charlie"]


def test_the_session_id_changes_at_every_clear(harness: Harness) -> None:
    queue_up(harness, ["alpha", "bravo"])
    terminal.send(harness.owner, "begin")
    harness.pump()

    sessions = [event["session"] for event in harness.events() if event["event"] in {"session_start", "cleared"}]
    assert len(sessions) == len(set(sessions)), "a clear reused a session id"


def test_nothing_was_typed_while_the_agent_was_busy(harness: Harness) -> None:
    """Every input must land at an idle prompt; a busy pane means a lost keystroke."""
    queue_up(harness, ["alpha", "bravo", "charlie"])
    terminal.send(harness.owner, "begin")
    harness.pump()
    # The run completes the moment the last task settles, which is before the
    # agent has finished its turn and repainted. Let it land before reading.
    harness._await_idle()

    text = harness.pane_text()
    assert "esc to interrupt" not in text.lower()
    inputs = [event["text"] for event in harness.events() if event["event"] == "input"]
    # Every line the agent received is whole: a truncated one would not match.
    assert all(line == "/clear" or line.startswith(("begin", "pitstop:")) for line in inputs), inputs


def test_the_continuation_carried_no_task_content(harness: Harness) -> None:
    """The thing that crosses the boundary is a pointer, proven on the wire."""
    queue_up(harness, ["alpha", "bravo"], briefing="A standing instruction nobody should retype.")
    terminal.send(harness.owner, "begin")
    harness.pump()

    continuations = [
        event["text"]
        for event in harness.events()
        if event["event"] == "input" and event["text"].startswith("pitstop:")
    ]
    assert continuations
    for line in continuations:
        assert "Do the work described by" not in line
        assert "A standing instruction" not in line
        assert len(line) < 120


def test_a_task_the_agent_never_settles_stalls_the_run_instead_of_advancing(harness: Harness) -> None:
    """The safety property: an unsettled task is never treated as finished."""
    run = queue_up(harness, ["alpha", "bravo"])
    task_id = run["tasks"][0]["id"]

    # A turn that ends without settling anything.
    terminal.send(harness.owner, "look busy")
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if any(event["event"] == "settled" for event in harness.events()):
            break
        time.sleep(0.1)

    # The fake agent does settle, so undo it and prove the machine will not move on.
    with state.transaction(harness.root) as live:
        live["tasks"][0]["status"] = queue.ACTIVE
        live["tasks"][0]["finished_at"] = None
        live["cursor"] = 0
        live["phase"] = machine.RUNNING

    for _ in range(10):
        machine.tick(harness.root)
        time.sleep(0.05)

    after = state.read(harness.root)
    assert after["phase"] == machine.RUNNING
    assert after["cursor"] == 0
    assert after["tasks"][0]["id"] == task_id
    assert after["tasks"][1]["status"] == queue.PENDING


def test_a_deferred_task_comes_back_round(harness: Harness) -> None:
    queue_up(harness, ["alpha", "bravo"])
    with state.transaction(harness.root) as live:
        queue.defer(live, live["tasks"][0]["id"], "blocked for now")
        machine.prepare(live)

    terminal.send(harness.owner, "begin")
    final = harness.pump()
    assert final["phase"] == machine.COMPLETE
    titles = [event["title"] for event in harness.events() if event["event"] == "read_brief"]
    assert "alpha" in titles, f"the deferred task was never retried: {titles}"


def test_a_ten_task_queue_keeps_its_shape(harness: Harness) -> None:
    """Scale is where an off-by-one in the cursor or a stale generation shows up."""
    titles = [f"task-{index:02d}" for index in range(10)]
    queue_up(harness, titles)
    terminal.send(harness.owner, "begin")

    run = harness.pump(limit=120.0)
    assert run["phase"] == machine.COMPLETE, f"stalled in {run['phase']}"
    assert run["laps"] == 9
    seen = [event["title"] for event in harness.events() if event["event"] == "read_brief"]
    assert seen == titles
    assert all(task["note"] for task in run["tasks"]), "a task settled without its note"


def test_everyday_example_hands_off_six_briefs_with_five_clears(harness: Harness) -> None:
    """Verify the demo's handoffs with real hooks, tmux and a stand-in agent."""
    from pitstop import cli

    sample = Path(__file__).resolve().parents[1] / "examples" / "everyday" / "tasks.json"
    args = ["--root", str(harness.root)]
    assert cli.main([*args, "init"]) == 0
    assert cli.main([*args, "load", str(sample)]) == 0
    with state.transaction(harness.root) as run:
        run["owner"] = harness.owner.as_dict()
        run["phase"] = machine.RUNNING
        queue.start(run)
    terminal.send(harness.owner, "begin")
    final = harness.pump()
    assert final["phase"] == machine.COMPLETE
    assert final["laps"] == 5
    assert [task["status"] for task in final["tasks"]] == [queue.DONE] * 6
    events = [e for e in harness.events() if e["event"] in {"read_brief", "cleared"}]
    assert [e["event"] for e in events] == ["read_brief", "cleared"] * 5 + ["read_brief"]
    assert [e["task_id"] for e in events[::2]] == [task["id"] for task in final["tasks"]]
    assert len({e["session"] for e in events[1::2]}) == 5

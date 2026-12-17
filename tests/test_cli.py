"""End to end through the command line, which is the only surface users touch."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pitstop import cli, machine, queue, state, terminal


@pytest.fixture(autouse=True)
def no_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default to "there is no tmux", so nothing in these tests can type anywhere."""
    monkeypatch.setattr(machine, "discover_owner", lambda: (_ for _ in ()).throw(terminal.TerminalError("no tmux")))
    monkeypatch.setattr(cli, "discover_owner", lambda: (_ for _ in ()).throw(terminal.TerminalError("no tmux")))
    monkeypatch.setattr(machine, "is_live", lambda owner: False)


def run_cli(*args: str) -> int:
    return cli.main(list(args))


def test_init_creates_a_run(root: Path, capsys) -> None:
    assert run_cli("--root", str(root), "init") == 0
    assert state.exists(root)
    assert "started run" in capsys.readouterr().out


def test_init_refuses_to_clobber_without_force(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    assert run_cli("--root", str(root), "init") == 1
    assert "--force" in capsys.readouterr().err


def test_init_force_replaces_the_run(root: Path) -> None:
    run_cli("--root", str(root), "init")
    first = state.read(root)["run_id"]
    run_cli("--root", str(root), "init", "--force")
    assert state.read(root)["run_id"] != first


def test_init_carries_a_briefing_file(root: Path, tmp_path: Path) -> None:
    briefing = tmp_path / "brief.md"
    briefing.write_text("Always run the linter.")
    run_cli("--root", str(root), "init", "--briefing-file", str(briefing))
    assert "linter" in state.read(root)["briefing"]


def test_add_appends_a_task(root: Path) -> None:
    run_cli("--root", str(root), "init")
    assert run_cli("--root", str(root), "add", "Fix auth", "--prompt", "Make it async") == 0
    assert state.read(root)["tasks"][0]["title"] == "Fix auth"


def test_add_without_a_prompt_fails_loudly(root: Path, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    run_cli("--root", str(root), "init")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    assert run_cli("--root", str(root), "add", "No prompt") == 1
    assert "--prompt" in capsys.readouterr().err


def test_add_attaches_metadata(root: Path) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "t", "--prompt", "p", "--metadata", '{"path": "a.py"}')
    assert state.read(root)["tasks"][0]["metadata"] == {"path": "a.py"}


def test_load_reads_a_json_array(root: Path, tmp_path: Path) -> None:
    source = tmp_path / "tasks.json"
    source.write_text(json.dumps([{"title": "one", "prompt": "do one"}, {"title": "two", "prompt": "do two"}]))
    run_cli("--root", str(root), "init")
    assert run_cli("--root", str(root), "load", str(source)) == 0
    assert len(state.read(root)["tasks"]) == 2


def test_load_reads_jsonl(root: Path, tmp_path: Path) -> None:
    source = tmp_path / "tasks.jsonl"
    source.write_text('{"title":"one","prompt":"do one"}\n{"title":"two","prompt":"do two"}\n')
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "load", str(source))
    assert len(state.read(root)["tasks"]) == 2


def test_load_expands_a_template_over_plain_lines(root: Path, tmp_path: Path) -> None:
    source = tmp_path / "files.txt"
    source.write_text("# a comment\nsrc/a.py\nsrc/b.py\n\n")
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "load", str(source), "--prompt-template", "Add type hints to {item}.")
    tasks = state.read(root)["tasks"]
    assert len(tasks) == 2
    assert tasks[0]["prompt"] == "Add type hints to src/a.py."
    assert tasks[1]["metadata"]["item"] == "src/b.py"


def test_load_rejects_an_empty_file(root: Path, tmp_path: Path, capsys) -> None:
    source = tmp_path / "empty.txt"
    source.write_text("\n\n")
    run_cli("--root", str(root), "init")
    assert run_cli("--root", str(root), "load", str(source)) == 1
    assert "no tasks" in capsys.readouterr().err


def test_start_prints_the_brief_and_marks_active(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "First", "--prompt", "Do the thing")
    assert run_cli("--root", str(root), "start") == 0
    assert "Do the thing" in capsys.readouterr().out
    assert state.read(root)["tasks"][0]["status"] == queue.ACTIVE


def test_start_refuses_an_empty_queue(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    assert run_cli("--root", str(root), "start") == 1
    assert "empty" in capsys.readouterr().err


def test_done_settles_and_arms_the_next_lap(root: Path) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    run_cli("--root", str(root), "add", "b", "--prompt", "p")
    run_cli("--root", str(root), "start")
    assert run_cli("--root", str(root), "done", "--note", "did it") == 0
    run = state.read(root)
    assert run["tasks"][0]["status"] == queue.DONE
    assert run["tasks"][0]["note"] == "did it"
    assert run["phase"] == machine.PREPARED


def test_done_on_the_last_task_completes_the_run(root: Path) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "only", "--prompt", "p")
    run_cli("--root", str(root), "start")
    run_cli("--root", str(root), "done")
    assert state.read(root)["phase"] == machine.COMPLETE


def test_defer_requires_a_reason(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    run_cli("--root", str(root), "start")
    with pytest.raises(SystemExit):
        run_cli("--root", str(root), "defer")
    assert run_cli("--root", str(root), "defer", "--reason", "blocked on CI") == 0
    assert state.read(root)["tasks"][0]["note"] == "blocked on CI"


def test_fail_is_terminal(root: Path) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    run_cli("--root", str(root), "start")
    run_cli("--root", str(root), "fail", "--note", "impossible")
    assert state.read(root)["tasks"][0]["status"] == queue.FAILED
    assert state.read(root)["phase"] == machine.COMPLETE


def test_brief_prints_what_the_agent_reads(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init", "--briefing", "Never push.")
    run_cli("--root", str(root), "add", "Task", "--prompt", "The instruction")
    run_cli("--root", str(root), "start")
    capsys.readouterr()
    run_cli("--root", str(root), "brief")
    out = capsys.readouterr().out
    assert "The instruction" in out
    assert "Never push." in out


def test_brief_json_is_parseable(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "Task", "--prompt", "p")
    run_cli("--root", str(root), "start")
    capsys.readouterr()
    run_cli("--root", str(root), "brief", "--json")
    assert json.loads(capsys.readouterr().out)["task"]["title"] == "Task"


def test_status_json_is_parseable(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    capsys.readouterr()
    run_cli("--root", str(root), "status", "--json")
    payload = json.loads(capsys.readouterr().out)
    assert payload["total"] == 1
    assert payload["complete"] is False


def test_status_renders_without_a_tty(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    capsys.readouterr()
    assert run_cli("--root", str(root), "status") == 0
    assert "run" in capsys.readouterr().out


def test_list_filters_by_status(root: Path, capsys) -> None:
    """Titles are distinctive on purpose: a bare "a"/"b" collides with hex task ids."""
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "SETTLED-TASK", "--prompt", "p")
    run_cli("--root", str(root), "add", "PENDING-TASK", "--prompt", "p")
    run_cli("--root", str(root), "start")
    run_cli("--root", str(root), "done")
    capsys.readouterr()
    run_cli("--root", str(root), "list", "--status", "done")
    out = capsys.readouterr().out
    assert "SETTLED-TASK" in out
    assert "PENDING-TASK" not in out


def test_list_without_a_filter_shows_everything(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "SETTLED-TASK", "--prompt", "p")
    run_cli("--root", str(root), "add", "PENDING-TASK", "--prompt", "p")
    run_cli("--root", str(root), "start")
    run_cli("--root", str(root), "done")
    capsys.readouterr()
    run_cli("--root", str(root), "list")
    out = capsys.readouterr().out
    assert "SETTLED-TASK" in out and "PENDING-TASK" in out


def test_list_marks_the_cursor(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "FIRST", "--prompt", "p")
    run_cli("--root", str(root), "add", "SECOND", "--prompt", "p")
    run_cli("--root", str(root), "start")
    capsys.readouterr()
    run_cli("--root", str(root), "list")
    cursor_rows = [line for line in capsys.readouterr().out.splitlines() if line.startswith("\u25b6")]
    assert len(cursor_rows) == 1
    assert "FIRST" in cursor_rows[0]


def test_a_missing_run_reports_the_fix(root: Path, capsys) -> None:
    assert run_cli("--root", str(root), "status") == 1
    assert "pitstop init" in capsys.readouterr().err


def test_reset_rearms_from_error(root: Path) -> None:
    run_cli("--root", str(root), "init")
    with state.transaction(root) as run:
        run["phase"] = machine.ERROR
        run["last_terminal_error"] = "stuck"
    run_cli("--root", str(root), "reset")
    assert state.read(root)["phase"] == machine.RUNNING
    assert "last_terminal_error" not in state.read(root)


def test_install_and_uninstall_round_trip(root: Path) -> None:
    assert run_cli("--root", str(root), "install") == 0
    settings = root / ".claude" / "settings.json"
    assert settings.is_file()
    assert run_cli("--root", str(root), "uninstall") == 0
    assert json.loads(settings.read_text()).get("hooks", {}) == {}


def test_doctor_reports_failures_without_crashing(root: Path, capsys) -> None:
    code = run_cli("--root", str(root), "doctor")
    out = capsys.readouterr().out
    assert code == 1
    assert "run file present" in out


def test_doctor_json_lists_every_check(root: Path, capsys) -> None:
    run_cli("--root", str(root), "doctor", "--json")
    checks = json.loads(capsys.readouterr().out)
    assert {"check", "ok", "detail"} <= set(checks[0])


def test_version_is_exposed(capsys) -> None:
    with pytest.raises(SystemExit):
        run_cli("--version")
    assert "pitstop" in capsys.readouterr().out


def test_a_full_three_task_run_settles_everything(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole product in one test: three tasks, three laps, nothing left open."""
    sent: list[str] = []
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    monkeypatch.setattr(machine, "readiness", lambda owner: (True, "ready"))
    monkeypatch.setattr(machine, "send", lambda owner, text: sent.append(text))

    run_cli("--root", str(root), "init")
    for name in ("a", "b", "c"):
        run_cli("--root", str(root), "add", name, "--prompt", f"do {name}")
    with state.transaction(root) as run:
        run["owner"] = {
            "socket": "/tmp/s",
            "pane": "%1",
            "pane_pid": 1,
            "pane_start": 2,
            "cli_pid": 3,
            "cli_start": 4,
        }
    run_cli("--root", str(root), "start")

    for lap in range(3):
        run_cli("--root", str(root), "done", "--note", f"lap {lap}")
        machine.tick(root, session_id=f"session-{lap}")

    run = state.read(root)
    assert run["phase"] == machine.COMPLETE
    assert [task["status"] for task in run["tasks"]] == [queue.DONE] * 3
    assert sent.count("/clear") == 2
    assert run["laps"] == 2


def _bind(root: Path) -> None:
    with state.transaction(root) as run:
        run["owner"] = {
            "socket": "/tmp/s",
            "pane": "%1",
            "pane_pid": 1,
            "pane_start": "2",
            "cli_pid": 3,
            "cli_start": "4",
        }


def test_brief_refuses_to_serve_the_next_task_while_a_clear_is_owed(root: Path, capsys) -> None:
    """The bug a live Claude Code run exposed: three tasks, zero laps.

    The agent settled a task and pulled the next brief in the same turn, over
    and over, so the terminal never went idle, the hook never got to send
    `/clear`, and the whole queue ran in one context. Nothing stopped it,
    because `brief` answered while a clear was owed.
    """
    run_cli("--root", str(root), "init")
    for name in ("FIRST-TASK", "SECOND-TASK"):
        run_cli("--root", str(root), "add", name, "--prompt", f"do {name}")
    run_cli("--root", str(root), "start")
    _bind(root)
    run_cli("--root", str(root), "done", "--note", "did it")
    capsys.readouterr()

    run_cli("--root", str(root), "brief")
    out = capsys.readouterr().out
    assert "Stop here" in out
    assert "SECOND-TASK" not in out
    assert "do SECOND-TASK" not in out


def test_the_hold_is_machine_readable_too(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    for name in ("FIRST-TASK", "SECOND-TASK"):
        run_cli("--root", str(root), "add", name, "--prompt", f"do {name}")
    run_cli("--root", str(root), "start")
    _bind(root)
    run_cli("--root", str(root), "done")
    capsys.readouterr()

    run_cli("--root", str(root), "brief", "--json")
    payload = json.loads(capsys.readouterr().out)
    assert payload["hold"] is True
    assert payload["task"] is None


def test_settling_tells_the_agent_to_stop(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    for name in ("a", "b"):
        run_cli("--root", str(root), "add", name, "--prompt", "p")
    run_cli("--root", str(root), "start")
    _bind(root)
    capsys.readouterr()
    run_cli("--root", str(root), "done", "--note", "x")
    out = capsys.readouterr().out
    assert "Stop here" in out
    assert "about to be cleared" in out


def test_the_last_task_does_not_tell_the_agent_to_wait_for_a_clear(root: Path, capsys) -> None:
    """A complete run has no next context coming, so saying so would hang the agent."""
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "only", "--prompt", "p")
    run_cli("--root", str(root), "start")
    _bind(root)
    capsys.readouterr()
    run_cli("--root", str(root), "done")
    out = capsys.readouterr().out
    assert "complete" in out.lower()
    assert "Stop here" not in out


def test_an_unbound_run_still_serves_briefs_for_manual_clearing(root: Path, capsys) -> None:
    """Outside tmux nothing will deliver a clear, so holding would strand the user."""
    run_cli("--root", str(root), "init")
    for name in ("FIRST-TASK", "SECOND-TASK"):
        run_cli("--root", str(root), "add", name, "--prompt", f"do {name}")
    run_cli("--root", str(root), "start")
    run_cli("--root", str(root), "done")
    capsys.readouterr()

    run_cli("--root", str(root), "brief")
    out = capsys.readouterr().out
    assert "SECOND-TASK" in out
    assert "Stop here" not in out


def test_the_brief_tells_the_agent_to_end_its_turn(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "task", "--prompt", "do it")
    capsys.readouterr()
    run_cli("--root", str(root), "start")
    out = capsys.readouterr().out
    assert "END YOUR TURN" in out
    assert "Do not fetch another task" in out


def test_status_shows_a_wait_with_its_reason(root: Path, capsys) -> None:
    """A stalled run that says nothing is the failure users cannot debug."""
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    with state.transaction(root) as run:
        run["phase"] = machine.PREPARED
        run["waiting_reason"] = "the pane shows 'esc to interrupt', so the agent reads as mid-turn"
        run["waiting_since"] = __import__("time").time() - 5
    capsys.readouterr()
    run_cli("--root", str(root), "status")
    out = capsys.readouterr().out
    assert "waiting" in out
    assert "esc to interrupt" in out


def test_status_escalates_a_long_wait_to_a_stall_with_the_way_out(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    with state.transaction(root) as run:
        run["phase"] = machine.PREPARED
        run["waiting_reason"] = "the pane is in copy mode"
        run["waiting_since"] = __import__("time").time() - machine.STALL_SECONDS - 60
    capsys.readouterr()
    run_cli("--root", str(root), "status")
    out = capsys.readouterr().out
    assert "stalled" in out
    assert "pitstop doctor" in out
    assert "pitstop reset" in out


def test_status_json_carries_the_wait_for_an_agent_to_read(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    with state.transaction(root) as run:
        run["phase"] = machine.PREPARED
        run["waiting_reason"] = "the pane is in copy mode"
        run["waiting_since"] = __import__("time").time() - machine.STALL_SECONDS - 60
    capsys.readouterr()
    run_cli("--root", str(root), "status", "--json")
    payload = json.loads(capsys.readouterr().out)
    assert payload["stalled"] is True
    assert payload["waiting_reason"] == "the pane is in copy mode"
    assert payload["waiting_seconds"] > machine.STALL_SECONDS


def test_durations_read_naturally_at_every_scale() -> None:
    assert cli._duration(5) == "5s"
    assert cli._duration(89) == "89s"
    assert cli._duration(120) == "2m"
    assert cli._duration(3600) == "60m"
    assert cli._duration(7200) == "2.0h"


def test_doctor_reports_a_stalled_run_as_a_failed_check(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    with state.transaction(root) as run:
        run["phase"] = machine.PREPARED
        run["waiting_reason"] = "the pane is in copy mode"
        run["waiting_since"] = __import__("time").time() - machine.STALL_SECONDS - 60
    capsys.readouterr()
    run_cli("--root", str(root), "doctor", "--json")
    checks = {c["check"]: c for c in json.loads(capsys.readouterr().out)}
    assert checks["run is making progress"]["ok"] is False
    assert "copy mode" in checks["run is making progress"]["detail"]


def test_doctor_passes_the_progress_check_on_a_healthy_run(root: Path, capsys) -> None:
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "a", "--prompt", "p")
    run_cli("--root", str(root), "start")
    capsys.readouterr()
    run_cli("--root", str(root), "doctor", "--json")
    checks = {c["check"]: c for c in json.loads(capsys.readouterr().out)}
    assert checks["run is making progress"]["ok"] is True
    assert "not waiting" in checks["run is making progress"]["detail"]


def test_load_rejects_a_task_object_that_is_not_an_object(root: Path, tmp_path: Path, capsys) -> None:
    source = tmp_path / "bad.json"
    source.write_text(json.dumps(["just a string"]))
    run_cli("--root", str(root), "init")
    assert run_cli("--root", str(root), "load", str(source)) == 1
    assert "expected a task object" in capsys.readouterr().err


def test_add_reads_a_prompt_from_a_file(root: Path, tmp_path: Path) -> None:
    prompt = tmp_path / "prompt.md"
    prompt.write_text("The long form instruction.\nOver several lines.")
    run_cli("--root", str(root), "init")
    run_cli("--root", str(root), "add", "t", "--prompt-file", str(prompt))
    assert "several lines" in state.read(root)["tasks"][0]["prompt"]


def test_fail_and_defer_can_name_a_task_that_is_not_the_cursor(root: Path) -> None:
    run_cli("--root", str(root), "init")
    for name in ("first", "second"):
        run_cli("--root", str(root), "add", name, "--prompt", "p")
    run_cli("--root", str(root), "start")
    second = state.read(root)["tasks"][1]["id"]
    run_cli("--root", str(root), "fail", second, "--note", "known bad")
    assert state.read(root)["tasks"][1]["status"] == queue.FAILED
    assert state.read(root)["tasks"][0]["status"] == queue.ACTIVE


def test_the_status_tally_accounts_for_every_task(root: Path, capsys) -> None:
    """A line whose numbers do not add up makes a reader hunt for the missing one.

    `active` had nowhere to appear, so a five-task run mid-flight printed four.
    """
    run_cli("--root", str(root), "init")
    for name in ("a", "b", "c", "d", "e"):
        run_cli("--root", str(root), "add", name, "--prompt", "p")
    run_cli("--root", str(root), "start")
    _bind(root)
    run_cli("--root", str(root), "done")
    capsys.readouterr()

    run_cli("--root", str(root), "status")
    line = next(ln for ln in capsys.readouterr().out.splitlines() if "done" in ln and "pending" in ln)
    # The bar shares the line with the tally, so take the tally side of the gap.
    tally = line.split("  ", 1)[1]
    numbers = [int(part.split()[0]) for part in tally.split("·")]
    assert sum(numbers) == 5, f"the tally does not add up to the queue: {tally!r}"
    assert "active" in tally


def test_everyday_queue_loads_without_git_and_hands_off_independent_files(root, capsys):
    sample = Path(__file__).resolve().parents[1] / "examples" / "everyday" / "tasks.json"
    assert run_cli("--root", str(root), "init") == 0
    assert run_cli("--root", str(root), "load", str(sample)) == 0
    assert run_cli("--root", str(root), "start") == 0
    tasks = state.read(root)["tasks"]
    assert len({task["metadata"]["file"] for task in tasks}) == len(tasks) == 6
    for task in tasks:
        capsys.readouterr()
        assert run_cli("--root", str(root), "brief", "--json") == 0
        brief = json.loads(capsys.readouterr().out)
        assert brief["task"]["id"] == task["id"]
        assert brief["task"]["prompt"] == task["prompt"]
        assert brief["task"]["metadata"] == {"file": task["metadata"]["file"]}
        assert run_cli("--root", str(root), "done", "--note", "Example reviewed") == 0
    assert state.read(root)["phase"] == machine.COMPLETE

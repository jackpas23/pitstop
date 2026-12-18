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


def test_list_json_filters_by_status_without_modifying_the_queue(root, capsys):
    opts = ("--root", str(root))
    assert run_cli(*opts, "setup", "-t", "First", "-t", "Second") == 0
    assert run_cli(*opts, "start") == 0
    assert run_cli(*opts, "done", "--note", "OK") == 0
    original = state.read(root)["tasks"]
    capsys.readouterr()
    assert run_cli(*opts, "list", "--json", "--status", "done") == 0
    assert json.loads(capsys.readouterr().out) == [original[0]]
    assert run_cli(*opts, "list", "--status", "failed", "--json") == 0
    assert json.loads(capsys.readouterr().out) == []
    assert run_cli(*opts, "list", "--json") == 0
    assert json.loads(capsys.readouterr().out) == original
    assert state.read(root)["tasks"] == original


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


def test_demo_sets_up_six_real_files_and_local_hooks_without_touching_parent(root, capsys, monkeypatch):
    from pitstop import install

    parent = queue.new_run(briefing="Existing work")
    state.write(root, parent)
    before = state.run_path(root).read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(machine, "bind", lambda run: pytest.fail("demo may not attach to a pane"))
        assert run_cli("--root", str(root), "demo", "--json") == 0
    result = json.loads(capsys.readouterr().out)
    demo = root / "pitstop-demo"
    assert Path(result["root"]) == demo
    assert result["total"] == 6
    payload = state.read(demo)
    assert payload["phase"] == machine.IDLE and not payload.get("owner")
    assert len(payload["tasks"]) == 6
    samples = Path(__file__).resolve().parents[1] / "examples" / "everyday"
    for task in payload["tasks"]:
        filename = task["metadata"]["file"]
        assert task["status"] == queue.PENDING
        assert (demo / filename).read_bytes() == (samples / filename).read_bytes()
    assert (demo / "tasks.json").read_bytes() == (samples / "tasks.json").read_bytes()
    assert install.plan(install.settings_path(demo, scope="local")) == []
    assert not install.settings_path(demo, scope="project").exists()
    assert not (root / ".claude").exists()
    assert before == state.run_path(root).read_bytes()
    assert run_cli("--root", str(demo), "start") == 0
    assert "Who can print 200 menus" in capsys.readouterr().out


def test_demo_prints_the_next_commands(root, capsys):
    assert run_cli("--root", str(root), "demo") == 0
    out = capsys.readouterr().out
    assert "pitstop-demo" in out and "pitstop list" in out and "pitstop start" in out
    assert "claude" in out and "tmux" in out


def test_demo_refuses_existing_destination_or_symlink(root, capsys):
    target = root / "pitstop-demo"
    target.mkdir()
    existing = target / "quotes.csv"
    existing.write_text("personal data")
    assert run_cli("--root", str(root), "demo") == 1
    assert "already exists" in capsys.readouterr().err
    assert existing.read_text() == "personal data"
    assert list(target.iterdir()) == [existing]
    target.rename(root / "other")
    target.symlink_to(root / "other", target_is_directory=True)
    assert run_cli("--root", str(root), "demo") == 1
    assert existing.read_text() == "personal data"


def test_demo_missing_input_does_not_leave_partial_setup_or_block_normal_use(root, monkeypatch, capsys):
    from pitstop import demo

    monkeypatch.setattr(demo, "SAMPLES", root / "missing")
    assert run_cli("--root", str(root), "demo") == 1
    assert "demo" in capsys.readouterr().err
    assert not (root / "pitstop-demo").exists()
    assert run_cli("--root", str(root), "init") == 0


def test_installed_hook_uses_the_cli_in_an_isolated_tool_environment(root, monkeypatch):
    from pitstop import hook, install

    assert run_cli("--root", str(root), "install", "--scope", "local") == 0
    settings = json.loads(install.settings_path(root, scope="local").read_text())
    for event in install.HOOK_EVENTS:
        assert settings["hooks"][event][0]["hooks"][0]["command"] == "pitstop hook"
    calls = []
    monkeypatch.setattr(hook, "main", lambda: calls.append(True) or 0)
    assert run_cli("hook") == 0
    assert calls == [True]


def test_setup_one_command_from_checklist_skips_completed_tasks_and_prose(root, capsys):
    from pitstop import install

    todo = root / "todo.md"
    todo.write_text("# Reviews\nSome background\n- [x] Already handled\n- [ ] Compare quotes\n* [ ] Write a reply\n")
    settings = install.settings_path(root, scope="local")
    settings.parent.mkdir()
    settings.write_text('{"model": "test"}')
    assert run_cli("--root", str(root), "setup", str(todo), "--briefing", "Draft only.", "--json") == 0
    assert json.loads(capsys.readouterr().out)["total"] == 2
    run = state.read(root)
    assert [t["prompt"] for t in run["tasks"]] == ["Compare quotes", "Write a reply"]
    assert run["briefing"] == "Draft only." and run["phase"] == machine.IDLE
    assert "owner" not in run
    assert not install.plan(settings)
    assert json.loads(settings.read_text())["model"] == "test"
    assert not install.settings_path(root).exists()
    assert run_cli("--root", str(root), "setup", str(todo)) == 1
    assert "pitstop load" in capsys.readouterr().err
    assert state.read(root) == run


def test_setup_accepts_tasks_without_a_file_and_explains_how_to_start(root, capsys):
    assert run_cli("--root", str(root), "setup", "-t", "Draft an email", "-t", "Review a PR") == 0
    out = capsys.readouterr().out
    assert "2 tasks" in out and "pitstop list" in out and "pitstop start" in out and "tmux" in out
    assert [t["prompt"] for t in state.read(root)["tasks"]] == ["Draft an email", "Review a PR"]


def test_setup_dry_run_from_stdin_supports_templates_and_briefing_files(root, monkeypatch, capsys):
    import io

    guide = root / "instructions.txt"
    guide.write_text("One paragraph each.")
    monkeypatch.setattr("sys.stdin", io.StringIO("a.md\nb.md\n"))
    assert (
        run_cli(
            "--root",
            str(root),
            "setup",
            "-",
            "--dry-run",
            "--json",
            "--prompt-template",
            "Summarize {item}",
            "--briefing-file",
            str(guide),
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert [t["prompt"] for t in result["tasks"]] == ["Summarize a.md", "Summarize b.md"]
    assert result["briefing"] == "One paragraph each."
    assert not (root / ".claude").exists()
    assert not (root / ".pitstop").exists()


@pytest.mark.parametrize("content", ["", " \n#comment", "{broken", '[{"title":"x"}]', "- [X] Done", None])
def test_setup_avoids_partial_changes_for_bad_inputs(root, content, capsys):
    path = root / "tasks.txt"
    if content is not None:
        path.write_text(content)
    assert run_cli("--root", str(root), "setup", str(path)) == 1
    err = capsys.readouterr().err
    assert "pitstop" in err and "Traceback" not in err
    assert not (root / ".pitstop").exists()
    assert not (root / ".claude").exists()


def test_setup_invalid_settings_leaves_no_new_queue(root, capsys):
    settings = root / ".claude" / "settings.local.json"
    settings.parent.mkdir()
    settings.write_text("{bad")
    assert run_cli("--root", str(root), "setup", "-t", "Compare prices") == 1
    assert settings.read_text() == "{bad" and not state.exists(root)
    assert "JSON" in capsys.readouterr().err


def test_setup_preview_json_list_preserves_task_data_and_briefing(root, capsys):
    path = Path(__file__).parents[1] / "examples" / "everyday" / "tasks.json"
    assert run_cli("--root", str(root), "setup", str(path), "--dry-run", "--briefing", "Leave files unchanged.") == 0
    out = capsys.readouterr().out
    assert "quotes.csv" in out and "Who can print 200" in out
    assert "Leave files unchanged." in out and "shipping.diff" in out
    assert not list(root.iterdir())


def test_plain_line_is_only_shown_once_in_brief(root):
    task = cli._parse_tasks("Write an invitation", default_prompt=None)[0]
    run = queue.new_run()
    queue.add(run, task)
    assert queue.brief(run).count("Write an invitation") == 1
    assert task["metadata"]["item"] == "Write an invitation"


def test_status_times_only_complete_handoffs_and_ignores_cutoff_or_reset_history(root, capsys):
    run = queue.new_run()
    run["laps"] = 4
    run["history"] = [
        {"at": at, "event": event}
        for event, at in [
            ("resumed", 1),
            ("prepared", 2),
            ("clear_sent", 2.4),
            ("cleared", 3),
            ("resumed", 3.5),
            ("prepared", 4),
            ("reset", 7),
            ("resumed", 9),
            ("prepared", 10),
            ("resumed", 10.5),
            ("prepared", 11),
        ]
    ]
    state.write(root, run)
    assert run_cli("--root", str(root), "status", "--json") == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["handoffs"] == {"samples": 2, "median_seconds": 1, "last_seconds": 0.5}
    assert run_cli("--root", str(root), "status") == 0
    assert "median handoff 1.00s" in capsys.readouterr().out


def test_status_has_no_made_up_timing_before_the_first_handoff(root, capsys):
    state.write(root, queue.new_run())
    assert run_cli("--root", str(root), "status", "--json") == 0
    assert json.loads(capsys.readouterr().out)["handoffs"] == {
        "samples": 0,
        "median_seconds": None,
        "last_seconds": None,
    }


def test_preview_shows_plain_tasks_once(root, capsys):
    assert run_cli("--root", str(root), "setup", "-t", "Draft an email", "--dry-run") == 0
    assert capsys.readouterr().out.count("Draft an email") == 1


@pytest.mark.parametrize("inside", [True, False])
@pytest.mark.parametrize("launcher", [None, "custom-launcher"])
def test_run_opens_claude_in_this_project_and_only_starts_tmux_when_needed(root, monkeypatch, inside, launcher):
    import shutil
    import subprocess
    import sys

    assert run_cli("--root", str(root), "setup", "-t", "Review notes") == 0
    before = state.run_path(root).read_bytes()
    if inside:
        monkeypatch.setenv("TMUX", "/tmp/tmux-example/socket,123,0")
    else:
        monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: f"/opt/bin/{name}")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    calls = []
    monkeypatch.setattr(
        subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw)) or subprocess.CompletedProcess(cmd, 0)
    )
    flags = ["--launcher", launcher] if launcher else []
    assert run_cli("--root", str(root), "run", *flags) == 0
    ((cmd, options),) = calls
    assert options["cwd"] == root
    assert cmd[:-2] == ([] if inside else ["/opt/bin/tmux", "new-session"])
    assert cmd[-2] == "/opt/bin/" + (launcher or "claude") and "pitstop start" in cmd[-1]
    assert state.run_path(root).read_bytes() == before


def test_run_refuses_missing_hooks_empty_queue_and_running_queue(root, capsys, monkeypatch):
    monkeypatch.setenv("HOME", str(root / "home"))
    assert run_cli("--root", str(root), "init") == 0
    assert run_cli("--root", str(root), "run") == 1
    assert "empty" in capsys.readouterr().err
    assert run_cli("--root", str(root), "add", "Test", "--prompt", "Test") == 0
    assert run_cli("--root", str(root), "run") == 1
    assert "pitstop install --scope local" in capsys.readouterr().err
    assert run_cli("--root", str(root), "start") == 0
    assert run_cli("--root", str(root), "run") == 1
    assert "pitstop status" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["tmux", "claude", "tty"])
def test_run_explains_what_is_missing_before_launching(root, monkeypatch, capsys, missing):
    import shutil
    import sys

    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None if name == missing else f"/opt/bin/{name}")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: missing != "tty")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: missing != "tty")
    assert run_cli("--root", str(root), "setup", "-t", "Draft a reply") == 0
    assert run_cli("--root", str(root), "run") == 1
    assert ("terminal" if missing == "tty" else missing) in capsys.readouterr().err
    assert state.read(root)["phase"] == machine.IDLE

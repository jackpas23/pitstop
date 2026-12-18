"""One goal over many contexts. Exercise the actual generated hooks via the CLI."""

import contextlib
import io
import json
import os
import shlex
import sys
from pathlib import Path

import pytest

from pitstop import cli, machine, queue, state, terminal, waiter

OWNER = terminal.Owner("/tmp/tmux", "%2", 1, "abc", 2, "def")
GOAL = "Reconcile fictional orders. No payments. Keep currency in CAD."


def report(step, *, result="Verified 2 rows", facts=None, next_step="Read the next page", status="continue"):
    record = {"step": step, "result": result, "facts": facts or {}, "next": next_step, "status": status}
    return "Checked.\nPITSTOP " + json.dumps(record)


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = tmp_path / "example project"
    project.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setenv("PITSTOP_STATE_HOME", str(tmp_path / "private store"))
    monkeypatch.setattr(machine, "discover_owner", lambda: OWNER)
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    monkeypatch.setattr(machine, "readiness", lambda owner: (False, "waiting"))
    return project


def command(*args, code=0):
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        assert cli.main(["focus", *args]) == code, output.getvalue()
    return output.getvalue()


def status(task):
    return json.loads(command("--status", task, "--json"))


class Session:
    def __init__(self, root, arguments):
        plugin = Path(arguments[arguments.index("--plugin-dir") + 1])
        self.private = plugin.parent
        self.start = arguments[-1]
        self.root = root
        self.task = self.private.parent.name
        self.hooks = json.loads((plugin / "hooks/hooks.json").read_text())["hooks"]
        self.session = "original"

    def emit(self, event, **payload):
        args = shlex.split(self.hooks[event][0]["hooks"][0]["command"])
        assert args[:4] == [sys.executable, "-m", "pitstop", "hook"]
        assert args[-2:] == ["||", "true"]
        entry = dict(cwd=str(self.root), session_id=self.session, hook_event_name=event)
        entry.update(payload)
        output = io.StringIO()
        with pytest.MonkeyPatch.context() as mp, contextlib.redirect_stdout(output):
            mp.setattr(sys, "stdin", io.StringIO(json.dumps(entry)))
            assert cli.main(args[3:-2]) == 0
        return json.loads(output.getvalue() or "{}")

    def begin(self):
        self.emit("SessionStart", source="startup")
        return self.emit("UserPromptSubmit", prompt=self.start)["hookSpecificOutput"]["additionalContext"]

    def stop(self, text, **kwargs):
        return self.emit("Stop", last_assistant_message=text, **kwargs)

    def usage(self, tokens, message=None):
        path = self.private / f"{self.session}.jsonl"
        usage = {"input_tokens": 5, "cache_read_input_tokens": tokens - 5, "cache_creation_input_tokens": 0}
        entry = {"type": "assistant", "sessionId": self.session, "message": {"usage": usage}}
        entry["message"]["content"] = [{"type": "text", "text": message or report(1)}]
        path.write_text(json.dumps(entry))
        return str(path)


def run(monkeypatch, action, *args, launcher="claude"):
    runs = []

    def launch(root, executable, arguments):
        assert executable == launcher
        assert os.environ["PITSTOP_CHAT_SESSION"] == "1"
        assert "--settings" not in arguments and GOAL not in " ".join(arguments)
        session = Session(root, arguments)
        runs.append(session)
        action(session)
        return 0

    previous = os.environ.get("PITSTOP_CHAT_SESSION")
    monkeypatch.setattr(cli, "_launch", launch)
    output = command(*args, "--launcher", launcher)
    assert os.environ.get("PITSTOP_CHAT_SESSION") == previous
    assert len(runs) == 1 and runs[0].task in output
    assert not runs[0].private.exists()
    return runs[0].task


def test_one_goal_survives_native_compaction_and_finishes_without_clearing(project, monkeypatch, no_detached_waiters):
    def work(s):
        assert GOAL in s.begin()
        update = report(1, result="Read A", facts={"code": "HAWK-302", "tax": "old"})
        action = s.stop(update, transcript_path=s.usage(999, update))
        assert action["hookSpecificOutput"]["hookEventName"] == "Stop"
        assert "milestone 2" in action["hookSpecificOutput"]["additionalContext"]
        assert not s.stop(update)
        next_action = s.stop(report(2, facts={"tax": "new"}), stop_hook_active=True)
        assert "milestone 3" in next_action["hookSpecificOutput"]["additionalContext"]
        for _ in range(3):
            response = s.emit("SessionStart", source="compact")
            context = response["hookSpecificOutput"]["additionalContext"]
            assert GOAL in context and "HAWK-302" in context and "new" in context and "old" not in context
            assert "Read A" in context and "Read the next page" in context
            assert "decision" not in response
        assert "decision" not in s.stop(report(3, status="complete", next_step="", result="CAD 47"))
        assert not s.emit("SessionStart", source="compact")
        assert not s.stop(report(4))

    task = run(monkeypatch, work, GOAL, "--auto-at", "1000")
    saved = status(task)
    assert saved["status"] == "complete" and saved["goal"] == GOAL
    assert saved["compactions"] == 3 and saved["refreshes"] == 0
    assert len(saved["steps"]) == 3 and saved["steps"][-1]["result"] == "CAD 47"
    assert saved["facts"] == {"code": "HAWK-302", "tax": "new"}
    assert not no_detached_waiters
    assert not list(project.iterdir())


def test_multiple_verified_refreshes_retain_first_decision_and_only_send_constants(
    project, monkeypatch, no_detached_waiters
):
    sent = []
    monkeypatch.setattr(machine, "send", lambda owner, text: sent.append(text))

    def work(s):
        s.begin()
        for n in (1, 2, 3):
            monkeypatch.setattr(machine, "readiness", lambda owner: (False, "busy"))
            message = report(n, result=f"checked order {n}", facts={"order": "C-492"} if n == 1 else {})
            reply = s.stop(message, transcript_path=s.usage(1000, message))
            assert "decision" not in reply
            assert status(s.task)["steps"][-1]["step"] == n
            assert not s.stop(message)
            monkeypatch.setattr(machine, "readiness", lambda owner: (True, ""))
            assert waiter.watch(s.private, no_detached_waiters[-1], deadline=1) == "acted"
            assert sent[-1] == "/clear"
            assert not s.emit("SessionStart", source="clear")
            s.emit("SessionEnd", reason="clear")
            s.session = f"fresh-{n}"
            resume = s.emit("SessionStart", source="clear")
            text = resume["hookSpecificOutput"]["additionalContext"]
            assert GOAL in text and "C-492" in text and f"checked order {n}" in text
            assert not s.emit("SessionStart", source="clear")
            assert sent[-1] == machine.HANDOFF_PROMPT
            s.emit("UserPromptSubmit", prompt=sent[-1])
        final = report(4, status="complete", next_step="")
        s.stop(final, transcript_path=s.usage(1000, final))

    task = run(monkeypatch, work, GOAL, "--auto-at", "1000", launcher="my-launcher")
    assert sent == ["/clear", machine.HANDOFF_PROMPT] * 3
    assert status(task)["refreshes"] == 3 and status(task)["status"] == "complete"
    assert "complete" in command("--resume", task, code=1).lower()


def test_limited_run_resumes_from_saved_state_after_restart(project, monkeypatch, no_detached_waiters):
    def initial(s):
        s.begin()
        first = report(1, facts={"ticket": "DK-150"})
        assert "decision" not in s.stop(first, transcript_path=s.usage(500000, first))
        assert not s.stop(report(2))
        assert not s.emit("SessionStart", source="compact")

    task = run(monkeypatch, initial, GOAL, "--max-steps", "1")
    assert status(task)["status"] == "paused" and "limit" in command("--status", task).lower()
    assert not no_detached_waiters

    def resume(s):
        text = s.begin()
        assert GOAL in text and "DK-150" in text and "Read the next page" in text
        s.stop(report(2, status="complete", next_step="", result="verified"))

    assert run(monkeypatch, resume, "--resume", task) == task
    assert len(status(task)["steps"]) == 2
    command("--forget", task)
    assert "found" in command("--status", task, code=1).lower()


@pytest.mark.parametrize(
    "bad",
    [
        "",
        None,
        "Do you want me to proceed?",
        "PITSTOP {",
        "PITSTOP []",
        report(9),
        report(True),
        report(1, result=""),
        report(1, facts={"x": 8}),
        report(1, facts={"x": "b" * 5000}),
        report(1, next_step=""),
        report(1, status="failed"),
        report(1, status="complete"),
        report(1, result="long" * 9000),
        report(1) + "\nActually, wait.",
        report(1) + "\n" + report(1),
    ],
)
def test_invalid_or_missing_progress_never_drives_terminal(project, monkeypatch, no_detached_waiters, bad):
    def work(s):
        s.begin()
        assert "decision" not in s.stop(bad, transcript_path=s.usage(999999))
        assert not s.stop(report(1))

    saved = status(run(monkeypatch, work, GOAL))
    assert not saved["steps"] and saved["status"] == "paused" and not no_detached_waiters


@pytest.mark.parametrize("interrupt", ["new message", "background", "blocked", "manual clear", "exit"])
def test_interruptions_do_not_continue_or_forget_progress(project, monkeypatch, no_detached_waiters, interrupt):
    def work(s):
        s.begin()
        s.stop(report(1))
        if interrupt == "new message":
            s.emit("UserPromptSubmit", prompt="Stop and review.")
        elif interrupt == "background":
            assert "decision" not in s.stop(report(2), background_tasks=[{"id": "1"}])
        elif interrupt == "blocked":
            assert "decision" not in s.stop(report(2, status="blocked", next_step="Need invoice"))
        elif interrupt == "manual clear":
            assert not s.emit("SessionStart", source="clear", session_id="new")
        else:
            s.emit("SessionEnd", reason="prompt_input_exit")
        assert not s.stop(report(2), transcript_path=s.usage(999999))

    task = run(monkeypatch, work, GOAL)
    assert status(task)["status"] == "paused"
    assert status(task)["steps"][0]["result"] == "Verified 2 rows"
    assert not no_detached_waiters


def test_user_takes_over_before_waiter_fires(project, monkeypatch, no_detached_waiters):
    def work(s):
        s.begin()
        s.stop(report(1), transcript_path=s.usage(200000))
        assert len(no_detached_waiters) == 1
        s.emit("UserPromptSubmit", prompt="Pause")
        assert waiter.watch(s.private, no_detached_waiters[0], deadline=1) == "settled"

    assert status(run(monkeypatch, work, GOAL))["status"] == "paused"


def test_session_and_project_isolation_with_same_goal(project, monkeypatch):
    def work(s):
        s.begin()
        assert not s.emit("SessionStart", source="compact", session_id="other")
        assert not s.stop(report(1), session_id="other")
        assert not s.stop(report(1), agent_id="other")
        assert "active" in command("--resume", s.task, code=1)
        assert "active" in command("--forget", s.task, code=1)
        assert status(s.task)["steps"] == []
        assert s.stop(report(1))["hookSpecificOutput"]["hookEventName"] == "Stop"

    one = run(monkeypatch, work, GOAL)
    two = run(monkeypatch, work, GOAL)
    assert one != two
    monkeypatch.chdir(project.parent)
    for option in ("--status", "--resume", "--forget"):
        assert "project" in command(option, one, code=1)
    monkeypatch.chdir(project)
    assert status(one)["status"] == "paused"


def test_running_queue_and_invalid_commands_leave_project_alone(project, monkeypatch):
    for args in [
        ("",),
        ("🧪" * 1000,),
        ("--status", "../../secret"),
        ("--resume", "/etc"),
        (GOAL, "--max-steps", "0"),
        (GOAL, "--max-steps", "101"),
        (GOAL, "--auto-at", "-1"),
    ]:
        assert "pitstop" in command(*args, code=1)
    assert not list(project.iterdir())
    active = queue.new_run()
    active["phase"] = machine.RUNNING
    state.write(project, active)
    assert "queue" in command(GOAL, code=1)
    assert state.read(project) == active


def test_handoff_failure_pauses_with_durable_evidence(project, monkeypatch, no_detached_waiters):
    monkeypatch.setattr(machine, "is_live", lambda owner: False)

    def work(s):
        s.begin()
        assert "decision" not in s.stop(report(1), transcript_path=s.usage(999999))

    saved = status(run(monkeypatch, work, GOAL))
    assert len(saved["steps"]) == 1 and saved["status"] == "paused" and not no_detached_waiters


def test_same_session_progress_is_non_error_stop_feedback(project, monkeypatch):
    def work(s):
        s.begin()
        out = s.stop(report(1), transcript_path=s.usage(100))
        assert "decision" not in out and "reason" not in out
        assert out["hookSpecificOutput"]["hookEventName"] == "Stop"
        assert "milestone 2" in out["hookSpecificOutput"]["additionalContext"]

    run(monkeypatch, work, GOAL)


@pytest.mark.parametrize(
    "event, details",
    [
        ("SessionEnd", {"reason": "logout"}),
        ("SessionStart", {"source": "resume", "session_id": "next"}),
        ("SessionStart", {"source": "fork", "session_id": "next"}),
        ("StopFailure", {"error": "rate_limit"}),
    ],
)
def test_pending_refresh_cancels_when_context_is_no_longer_valid(
    project, monkeypatch, no_detached_waiters, event, details
):
    def work(s):
        s.begin()
        s.stop(report(1), transcript_path=s.usage(200000))
        s.emit(event, **details)
        assert waiter.watch(s.private, no_detached_waiters[0], deadline=0.01) == "settled"
        assert status(s.task)["status"] == "paused"

    run(monkeypatch, work, GOAL)


def test_failed_model_turn_does_not_adopt_later_output(project, monkeypatch):
    def work(s):
        s.begin()
        s.emit("StopFailure", error="rate_limit")
        assert not s.stop(report(1))
        assert status(s.task)["status"] == "paused"

    run(monkeypatch, work, GOAL)


def test_list_and_supply_missing_information_without_changing_original_goal(project, monkeypatch):
    assert json.loads(command("--list", "--json")) == []

    def interrupted(s):
        s.begin()
        assert "hookSpecificOutput" not in s.stop(report(1, status="blocked", next_step="Which tax rate?"))

    key = run(monkeypatch, interrupted, GOAL)
    assert key in command("--list")
    assert json.loads(command("--list", "--json"))[0]["id"] == key
    assert "resume" in command(GOAL, "--note", "answer", code=1)
    assert "note" in command("--resume", key, "--note", "x" * 3000, code=1).lower()

    def resumed(s):
        text = s.begin()
        assert "7 percent" in text and GOAL in text and "Which tax rate?" in text
        assert "7 percent" in s.emit("SessionStart", source="compact")["hookSpecificOutput"]["additionalContext"]
        s.stop(report(2, status="complete", next_step=""))

    run(monkeypatch, resumed, "--resume", key, "--note", "Use 7 percent.")
    assert status(key)["goal"] == GOAL
    monkeypatch.chdir(project.parent)
    assert key not in command("--list")


def test_invalid_task_data_is_reported_and_does_not_break_other_tasks(project, monkeypatch):
    key = run(monkeypatch, lambda s: s.begin(), GOAL)
    other = run(monkeypatch, lambda s: s.begin(), GOAL)
    p = Path(os.environ["PITSTOP_STATE_HOME"]) / "pitstop" / "focus" / key / "task.json"
    assert p.stat().st_mode & 0o777 == 0o600
    assert p.parent.stat().st_mode & 0o777 == 0o700
    p.write_text(json.dumps({"version": 1, "id": key, "project": str(project)}))
    assert "invalid" in command("--status", key, code=1).lower()
    assert other in command("--list")
    assert "invalid" in command("--resume", key, code=1).lower()
    p.unlink()
    p.symlink_to(p.parent.parent / other / "task.json")
    assert "pitstop:" in command("--status", key, code=1)
    assert status(other)["goal"] == GOAL


def test_duplicate_milestone_with_new_number_pauses_without_another_continuation(project, monkeypatch):
    def work(s):
        s.begin()
        assert "hookSpecificOutput" in s.stop(report(1))
        assert "hookSpecificOutput" not in s.stop(report(2))
        assert status(s.task)["status"] == "paused"

    key = run(monkeypatch, work, GOAL)
    assert len(status(key)["steps"]) == 1


def test_checkpoint_never_injects_terminal_control_sequences_into_status(project, monkeypatch):
    def work(s):
        s.begin()
        s.stop(report(1, result="CAD 12\u001b[2J", facts={"code": "x\u001b[2J"}))

    key = run(monkeypatch, work, GOAL)
    assert "\x1b" not in command("--status", key)


def test_recover_after_launcher_dies_and_dont_revive_stale_hook(project, monkeypatch):
    from pitstop import focus

    key = run(monkeypatch, lambda s: s.begin(), GOAL)
    folder = Path(os.environ["PITSTOP_STATE_HOME"]) / "pitstop" / "focus" / key
    p = folder / "task.json"
    stopped = json.loads(p.read_text())
    stopped["status"] = "running"
    p.write_text(json.dumps(stopped))
    # SIGKILL leaves an abandoned directory and no kernel lock.
    old = folder / stopped["launch"]
    old.mkdir()
    payload = {
        "session_id": "original",
        "cwd": str(project),
        "hook_event_name": "Stop",
        "last_assistant_message": report(1),
    }
    assert not focus.handle(old, payload)
    assert status(key)["status"] == "paused"
    assert not status(key)["steps"]

    def resumed(s):
        assert GOAL in s.begin()
        assert not focus.handle(old, payload)
        assert not status(key)["steps"]

    assert run(monkeypatch, resumed, "--resume", key) == key


def test_real_progress_line_with_one_surplus_closing_brace_but_no_extra_text(project, monkeypatch):
    # Claude Code emitted this shape after reading a large manifest in a fresh session.
    def work(s):
        s.begin()
        action = s.stop(report(1, facts={"subtotal": "CAD 620"}) + "}")
        assert "milestone 2" in action["hookSpecificOutput"]["additionalContext"]
        assert status(s.task)["facts"] == {"subtotal": "CAD 620"}
        assert "hookSpecificOutput" not in s.stop(report(2, result="Review") + "} do more")
        assert status(s.task)["status"] == "paused"

    run(monkeypatch, work, GOAL)


@pytest.mark.parametrize("suffix", ["}}", "...", " stop", " {}", " trailing\nPITSTOP {}"])
def test_trailing_material_never_starts_work(project, monkeypatch, suffix):
    def work(s):
        s.begin()
        assert "hookSpecificOutput" not in s.stop(report(1) + suffix)
        assert not status(s.task)["steps"]

    run(monkeypatch, work, GOAL)


def test_milestone_links_back_to_the_session_that_reported_it(project, monkeypatch):
    def work(s):
        s.begin()
        s.emit("SessionStart", source="compact")
        s.stop(report(1), transcript_path=s.usage(4300))

    step = status(run(monkeypatch, work, GOAL))["steps"][0]
    assert step["session_id"] == "original" and step["tokens"] == 4300 and step["compactions"] == 1


def test_keyboard_interrupt_stops_automation_even_before_a_report(project, monkeypatch, no_detached_waiters):
    def work(s):
        s.begin()
        s.emit("Interrupt", source="user", reason="escape")
        assert not s.stop(report(1), transcript_path=s.usage(999999))
        assert not no_detached_waiters and status(s.task)["status"] == "paused"

    run(monkeypatch, work, GOAL)


@pytest.mark.parametrize(("stale", "actual"), [(65000, 125000), (130000, 65000), (130000, None)])
def test_late_transcript_flush_never_decides_using_previous_usage(
    project, monkeypatch, no_detached_waiters, stale, actual
):
    import time

    def work(s):
        s.begin()
        path = Path(s.usage(stale))
        event = json.loads(path.read_text())
        event["message"]["content"] = [{"type": "tool_use", "name": "Read"}]
        path.write_text(json.dumps(event) + "\n")
        sleeps = []

        def flush(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 2 and actual:
                event["message"]["content"] = [{"type": "text", "text": report(1)}]
                event["message"]["usage"] = {
                    "input_tokens": actual,
                    "cache_read_input_tokens": 0,
                    "cache_creation_input_tokens": 0,
                }
                with path.open("a") as f:
                    f.write(json.dumps(event) + "\n")

        monkeypatch.setattr(time, "sleep", flush)
        s.stop(report(1), transcript_path=str(path))
        assert status(s.task)["steps"][0]["tokens"] == actual
        assert len(no_detached_waiters) == int(bool(actual and actual >= 120000))
        assert 0 < sum(sleeps) <= 0.6

    run(monkeypatch, work, GOAL)


@pytest.mark.parametrize("kind", ["start", "handoff"])
def test_launcher_replaying_synthetic_prompt_after_exit_is_blocked(project, monkeypatch, no_detached_waiters, kind):
    def work(s):
        s.begin()
        s.stop(report(1))
        s.emit("SessionEnd", reason="prompt_input_exit")
        res = s.emit("SessionStart", source="resume", session_id="restarted")
        assert "pause" in res["hookSpecificOutput"]["additionalContext"].lower()
        replay = s.emit(
            "UserPromptSubmit", prompt=s.start if kind == "start" else machine.HANDOFF_PROMPT, session_id="restarted"
        )
        assert replay["continue"] is False and "paused" in replay["stopReason"].lower()
        assert not s.emit("UserPromptSubmit", prompt="User wants to inspect results.", session_id="restarted")
        assert not s.stop(report(2), session_id="restarted")
        assert not no_detached_waiters

    assert len(status(run(monkeypatch, work, GOAL))["steps"]) == 1


def test_save_activity_without_raw_inputs_and_restore_after_unfinished_milestone(project, monkeypatch):
    def before(s):
        s.begin()
        s.emit("PostToolUse", tool_name="Read", tool_input={"file_path": "PRIVATE_NAME"}, tool_response="SECRET TEXT")
        s.stop(report(1))
        s.emit("PostToolUse", tool_name="Edit", tool_response="PRIVATE CONTENT")
        s.emit("PostToolUse", tool_name="Bash", tool_input={"command": "PRIVATE COMMAND"})
        s.emit("PostToolUse", tool_name="mcp__PRIVATE__target")
        s.emit("PostToolUse", tool_name="Read", agent_id="child")
        context = s.emit("SessionStart", source="compact")["hookSpecificOutput"]["additionalContext"]
        assert "Edit" in context and "Bash" in context and "PRIVATE" not in context
        s.emit("Interrupt", source="user")

    key = run(monkeypatch, before, GOAL)
    task = status(key)
    assert task["activity"] == {"Edit": 1, "Bash": 1, "other": 1}
    assert task["steps"][0]["activity"] == {"Read": 1}
    assert "PRIVATE" not in json.dumps(task) and "SECRET" not in json.dumps(task)
    assert "Edit" in command("--status", key)

    def after(s):
        text = s.begin()
        assert "Edit" in text and "Bash" in text and "verify" in text.lower()
        s.stop(report(2, status="complete", next_step=""))

    run(monkeypatch, after, "--resume", key)
    assert status(key)["activity"] == {}


def test_killed_launcher_cannot_leave_a_live_waiter(project, monkeypatch, no_detached_waiters):
    from pitstop import focus

    def work(s):
        s.begin()
        s.stop(report(1), transcript_path=s.usage(200000))
        monkeypatch.setattr(focus, "_live", lambda f: False)
        sent = []
        monkeypatch.setattr(machine, "send", lambda owner, text: sent.append(text))
        monkeypatch.setattr(machine, "readiness", lambda owner: (True, ""))
        waiter.watch(s.private, no_detached_waiters[-1], deadline=1)
        assert not sent

    run(monkeypatch, work, GOAL)


def test_one_hundred_milestones_keep_original_goal_facts_and_bounded_briefs(project, monkeypatch):
    from pitstop import focus

    sizes = []

    def work(s):
        s.begin()
        for step in range(1, 101):
            facts = {"anchor": "RT-384", "memo": "A" * 2750} if step == 1 else {"last": str(step)}
            response = s.stop(
                report(step, result=f"milestone {step} " + "測" * 200, facts=facts, next_step="review " * 90)
            )
            if step == 100:
                assert "hookSpecificOutput" not in response
                return
            assert "hookSpecificOutput" in response
            text = s.emit("SessionStart", source="compact")["hookSpecificOutput"]["additionalContext"]
            assert "RT-384" in text and GOAL in text and f"milestone {step} " in text
            sizes.append(len(text.encode("utf-8")))

    key = run(monkeypatch, work, GOAL, "--max-steps", "100")
    assert len(sizes) == 99 and max(sizes) <= focus.MAX_BRIEF
    task = status(key)
    assert len(task["steps"]) == 100 and task["status"] == "paused"
    assert task["compactions"] == 99 and task["facts"]["last"] == "100"


def test_excess_state_and_multi_byte_goal_never_cut_off_corrections(project, monkeypatch):
    from pitstop import focus

    def work(s):
        s.begin()
        s.stop(report(1, facts={"currency": "Y" * 2950}, result="first milestone", next_step="X" * 684))
        text = s.emit("SessionStart", source="compact")["hookSpecificOutput"]["additionalContext"]
        assert len(text.encode()) <= focus.MAX_BRIEF and "Y" * 2950 in text and "X" * 684 in text
        response = s.stop(report(2, facts={"more": "Z" * 125}))
        assert "hookSpecificOutput" not in response
        assert status(s.task)["status"] == "paused"

    task = status(run(monkeypatch, work, "測" * 795))
    assert task["facts"] == {"currency": "Y" * 2950}
    assert len(task["steps"]) == 1


def test_malformed_hook_and_task_failure_do_not_take_over(project, monkeypatch, capsys):
    from pitstop import focus

    private = project / "unknown"
    assert not focus.handle(private, {})
    private.mkdir()
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    assert cli.main(["hook", "--focus", str(private)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert set(result) == {"systemMessage"} and "Pitstop" in result["systemMessage"]
    assert "json" in command(GOAL, "--json", code=1)
    assert "No saved" in command("--list")


def test_save_failure_before_switch_leaves_last_checkpoint_and_no_waiter(project, monkeypatch, no_detached_waiters):
    write = state.atomic_write

    def broken(path, data):
        if path.name == "task.json" and data["status"] == "switching":
            raise OSError("Disk full")
        write(path, data)

    def work(s):
        s.begin()
        monkeypatch.setattr(state, "atomic_write", broken)
        out = s.stop(report(1), transcript_path=s.usage(900000))
        assert set(out) == {"systemMessage"}
        assert status(s.task)["steps"] == []
        assert not no_detached_waiters

    assert status(run(monkeypatch, work, GOAL))["status"] == "paused"


def test_concurrent_hook_delivery_schedules_only_one_waiter(project, monkeypatch, no_detached_waiters):
    from concurrent.futures import ThreadPoolExecutor

    from pitstop import focus

    def work(s):
        s.begin()
        payload = dict(
            hook_event_name="Stop",
            cwd=str(project),
            session_id=s.session,
            last_assistant_message=report(1),
            transcript_path=s.usage(300000),
        )
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: focus.handle(s.private, payload), range(12)))
        assert len([r for r in results if r]) == 1
        assert len(no_detached_waiters) == 1 and len(status(s.task)["steps"]) == 1

    run(monkeypatch, work, GOAL)


def test_reusing_tmux_keeps_user_plugin_disabled_only_for_focus_session(project, monkeypatch):
    import shutil
    import subprocess

    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("PITSTOP_CHAT_SESSION", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: "/opt/bin/" + name)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    commands = []

    def launch(command, cwd, check, **kwargs):
        assert command[:2] == ["/opt/bin/tmux", "new-session"]
        commands.append((command, kwargs.get("env", os.environ).get("PITSTOP_CHAT_SESSION")))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", launch)
    assert cli.main(["focus", GOAL]) == 0
    [(args, server_marker)] = commands
    assert server_marker is None
    assert "PITSTOP_CHAT_SESSION=1" in args[2 : args.index("/opt/bin/claude")]
    assert not any(GOAL in arg for arg in args)


def test_forget_cleans_orphans_from_previous_launches_without_following_links(project, monkeypatch):
    key = run(monkeypatch, lambda s: s.begin(), GOAL)
    folder = Path(os.environ["PITSTOP_STATE_HOME"]) / "pitstop" / "focus" / key
    private = folder / status(key)["launch"]
    state.write(private, {"handoff": GOAL})
    pending = folder / ".tmp-123abc45.json"
    pending.write_text(GOAL)
    other = folder / "session-not-mine"
    other.mkdir()
    (other / "keep").write_text("unrelated")
    (project / "keep").write_text("project files")
    (private / "nested").symlink_to(project, target_is_directory=True)
    (folder / "session-123abc45").symlink_to(project, target_is_directory=True)
    run(monkeypatch, lambda s: s.begin(), "--resume", key)

    command("--forget", key)

    assert not private.exists()
    assert not pending.exists()
    assert not (folder / "task.json").exists()
    assert (project / "keep").read_text() == "project files"
    assert (other / "keep").read_text() == "unrelated"


def test_pending_refresh_does_not_copy_goal_and_facts_into_temporary_state(project, monkeypatch, no_detached_waiters):
    def work(s):
        s.begin()
        message = report(1, facts={"reference": "PENCIL-791"})
        s.stop(message, transcript_path=s.usage(250000, message))
        assert status(s.task)["status"] == "switching"
        pending = state.run_path(s.private).read_text()
        assert GOAL not in pending and "PENCIL-791" not in pending

    run(monkeypatch, work, GOAL)


@pytest.mark.parametrize(
    ("window", "pct", "override", "expected"),
    [
        ("120000", "95", None, 72000),
        ("120k", "", None, 72000),
        ("100K", "50", None, 40000),
        ("1M", "", None, 120000),
        ("100000", "", "78000", 78000),
        ("200k", "50", None, 80000),
        ("", "", None, 120000),
        ("auto", "33", None, 120000),
        ("-2", "100", None, 120000),
        ("0", "100", None, 120000),
        ("120k", "999", None, 72000),
        ("120k", "0", None, 72000),
    ],
)
def test_refresh_earlier_for_explicit_small_claude_window(project, monkeypatch, window, pct, override, expected):
    monkeypatch.setenv("CLAUDE_CODE_AUTO_COMPACT_WINDOW", window)
    monkeypatch.setenv("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE", pct)
    args = ["--auto-at", override] if override else []
    key = run(monkeypatch, lambda s: s.begin(), GOAL, *args)
    assert status(key)["auto_at"] == expected


def test_large_milestone_gets_one_checkpoint_reminder_and_never_clears_mid_tool(
    project, monkeypatch, no_detached_waiters
):
    def work(s):
        s.begin()

        def tool(count):
            return s.emit("PostToolUse", tool_name="Read", transcript_path=s.usage(count))

        assert not tool(1000)
        reminder = tool(80000)["hookSpecificOutput"]
        assert reminder["hookEventName"] == "PostToolUse"
        assert "checkpoint" in reminder["additionalContext"].lower()
        assert not tool(81000)
        assert not no_detached_waiters and status(s.task)["status"] == "running"
        assert status(s.task)["activity"] == {"Read": 3}
        assert "hookSpecificOutput" in s.stop(report(1), transcript_path=s.usage(69000))
        assert tool(85000)["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
        assert not no_detached_waiters
        message = report(2, result="Checked next page")
        s.stop(message, transcript_path=s.usage(85000, message))
        assert len(no_detached_waiters) == 1

    run(monkeypatch, work, GOAL, "--auto-at", "70000")


@pytest.mark.parametrize("appears", [True, False])
def test_first_tool_can_see_delayed_usage_and_never_waits_on_every_tool(project, monkeypatch, appears):
    import time

    def work(s):
        s.begin()
        path = s.private / f"{s.session}.jsonl"
        path.write_text("")
        delays = []

        def write_late(delay):
            delays.append(delay)
            if appears:
                s.usage(76000)

        monkeypatch.setattr(time, "sleep", write_late)
        first = s.emit("PostToolUse", tool_name="Read", transcript_path=str(path))
        assert bool(first) is appears
        for _ in range(6):
            assert not s.emit("PostToolUse", tool_name="Read", transcript_path=str(path))
        assert 0 < sum(delays) <= 0.2
        assert status(s.task)["status"] == "running"

    run(monkeypatch, work, GOAL, "--auto-at", "72000")


def test_fresh_brief_preserves_durable_facts_and_only_the_six_most_recent_results(project, monkeypatch):
    def work(s):
        s.begin()
        for n in range(1, 10):
            facts = {"reference": "RT-384"} if n == 1 else {}
            s.stop(report(n, result=f"Result from step {n}", facts=facts, next_step=f"Read file {n + 1}"))
        s.emit("PostToolUse", tool_name="Read", tool_response="Raw file text", tool_input={"path": "secret-file"})
        brief = s.emit("SessionStart", source="compact")["hookSpecificOutput"]["additionalContext"]
        data = json.loads(brief.splitlines()[-1])
        assert data["goal"] == GOAL
        assert data["facts"] == {"reference": "RT-384"}
        assert data["next"] == "Read file 10"
        assert data["recent"] == [[n, f"Result from step {n}"] for n in range(4, 10)]
        assert data["uncheckpointed_tool_counts"] == {"Read": 1}
        assert "Result from step 1" not in brief
        assert "Raw file text" not in brief and "secret-file" not in brief

    key = run(monkeypatch, work, GOAL)
    saved = status(key)
    assert [s["result"] for s in saved["steps"]] == [f"Result from step {n}" for n in range(1, 10)]
    assert "Raw file text" not in str(saved) and "secret-file" not in str(saved)

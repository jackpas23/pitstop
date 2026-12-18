"""One-off /pitstop handoffs use private session state and never replay chat history."""

from __future__ import annotations

import io
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pitstop import chat, cli, machine, queue, state, terminal, waiter

OWNER = terminal.Owner("/tmp/tmux", "%1", 1, "abc", 2, "def")


@pytest.fixture
def session(tmp_path, monkeypatch, capsys):
    project = tmp_path / "work"
    project.mkdir()
    private = tmp_path / "private"
    private.mkdir()
    monkeypatch.setattr(machine, "discover_owner", lambda: OWNER)
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    monkeypatch.setattr(machine, "readiness", lambda owner: (False, "waiting for prompt"))

    def emit(prompt=None, session_id="old", source="clear", **other):
        event = "SessionStart" if prompt is None else "UserPromptSubmit"
        data = dict(hook_event_name=event, cwd=str(project), session_id=session_id, source=source, **other)
        if prompt is not None:
            data["prompt"] = prompt
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
        assert cli.main(["hook", "--chat", str(private)]) == 0
        text = capsys.readouterr().out
        return json.loads(text) if text else None

    return emit, project, private


@pytest.mark.parametrize("launcher", [None, "custom-launcher"])
def test_chat_uses_session_only_hooks_and_bundled_slash_command(root, monkeypatch, launcher):
    monkeypatch.setenv("TMUX", "tmux,1,0")
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/" + name)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    directories = []

    def launch(command, cwd, check):
        assert command[0] == "/bin/" + (launcher or "claude") and cwd == root
        assert os.environ.get("PITSTOP_CHAT_SESSION") == "1"
        # A launcher can own --settings and reject an override.
        assert "--settings" not in command
        plugin = Path(command[command.index("--plugin-dir") + 1])
        assert plugin.name == "pitstop"
        assert (plugin / "skills" / "pitstop" / "SKILL.md").is_file()
        hooks = json.loads((plugin / "hooks" / "hooks.json").read_text())["hooks"]
        assert set(hooks) == {"SessionStart", "SessionEnd", "UserPromptSubmit", "PreCompact", "PostCompact", "Stop"}
        assert hooks["PreCompact"][0]["matcher"] == "manual"
        assert hooks["PostCompact"][0]["matcher"] == "manual"
        for group in hooks.values():
            args = shlex.split(group[0]["hooks"][0]["command"])
            assert args[:4] == [sys.executable, "-m", "pitstop", "hook"]
            assert args[4] == "--chat" and args[-2:] == ["||", "true"]
            folder = Path(args[5])
            directories.append(folder)
            assert folder.is_dir() and folder != root
            assert plugin.parent == folder
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", launch)
    options = ["--launcher", launcher] if launcher else []
    assert cli.main(["--root", str(root), "chat", *options]) == 0
    assert "PITSTOP_CHAT_SESSION" not in os.environ
    assert len(set(directories)) == 1 and not directories[0].exists()
    assert not list(root.iterdir())


def test_missing_launcher_reports_the_executable_without_running_a_shell(root, capsys):
    assert cli.main(["--root", str(root), "chat", "--launcher", "no-such-launcher --flag"]) == 1
    assert "no-such-launcher --flag" in capsys.readouterr().err
    assert not list(root.iterdir())


def test_relative_launcher_resolves_before_switching_to_project(root, monkeypatch):
    monkeypatch.chdir(root)
    monkeypatch.setenv("TMUX", "tmux,1,0")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    project = root / "separate project"
    project.mkdir()
    launcher = root / "my launcher"
    launcher.write_text('#!/bin/sh\ntest -f "$2/hooks/hooks.json" && test -f "$2/skills/pitstop/SKILL.md"\n')
    launcher.chmod(0o700)
    (root / "tmux").symlink_to(launcher)
    monkeypatch.setenv("PATH", str(root))
    assert cli.main(["--root", str(project), "chat", "--launcher", "./my launcher"]) == 0
    assert not list(project.iterdir())


def test_one_handoff_requires_a_new_clear_and_delivers_only_the_note_once(session, monkeypatch, no_detached_waiters):
    emit, project, private = session
    note = "Use outline.md. Write 'the next section' and keep $50 in the budget."
    assert emit("Prior private conversation") is None
    assert emit("/compact") is None
    assert emit("/pitstopper anything") is None
    assert not state.exists(private)
    assert emit("/pitstop " + note)["continue"] is False
    run = state.read(private)
    assert run["phase"] == machine.PREPARED and run["session_id"] == "old"
    assert no_detached_waiters == [run["generation"]]
    assert emit("/pitstop New instruction")["continue"] is False
    assert state.read(private) == run
    sent = []
    monkeypatch.setattr(machine, "readiness", lambda owner: (True, "ready"))
    monkeypatch.setattr(machine, "send", lambda owner, text: sent.append(text))
    assert waiter.watch(private, run["generation"]) == "acted"
    assert sent == ["/clear"]
    assert emit(session_id="old") is None
    assert emit(session_id="new", source="compact") is None
    reply = emit(session_id="new")
    context = reply["hookSpecificOutput"]
    assert context["hookEventName"] == "SessionStart"
    assert note in context["additionalContext"]
    assert "Prior private conversation" not in str(reply)
    assert len(sent) == 2 and "handoff" in sent[1].lower() and note not in sent[1]
    assert emit(session_id="newer") is None
    assert note not in state.run_path(private).read_text()
    assert emit("/pitstop:pitstop Another job", session_id="new")["continue"] is False
    assert not list(project.iterdir())


def test_chat_defers_the_second_prompt_until_idle(session, monkeypatch, no_detached_waiters):
    emit, _, private = session
    emit("/pitstop Write a draft")
    with state.transaction(private) as run:
        run["phase"] = machine.CLEAR_SENT
    assert emit(session_id="fresh")["hookSpecificOutput"]["additionalContext"].endswith("Write a draft")
    assert len(no_detached_waiters) == 2
    assert state.read(private)["phase"] == machine.RESUME_PENDING


@pytest.mark.parametrize("text", ["/pitstop", "/pitstop   "])
def test_empty_handoffs_leave_the_conversation_alone(session, text, no_detached_waiters):
    emit, _, private = session
    assert "/pitstop" in emit(text)["stopReason"]
    assert not state.exists(private) and not no_detached_waiters


def test_chat_preserves_a_running_queue(session, no_detached_waiters):
    emit, project, private = session
    run = queue.new_run()
    run["phase"] = machine.RUNNING
    state.write(project, run)
    assert "queue" in emit("/pitstop Continue")["stopReason"]
    assert state.read(project) == run and not state.exists(private) and not no_detached_waiters


def test_handoff_refuses_attachments_missing_session_and_unverified_pane(session, monkeypatch, no_detached_waiters):
    emit, _, private = session
    assert emit("/pitstop Continue", attachments=[{"type": "image"}])["continue"] is False
    assert emit("/pitstop Continue", session_id="")["continue"] is False
    monkeypatch.setattr(machine, "is_live", lambda owner: False)
    assert emit("/pitstop Continue")["continue"] is False
    assert not state.exists(private) and not no_detached_waiters


def test_failure_to_launch_waiter_allows_a_retry_without_clearing(session, monkeypatch):
    emit, _, private = session
    monkeypatch.setattr(waiter, "spawn", lambda *args: False)
    assert "retry" in emit("/pitstop Continue")["stopReason"].lower()
    assert not state.exists(private)


def test_chat_ignores_an_unverified_session_start_without_losing_the_note(session, monkeypatch):
    emit, _, private = session
    emit("/pitstop Use the saved budget")
    with state.transaction(private) as run:
        run["phase"] = machine.CLEAR_SENT
    before = state.read(private)

    def unavailable():
        raise terminal.TerminalError("pane is missing")

    monkeypatch.setattr(machine, "discover_owner", unavailable)
    assert emit(session_id="other") is None
    assert state.read(private) == before


def test_chat_never_overwrites_an_unrelated_state_file(session):
    emit, _, private = session
    previous = queue.new_run(briefing="Other queue")
    state.write(private, previous)
    assert "unavailable" in emit("/pitstop Review the plan")["stopReason"].lower()
    assert state.read(private) == previous


def test_manual_compact_uses_the_last_complete_exchange_once(session, no_detached_waiters):
    _, project, private = session
    payload = {"cwd": str(project), "session_id": "old"}
    assert (
        chat.handle(private, {**payload, "hook_event_name": "UserPromptSubmit", "prompt": "Finish the budget."})
        is None
    )
    assert (
        chat.handle(
            private,
            {**payload, "hook_event_name": "Stop", "last_assistant_message": "Budget is $84. Next, draft the note."},
        )
        is None
    )
    saved = json.loads((private / "checkpoint.json").read_text())
    assert saved == {
        "session_id": "old",
        "user": "Finish the budget.",
        "assistant": "Budget is $84. Next, draft the note.",
    }
    assert (private / "checkpoint.json").stat().st_mode & 0o777 == 0o600

    reply = chat.handle(
        private, {**payload, "hook_event_name": "PreCompact", "trigger": "manual", "custom_instructions": None}
    )
    assert reply["decision"] == "block"
    assert len(no_detached_waiters) == 1
    run = state.read(private)
    assert "Finish the budget." in run["handoff"] and "$84" in run["handoff"]
    with state.transaction(private) as current:
        current["phase"] = machine.CLEAR_SENT
    resumed = chat.handle(
        private, {**payload, "hook_event_name": "SessionStart", "source": "clear", "session_id": "new"}
    )
    assert "$84" in resumed["hookSpecificOutput"]["additionalContext"]
    assert (
        chat.handle(private, {**payload, "hook_event_name": "SessionStart", "source": "clear", "session_id": "newer"})
        is None
    )
    assert state.read(private)["handoff"] == ""


def test_manual_compact_submits_one_continuation_after_a_verified_clear(session, no_detached_waiters, monkeypatch):
    _, project, private = session
    chat._save(private, {"session_id": "old", "user": "Remember ORCHID-931", "assistant": "READY"})
    payload = {"cwd": str(project), "session_id": "old", "hook_event_name": "PreCompact", "trigger": "manual"}
    assert chat.handle(private, payload)["decision"] == "block"
    with state.transaction(private) as run:
        run["phase"] = machine.CLEAR_SENT
    sent = []
    monkeypatch.setattr(machine, "readiness", lambda owner: (True, ""))
    monkeypatch.setattr(machine, "send", lambda owner, text: sent.append(text))
    reply = chat.handle(
        private, {"cwd": str(project), "session_id": "new", "hook_event_name": "SessionStart", "source": "clear"}
    )
    assert "ORCHID-931" in reply["hookSpecificOutput"]["additionalContext"]
    assert "unfinished" in reply["hookSpecificOutput"]["additionalContext"]
    assert state.read(private)["phase"] == machine.RUNNING
    assert (
        chat.handle(private, dict(payload, hook_event_name="SessionStart", session_id="new", source="clear")) is None
    )
    assert sent == [machine.HANDOFF_PROMPT] and "ORCHID-931" not in sent[0]
    assert len(no_detached_waiters) == 1


def test_synthetic_followup_does_not_replace_the_real_user_checkpoint(session, no_detached_waiters):
    _, project, private = session
    run = queue.new_run()
    run.update(
        phase=machine.CLEAR_SENT,
        session_id="old",
        owner=OWNER.as_dict(),
        handoff="Current request: Remember ORCHID-931",
        next_user="Remember ORCHID-931",
    )
    state.write(private, run)
    chat.handle(
        private, {"cwd": str(project), "session_id": "new", "hook_event_name": "SessionStart", "source": "clear"}
    )
    synthetic = machine.continuation(run)
    chat.handle(
        private,
        {"cwd": str(project), "session_id": "new", "hook_event_name": "UserPromptSubmit", "prompt": synthetic},
    )
    assert chat._checkpoint(private, "new")["user"] == "Remember ORCHID-931"


def test_compact_keeps_native_behavior_without_a_verified_checkpoint(session, monkeypatch, no_detached_waiters):
    _, project, private = session
    payload = {"cwd": str(project), "session_id": "old", "hook_event_name": "PreCompact", "trigger": "manual"}
    assert chat.handle(private, payload) is None
    chat.handle(private, {**payload, "hook_event_name": "UserPromptSubmit", "prompt": "Incomplete turn"})
    assert chat.handle(private, payload) is None
    monkeypatch.setattr(machine, "is_live", lambda owner: False)
    chat.handle(private, {**payload, "hook_event_name": "Stop", "last_assistant_message": "Done"})
    assert chat.handle(private, payload) is None
    assert not state.exists(private) and not no_detached_waiters


def test_manual_compact_retains_its_checkpoint_if_the_file_changes_during_prepare(
    session, monkeypatch, no_detached_waiters
):
    _, project, private = session
    saved = {"session_id": "old", "user": "Read brief.txt", "assistant": "Cedar Hall"}
    calls = 0

    def changing_checkpoint(_private, _session):
        nonlocal calls
        calls += 1
        return saved if calls == 1 else None

    monkeypatch.setattr(chat, "_checkpoint", changing_checkpoint)
    reply = chat.handle(
        private,
        {"cwd": str(project), "session_id": "old", "hook_event_name": "PreCompact", "trigger": "manual"},
    )
    assert reply["decision"] == "block"
    assert state.read(private)["next_user"] == "Read brief.txt"
    assert len(no_detached_waiters) == 1


def test_manual_compact_blocks_after_preparing_even_if_followup_transactions_fail(
    session, monkeypatch, no_detached_waiters
):
    _, project, private = session
    chat._save(private, {"session_id": "old", "user": "Read brief.txt", "assistant": "Cedar Hall"})

    def unavailable(*_args, **_kwargs):
        raise state.StateError("cannot update later")

    monkeypatch.setattr(state, "transaction", unavailable)
    reply = chat.handle(
        private,
        {"cwd": str(project), "session_id": "old", "hook_event_name": "PreCompact", "trigger": "manual"},
    )
    assert reply["decision"] == "block"
    assert state.read(private)["next_user"] == "Read brief.txt"
    assert len(no_detached_waiters) == 1


def test_auto_handoff_uses_current_prompt_only_at_a_verified_turn_boundary(session, tmp_path, no_detached_waiters):
    _, project, private = session
    transcript = tmp_path / "old.jsonl"
    transcript.write_text(
        json.dumps(
            {
                "sessionId": "old",
                "type": "assistant",
                "message": {
                    "usage": {
                        "input_tokens": 20,
                        "cache_read_input_tokens": 600,
                        "cache_creation_input_tokens": 400,
                    }
                },
            }
        )
        + "\n"
    )
    base = {"cwd": str(project), "session_id": "old"}
    assert (
        chat.handle(
            private, {**base, "hook_event_name": "UserPromptSubmit", "prompt": "Choose a printer."}, auto_at=1000
        )
        is None
    )
    assert (
        chat.handle(
            private,
            {**base, "hook_event_name": "Stop", "last_assistant_message": "Oak Print costs $84."},
            auto_at=1000,
        )
        is None
    )
    followup = {
        **base,
        "hook_event_name": "UserPromptSubmit",
        "prompt": "Draft the reply with that price.",
        "transcript_path": str(transcript),
    }
    reply = chat.handle(private, followup, auto_at=1000)
    assert reply["continue"] is False
    assert "automatic" in reply["stopReason"].lower()
    note = state.read(private)["handoff"]
    assert "Oak Print costs $84." in note and "Draft the reply with that price." in note
    assert len(no_detached_waiters) == 1


def test_native_manual_summary_gets_one_continuation_and_no_second_clear(session, monkeypatch, no_detached_waiters):
    _, project, private = session
    event = dict(
        cwd=str(project),
        hook_event_name="PostCompact",
        session_id="old",
        trigger="manual",
        compact_summary="Continue the unfinished blue draft.",
    )
    assert chat.handle(private, event) is None
    assert chat.handle(private, event) is None
    assert len(no_detached_waiters) == 1
    assert "blue draft" not in state.run_path(private).read_text()
    assert state.read(private)["phase"] == machine.RESUME_PENDING
    chat.handle(private, dict(event, hook_event_name="SessionStart", source="compact"))
    assert state.read(private)["phase"] == machine.RESUME_PENDING
    sent = []
    monkeypatch.setattr(machine, "readiness", lambda owner: (True, ""))
    monkeypatch.setattr(machine, "send", lambda owner, text: sent.append(text))
    assert waiter.watch(private, no_detached_waiters[0], deadline=1) == "acted"
    assert sent == [machine.NATIVE_PROMPT] and "unfinished" in sent[0]
    assert state.read(private)["phase"] == machine.RUNNING
    assert chat.handle(private, event) is None
    assert len(no_detached_waiters) == 1
    assert chat.handle(private, dict(event, compact_summary="Different summary.")) is None
    assert len(no_detached_waiters) == 2


@pytest.mark.parametrize(
    "trigger, summary", [("auto", "Summary"), ("unknown", "Summary"), ("manual", ""), ("manual", None)]
)
def test_no_continuation_after_background_or_failed_compaction(session, no_detached_waiters, trigger, summary):
    _, project, private = session
    event = dict(
        cwd=str(project), hook_event_name="PostCompact", session_id="old", trigger=trigger, compact_summary=summary
    )
    assert chat.handle(private, event) is None
    assert not state.exists(private) and not no_detached_waiters


def test_user_input_cancels_pending_native_continuation(session, no_detached_waiters):
    _, project, private = session
    payload = {"cwd": str(project), "session_id": "old"}
    chat.handle(private, dict(payload, hook_event_name="PostCompact", trigger="manual", compact_summary="A summary"))
    assert len(no_detached_waiters) == 1
    chat.handle(private, dict(payload, hook_event_name="UserPromptSubmit", prompt="A newer request"))
    assert waiter.watch(private, no_detached_waiters[0], deadline=1) == "settled"


@pytest.mark.parametrize("source", ["clear", "resume", "fork", "startup"])
def test_leaving_compacted_session_cancels_pending_continuation(session, no_detached_waiters, source):
    _, project, private = session
    event = dict(
        cwd=str(project), session_id="old", hook_event_name="PostCompact", trigger="manual", compact_summary="A"
    )
    chat.handle(private, event)
    chat.handle(private, dict(event, hook_event_name="SessionStart", source=source, session_id="next"))
    assert waiter.watch(private, no_detached_waiters[0], deadline=1) == "settled"


def test_session_only_chat_end_cancels_pending_continuation(session, no_detached_waiters):
    _, project, private = session
    event = dict(
        cwd=str(project), session_id="old", hook_event_name="PostCompact", trigger="manual", compact_summary="A"
    )
    chat.handle(private, event)
    chat.handle(private, dict(event, hook_event_name="SessionEnd"))
    assert waiter.watch(private, no_detached_waiters[0], deadline=1) == "settled"


def test_ending_compacted_session_drops_pending_continuation(session, no_detached_waiters, monkeypatch):
    _, project, private = session
    monkeypatch.setattr(chat, "direct_path", lambda owner: private)
    event = dict(
        cwd=str(project), session_id="old", hook_event_name="PostCompact", trigger="manual", compact_summary="A"
    )
    chat.direct(event)
    assert len(no_detached_waiters) == 1
    chat.direct(dict(event, hook_event_name="SessionEnd"))
    assert not private.exists()


def test_native_continuation_needs_a_verified_pane_and_no_running_queue(session, monkeypatch, no_detached_waiters):
    _, project, private = session
    event = dict(
        cwd=str(project),
        hook_event_name="PostCompact",
        session_id="old",
        trigger="manual",
        compact_summary="A summary",
    )
    monkeypatch.setattr(machine, "is_live", lambda owner: False)
    chat.handle(private, event)
    assert not state.exists(private) and not no_detached_waiters
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    run = queue.new_run()
    run["phase"] = machine.RUNNING
    state.write(project, run)
    chat.handle(private, event)
    assert not state.exists(private) and not no_detached_waiters


def test_usage_skips_non_object_transcript_records(tmp_path):
    transcript = tmp_path / "old.jsonl"
    transcript.write_text(
        json.dumps(
            {
                "type": "assistant",
                "sessionId": "old",
                "message": {
                    "usage": {
                        "input_tokens": 10,
                        "cache_read_input_tokens": 20,
                        "cache_creation_input_tokens": 30,
                    }
                },
            }
        )
        + "\n[]\n"
    )
    assert chat._usage(str(transcript), "old") == 60


def test_opted_in_auto_does_not_discard_earlier_turns(session, monkeypatch, no_detached_waiters):
    _, project, private = session
    base = {"cwd": str(project), "session_id": "old"}
    monkeypatch.setattr(chat, "_usage", lambda *_: 10)
    for request, reply in [("The destination is Cedar.", "Ready."), ("Use blue labels.", "Done.")]:
        assert chat.handle(private, dict(base, hook_event_name="UserPromptSubmit", prompt=request), 100) is None
        assert chat.handle(private, dict(base, hook_event_name="Stop", last_assistant_message=reply), 100) is None
    monkeypatch.setattr(chat, "_usage", lambda *_: 405292)
    for request in ("What destination did I give you?", "Continue with the same work."):
        assert chat.handle(private, dict(base, hook_event_name="UserPromptSubmit", prompt=request), 100) is None
        assert chat.handle(private, dict(base, hook_event_name="Stop", last_assistant_message="Cedar."), 100) is None
    assert not state.exists(private) and not no_detached_waiters
    # A deliberate manual switch must preserve both earlier instructions.
    assert chat.handle(private, dict(base, hook_event_name="PreCompact", trigger="manual"))["decision"] == "block"
    note = state.read(private)["handoff"]
    assert "blue labels" in note and "destination is Cedar" in note


@pytest.mark.parametrize("source", ["resume", "compact", "fork"])
def test_resuming_an_existing_conversation_protects_its_history(session, source, monkeypatch, no_detached_waiters):
    _, project, private = session
    base = {"cwd": str(project), "session_id": "old"}
    monkeypatch.setattr(chat, "_usage", lambda *_: 405292)
    chat.handle(private, dict(base, hook_event_name="SessionStart", source=source), 100)
    chat.handle(private, dict(base, hook_event_name="UserPromptSubmit", prompt="Continuing here."), 100)
    chat.handle(private, dict(base, hook_event_name="Stop", last_assistant_message="Ready."), 100)
    followup = dict(base, hook_event_name="UserPromptSubmit", prompt="Continue.")
    assert chat.handle(private, followup, 100) is None
    assert not state.exists(private) and not no_detached_waiters
    chat.handle(private, dict(base, hook_event_name="Stop", last_assistant_message="Ready."), 100)
    assert chat.handle(private, dict(base, hook_event_name="PreCompact", trigger="manual")) is None


@pytest.mark.parametrize("large", ["x" * 3500, "🌱" * 2100])
def test_compact_never_silently_drops_turns_when_the_budget_runs_out(session, large, no_detached_waiters):
    _, project, private = session
    base = {"cwd": str(project), "session_id": "old"}
    for request in [large, large, "Small request.", "Another small request."]:
        chat.handle(private, dict(base, hook_event_name="UserPromptSubmit", prompt=request))
        chat.handle(
            private, dict(base, hook_event_name="Stop", last_assistant_message=large if request == large else "OK")
        )
        assert (private / "checkpoint.json").stat().st_size <= chat.MAX_NOTE
    assert chat.handle(private, dict(base, hook_event_name="PreCompact", trigger="manual")) is None
    assert not state.exists(private) and not no_detached_waiters


def test_manual_resume_gives_the_user_a_recovery_id_and_preserves_focus(session):
    _, project, private = session
    original = "12345678-1234-4567-abcd-0123456789ab"
    base = {"cwd": str(project), "session_id": original}
    chat._save(private, dict(session_id=original, user="Review the notes", assistant="Checked the first file."))
    compact = dict(base, hook_event_name="PreCompact", trigger="manual", custom_instructions="Keep the room name.")
    assert chat.handle(private, compact)["decision"] == "block"
    with state.transaction(private) as run:
        run["phase"] = machine.CLEAR_SENT
    start = dict(base, hook_event_name="SessionStart", source="clear", session_id="next")
    result = chat.handle(private, start)
    assert f"claude --resume {original}" in result["systemMessage"]
    context = result["hookSpecificOutput"]["additionalContext"]
    assert "Keep the room name." in context and "Checked the first file." in context
    assert "do not repeat" in context.lower() and original not in context
    assert chat.handle(private, start) is None


def test_after_a_pending_user_message_native_compaction_keeps_the_missing_turn(session):
    _, project, private = session
    base = {"cwd": str(project), "session_id": "old"}
    for prompt in ["Start the first part.", "One more point before you answer."]:
        chat.handle(private, dict(base, hook_event_name="UserPromptSubmit", prompt=prompt))
    chat.handle(private, dict(base, hook_event_name="Stop", last_assistant_message="Recorded both."))
    assert chat.handle(private, dict(base, hook_event_name="PreCompact", trigger="manual")) is None
    assert not state.exists(private)


@pytest.mark.parametrize("prompt, attachments", [("x" * 4001, []), ("Review it", [{"type": "image"}])])
def test_unsupported_turn_cannot_pair_an_old_prompt_with_a_new_answer(
    session, prompt, attachments, no_detached_waiters
):
    _, project, private = session
    base = {"cwd": str(project), "session_id": "old"}
    chat.handle(private, dict(base, hook_event_name="UserPromptSubmit", prompt="First job."))
    chat.handle(private, dict(base, hook_event_name="Stop", last_assistant_message="Ready."))
    chat.handle(private, dict(base, hook_event_name="UserPromptSubmit", prompt=prompt, attachments=attachments))
    chat.handle(private, dict(base, hook_event_name="Stop", last_assistant_message="Second answer."))
    assert chat.handle(private, dict(base, hook_event_name="PreCompact", trigger="manual")) is None
    assert not state.exists(private) and not no_detached_waiters


@pytest.mark.parametrize("source", ["/compact", "text"])
def test_auto_handoff_never_blocks_host_compaction_or_command_prompts(session, tmp_path, source):
    _, project, private = session
    payload = {"cwd": str(project), "session_id": "old", "hook_event_name": "PreCompact", "trigger": "auto"}
    assert chat.handle(private, payload, auto_at=1) is None
    prompt = {**payload, "hook_event_name": "UserPromptSubmit", "prompt": source, "attachments": [{"type": "image"}]}
    assert chat.handle(private, prompt, auto_at=1) is None
    assert not state.exists(private)


def test_direct_hook_is_scoped_to_the_verified_agent_pane(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("PITSTOP_STATE_HOME", str(tmp_path / "pitstop-only"))
    monkeypatch.setattr(machine, "discover_owner", lambda: OWNER)
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    payload = {
        "hook_event_name": "UserPromptSubmit",
        "prompt": "Keep this task.",
        "session_id": "old",
        "cwd": str(tmp_path),
    }
    assert chat.direct(payload) is None
    private = chat.direct_path(OWNER)
    assert private.is_relative_to(tmp_path / "pitstop-only")
    assert json.loads((private / "checkpoint.json").read_text())["user"] == "Keep this task."
    assert private.stat().st_mode & 0o777 == 0o700
    chat.direct({**payload, "hook_event_name": "SessionEnd"})
    assert not private.exists()
    monkeypatch.setattr(machine, "discover_owner", lambda: (_ for _ in ()).throw(terminal.TerminalError("no pane")))
    assert chat.direct({**payload, "hook_event_name": "PreCompact", "trigger": "manual"}) is None


def test_direct_hook_defers_to_session_only_chat_plugin(tmp_path, monkeypatch):
    monkeypatch.setenv("PITSTOP_CHAT_SESSION", "1")
    monkeypatch.setenv("PITSTOP_STATE_HOME", str(tmp_path / "private"))
    monkeypatch.setattr(machine, "discover_owner", lambda: OWNER)
    payload = {
        "hook_event_name": "UserPromptSubmit",
        "session_id": "old",
        "cwd": str(tmp_path),
        "prompt": "An ordinary request",
    }
    assert chat.direct(payload) is None
    assert not chat.direct_path(OWNER).exists()


def test_session_end_preserves_an_in_progress_compact_handoff(tmp_path, monkeypatch):
    monkeypatch.setenv("PITSTOP_STATE_HOME", str(tmp_path / "private"))
    monkeypatch.setattr(machine, "discover_owner", lambda: OWNER)
    private = chat.direct_path(OWNER)
    run = queue.new_run()
    run.update(phase=machine.PREPARED, session_id="old", handoff="Read the brief.", owner=OWNER.as_dict())
    state.write(private, run)

    assert chat.direct({"hook_event_name": "SessionEnd", "session_id": "old"}) is None
    assert state.read(private) == run

"""One-off /pitstop handoffs use private session state and never replay chat history."""

from __future__ import annotations

import io
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pitstop import cli, machine, queue, state, terminal, waiter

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


@pytest.mark.parametrize("launcher", [None, "ccode"])
def test_chat_uses_session_only_hooks_and_bundled_slash_command(root, monkeypatch, launcher):
    monkeypatch.setenv("TMUX", "tmux,1,0")
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/" + name)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    directories = []

    def launch(command, cwd, check):
        assert command[0] == "/bin/" + (launcher or "claude") and cwd == root
        # Wrappers such as ccode own --settings and reject an override.
        assert "--settings" not in command
        plugin = Path(command[command.index("--plugin-dir") + 1])
        assert plugin.name == "pitstop"
        assert (plugin / "skills" / "pitstop" / "SKILL.md").is_file()
        hooks = json.loads((plugin / "hooks" / "hooks.json").read_text())["hooks"]
        assert set(hooks) == {"SessionStart", "UserPromptSubmit"}
        for group in hooks.values():
            args = shlex.split(group[0]["hooks"][0]["command"])
            assert args[:3] == ["pitstop", "hook", "--chat"]
            folder = Path(args[-1])
            directories.append(folder)
            assert folder.is_dir() and folder != root
            assert plugin.parent == folder
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", launch)
    options = ["--launcher", launcher] if launcher else []
    assert cli.main(["--root", str(root), "chat", *options]) == 0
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

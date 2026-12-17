"""Session-only /pitstop handoffs. Never put user-supplied text into tmux."""

from __future__ import annotations

import contextlib
import json
import re
import shlex
import shutil
from pathlib import Path

from . import hook, machine, queue, state, waiter
from .terminal import TerminalError

COMMAND = re.compile(r"/pitstop(?::pitstop)?(?:\s+(.*))?", re.DOTALL)


def options(private: Path) -> list[str]:
    # Keep both the skill and its hooks in one session plugin. This leaves
    # --settings available to the user's Claude Code launcher.
    plugin = private / "pitstop"
    shutil.copytree(Path(__file__).with_name("skills"), plugin / "skills")
    (plugin / "hooks").mkdir()
    command = {"type": "command", "command": f"pitstop hook --chat {shlex.quote(str(private))}"}
    hooks = {name: [{"hooks": [command]}] for name in ("UserPromptSubmit", "SessionStart")}
    (plugin / "hooks" / "hooks.json").write_text(json.dumps({"hooks": hooks}), encoding="utf-8")
    return ["--plugin-dir", str(plugin)]


def _prepare(private: Path, payload: dict, note: str) -> str:
    if not note or payload.get("attachments"):
        return "Use a text handoff, e.g. /pitstop Read PLAN.md and finish the draft. Files stay in the project."
    project = hook.project_root(payload)
    if state.exists(project) and state.read(project)["phase"] not in (machine.COMPLETE, machine.IDLE):
        return "Finish the active Pitstop queue before switching conversations."
    run = queue.new_run()
    owner = machine.bind(run)
    if not payload.get("session_id") or not machine.is_live(owner):
        return "Could not verify this Claude session. No clear sent."
    run.update(phase=machine.PREPARED, session_id=payload["session_id"], handoff=note)
    with state.locked(private):
        if state.exists(private):
            prior = state.read(private)
            if "handoff" not in prior:
                return "Handoff unavailable. This folder contains another run."
            if prior["phase"] in (machine.PREPARED, machine.CLEAR_SENT, machine.RESUME_PENDING):
                return "A handoff is already in progress."
        state.write(private, run)
        if not waiter.spawn(private, run["generation"]):
            state.run_path(private).unlink()
            return "Could not start a handoff. Please retry."
    return "Starting fresh with your handoff."


def _resume(private: Path, session: str) -> dict | None:
    if not session or not state.exists(private):
        return None
    with state.transaction(private) as run:
        if run["phase"] != machine.CLEAR_SENT or session == run["session_id"] or not run.get("handoff"):
            return None
        if machine.discover_owner().as_dict() != run["owner"]:
            return None
        note, run["handoff"] = run["handoff"], ""
        phase = machine.act(run, session_id=session)
    if phase == machine.RESUME_PENDING:
        hook._leave_a_waiter(private)
    return {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "Pitstop handoff from the user:\n" + note,
        }
    }


def handle(private: Path, payload: dict) -> dict | None:
    event = payload.get("hook_event_name")
    if event == "UserPromptSubmit":
        match = COMMAND.fullmatch(str(payload.get("prompt", "")).strip())
        if match:
            try:
                message = _prepare(private, payload, (match[1] or "").strip())
            except (OSError, state.StateError, TerminalError) as error:
                message = f"Handoff unavailable. {error}"
            # Intercept just the explicit command before Claude processes the old context.
            return {"continue": False, "stopReason": message}
    if event == "SessionStart" and payload.get("source") == "clear":
        with contextlib.suppress(OSError, state.StateError, TerminalError):
            return _resume(private, payload.get("session_id", ""))
    return None

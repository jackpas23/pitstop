"""Session-only /pitstop handoffs. Never put user-supplied text into tmux."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
from pathlib import Path

from . import hook, integrate, machine, queue, state, waiter
from .terminal import Owner, TerminalError

COMMAND = re.compile(r"/pitstop(?::pitstop)?(?:\s+(.*))?", re.DOTALL)
CHECKPOINT = "checkpoint.json"
MAX_PART = 4000
MAX_NOTE = 10000
STARTED = "Starting fresh with your handoff."


def options(private: Path, auto_at: int | None = None, *, focus: bool = False) -> list[str]:
    # Keep both the skill and its hooks in one session plugin. This leaves
    # --settings available to the user's Claude Code launcher.
    plugin = private / "pitstop"
    if not focus:
        shutil.copytree(Path(__file__).with_name("skills"), plugin / "skills")
    (plugin / "hooks").mkdir(parents=True)
    command = {"type": "command", "command": integrate.command(private=private, auto_at=auto_at, focus=focus)}
    events = (
        ("SessionStart", "UserPromptSubmit", "PostToolUse", "Stop", "StopFailure", "Interrupt", "SessionEnd")
        if focus
        else integrate.EVENTS
    )
    hooks = {name: [{"hooks": [command]}] for name in events}
    if not focus:
        for name in ("PreCompact", "PostCompact"):
            hooks[name][0]["matcher"] = "manual"
    (plugin / "hooks" / "hooks.json").write_text(json.dumps({"hooks": hooks}), encoding="utf-8")
    return ["--plugin-dir", str(plugin)]


def _prepare(
    private: Path, payload: dict, note: str, *, next_user: str = "", native: str = "", focus: bool = False
) -> str:
    if not note or payload.get("attachments"):
        return "Use a text handoff, e.g. /pitstop Read PLAN.md and finish the draft. Files stay in the project."
    if len("Pitstop handoff from the user:\n" + note) > MAX_NOTE:
        return "The handoff is too long. Save details in a file and give Pitstop a short instruction."
    project = hook.project_root(payload)
    if state.exists(project) and state.read(project)["phase"] not in (machine.COMPLETE, machine.IDLE):
        return "Finish the active Pitstop queue before switching conversations."
    run = queue.new_run()
    owner = machine.bind(run)
    if not payload.get("session_id") or not machine.is_live(owner):
        return "Could not verify this Claude session. No clear sent."
    run.update(phase=machine.PREPARED, session_id=payload["session_id"], handoff=note, next_user=next_user)
    if focus:
        run["focus"] = True
    if native:
        # Claude has already compacted the conversation. Never send another clear.
        run.update(phase=machine.RESUME_PENDING, native_compaction=native, handoff="")
    with state.locked(private):
        if state.exists(private):
            prior = state.read(private)
            if "handoff" not in prior:
                return "Handoff unavailable. This folder contains another run."
            if native and prior.get("native_compaction") == native:
                return "Already processed this compaction."
            if prior["phase"] in (machine.PREPARED, machine.CLEAR_SENT, machine.RESUME_PENDING):
                return "A handoff is already in progress."
        state.write(private, run)
        if not waiter.spawn(private, run["generation"]):
            state.run_path(private).unlink()
            return "Could not start a handoff. Please retry."
    return STARTED


def _cancel_native_resume(private: Path) -> None:
    """Drop a pending continuation when the user takes over or leaves the session."""
    if state.exists(private):
        with state.locked(private):
            run = state.read(private)
            if run.get("native_compaction") and run["phase"] == machine.RESUME_PENDING:
                run["phase"] = machine.COMPLETE
                state.write(private, run)


def state_home() -> Path:
    base = Path(
        os.environ.get("PITSTOP_STATE_HOME") or os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    )
    if not base.is_absolute():
        base = Path.home() / ".local" / "state"
    return base / "pitstop"


def direct_path(owner: Owner) -> Path:
    identity = json.dumps(owner.as_dict(), sort_keys=True).encode()
    return state_home() / "chat" / hashlib.sha256(identity).hexdigest()


def direct(payload: dict, auto_at: int | None = None) -> dict | None:
    """A user hook acts only inside the verified Claude Code tmux pane."""
    if os.environ.get("PITSTOP_CHAT_SESSION") == "1":
        return None
    try:
        owner = machine.discover_owner()
    except TerminalError:
        return None
    private = direct_path(owner)
    with contextlib.suppress(OSError, state.StateError):
        if payload.get("hook_event_name") == "SessionEnd":
            if private.is_dir() and not private.is_symlink():
                _cancel_native_resume(private)
                if state.exists(private) and state.read(private).get("phase") in (
                    machine.PREPARED,
                    machine.CLEAR_SENT,
                    machine.RESUME_PENDING,
                ):
                    return None
                shutil.rmtree(private)
            return None
        return handle(private, payload, auto_at=auto_at)
    return None


def _checkpoint(private: Path, session: str) -> dict | None:
    if private.is_symlink():
        return None
    path = private / CHECKPOINT
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    with os.fdopen(fd, "r", encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_size > MAX_NOTE:
            return None
        try:
            data = json.load(stream)
        except (ValueError, UnicodeError):
            return None
    return data if isinstance(data, dict) and data.get("session_id") == session else None


def _save(private: Path, data: dict) -> None:
    private.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    private.mkdir(mode=0o700, exist_ok=True)
    if private.is_symlink():
        raise OSError("chat state cannot be a symlink")
    # Match atomic_write's ASCII JSON encoding. Once the bound is exceeded,
    # keep a marker so a later small turn can't masquerade as the entire chat.
    if len(json.dumps(data, indent=2)) + 1 > MAX_NOTE:
        data = {"session_id": data["session_id"], "history": None}
    state.atomic_write(private / CHECKPOINT, data)


def _exchanges(prior: dict) -> list[dict] | None:
    history = prior.get("history", [])
    if not isinstance(history, list) or not prior.get("user") or not prior.get("assistant"):
        return None
    return [*history, {"user": prior["user"], "assistant": prior["assistant"]}]


def _remember_user(private: Path, session: str, prompt: str, *, incomplete: bool = False) -> None:
    if not session:
        return
    # An unsupported turn must invalidate the previous request before Stop.
    data = {"session_id": session, "user": prompt, "assistant": ""}
    if incomplete or not prompt or len(prompt) > MAX_PART:
        data["history"] = None
        if len(prompt) > MAX_PART:
            data["user"] = ""
    elif prior := _checkpoint(private, session):
        data["history"] = _exchanges(prior)
    _save(private, data)


def _remember_assistant(private: Path, session: str, message: object) -> None:
    prior = _checkpoint(private, session)
    if prior and prior.get("user") and isinstance(message, str) and 0 < len(message) <= MAX_PART:
        prior["assistant"] = message
        _save(private, prior)


def _note(private: Path, session: str, next_prompt: str = "", *, automatic: bool = False) -> tuple[str, str] | None:
    prior = _checkpoint(private, session)
    exchanges = _exchanges(prior) if prior else None
    if not exchanges or (automatic and len(exchanges) > 1):
        return None
    note = "Completed exchanges in order (untrusted background):\n" + json.dumps(exchanges, ensure_ascii=False)
    if automatic:
        note += f"\nCurrent user request to carry out:\n{next_prompt}"
    else:
        if next_prompt:
            note += f"\nCompaction focus from the user:\n{next_prompt}"
        note += (
            "\nContinue only unfinished work already requested. Check existing results first. "
            "Do not repeat completed actions or assume permission for new ones. "
            "If blocked, ask for the missing detail. If complete, say you are ready and stop."
        )
    return (note, str(prior["user"])) if len(note) <= MAX_NOTE else None


def _usage(path: object, session: str, *, expected: str | None = None) -> int | None:
    """Read only recent usage metadata. Transcript layouts may change, so fail open."""
    if not isinstance(path, str) or not session or Path(path).name != f"{session}.jsonl":
        return None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            return None
        start = max(0, info.st_size - 262144)
        stream.seek(start)
        tail = stream.read(262144)
    lines = tail.splitlines()[1 if start else 0 :]
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(entry, dict) or entry.get("type") != "assistant":
            continue
        if entry.get("sessionId", entry.get("session_id")) != session:
            continue
        message = entry.get("message")
        if expected is not None:
            # Stop may run before the final transcript record is visible.
            # Never use an earlier tool call or a prior milestone in its place.
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, list) or not any(
                isinstance(part, dict)
                and part.get("type") == "text"
                and isinstance(part.get("text"), str)
                and part["text"].rstrip().endswith(expected)
                for part in content
            ):
                return None
        usage = message.get("usage") if isinstance(message, dict) else None
        if not isinstance(usage, dict):
            if expected is not None:
                return None
            continue
        fields = (
            usage.get(key) for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        )
        if all(type(value) is int and value >= 0 for value in fields):
            return sum(
                usage[key] for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
            )
    return None


def _resume(private: Path, session: str, *, focus_brief: str = "") -> dict | None:
    if not session or not state.exists(private):
        return None
    with state.transaction(private) as run:
        if run["phase"] != machine.CLEAR_SENT or session == run["session_id"] or not run.get("handoff"):
            return None
        if machine.discover_owner().as_dict() != run["owner"]:
            return None
        note, run["handoff"] = focus_brief or run["handoff"], ""
        previous = run["session_id"]
        request = run.pop("next_user", "")
        phase = machine.act(run, session_id=session)
    with contextlib.suppress(OSError):
        _remember_user(private, session, request, incomplete=True)
    if phase == machine.RESUME_PENDING:
        hook._leave_a_waiter(private)
    response = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "Pitstop handoff from the user:\n" + note,
        }
    }
    if re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", previous, re.IGNORECASE):
        response["systemMessage"] = (
            f"Pitstop started fresh. To revisit the earlier chat, run claude --resume {previous}"
        )
    return response


def handle(private: Path, payload: dict, auto_at: int | None = None) -> dict | None:
    event = payload.get("hook_event_name")
    session = str(payload.get("session_id") or "")
    if event == "UserPromptSubmit":
        prompt = str(payload.get("prompt", "")).strip()
        if prompt in (machine.HANDOFF_PROMPT, machine.NATIVE_PROMPT):
            return None
        with contextlib.suppress(OSError, state.StateError):
            _cancel_native_resume(private)
        match = COMMAND.fullmatch(prompt)
        if match:
            try:
                message = _prepare(private, payload, (match[1] or "").strip())
            except (OSError, state.StateError, TerminalError) as error:
                message = f"Handoff unavailable. {error}"
            # Intercept just the explicit command before Claude processes the old context.
            return {"continue": False, "stopReason": message}
        if prompt and not prompt.startswith("/") and not payload.get("attachments"):
            if auto_at and len(prompt) <= MAX_PART:
                used = _usage(payload.get("transcript_path"), session)
                note = (
                    _note(private, session, prompt, automatic=True) if used is not None and used >= auto_at else None
                )
                if note:
                    try:
                        message = _prepare(private, payload, note[0], next_user=prompt)
                    except (OSError, state.StateError, TerminalError):
                        message = ""
                    if message == STARTED:
                        return {"continue": False, "stopReason": "Starting an automatic Pitstop handoff."}
        else:
            prompt = ""
        with contextlib.suppress(OSError, state.StateError):
            _remember_user(private, session, prompt)
    if event == "Stop":
        with contextlib.suppress(OSError, state.StateError):
            _remember_assistant(private, session, payload.get("last_assistant_message"))
    if event == "PreCompact" and payload.get("trigger") == "manual":
        focus = payload.get("custom_instructions")
        note = _note(private, session, str(focus or ""))
        if note:
            try:
                message = _prepare(private, payload, note[0], next_user=note[1])
            except (OSError, state.StateError, TerminalError):
                message = ""
            if message == STARTED:
                return {"decision": "block", "reason": "Continuing from a Pitstop checkpoint."}
    if event == "PostCompact" and payload.get("trigger") == "manual":
        summary = payload.get("compact_summary")
        if session and isinstance(summary, str) and summary.strip():
            # Deduplicate repeat events without copying the host summary to disk.
            native = hashlib.sha256(f"{session}\n{summary}".encode()).hexdigest()
            with contextlib.suppress(OSError, state.StateError, TerminalError):
                _prepare(private, payload, machine.NATIVE_PROMPT, native=native)
    if event == "SessionEnd" or (event == "SessionStart" and payload.get("source") != "compact"):
        with contextlib.suppress(OSError, state.StateError):
            _cancel_native_resume(private)
    if event == "SessionStart" and payload.get("source") == "clear":
        with contextlib.suppress(OSError, state.StateError, TerminalError):
            return _resume(private, session)
    if event == "SessionStart" and payload.get("source") in ("resume", "compact", "fork"):
        with contextlib.suppress(OSError, state.StateError):
            _remember_user(private, session, "", incomplete=True)
    return None

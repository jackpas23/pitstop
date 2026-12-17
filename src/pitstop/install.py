"""Wiring the hook into a harness's settings file, without trampling what is there.

Settings files are hand-edited and full of other people's work. This merges one
command into four events, preserving other settings. Entries are matched by
exact command so installing twice is safe and removal leaves neighbours intact.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

#: Where the lap is driven from. Stop settles the previous turn, SessionStart
#: is how a completed clear announces itself, and the other two are cheap
#: retries for a transition the terminal was not ready for a moment ago.
HOOK_EVENTS = ("Stop", "SessionStart", "UserPromptSubmit", "PreToolUse")
# An isolated tool install exposes pitstop on PATH, but its modules may be
# invisible to the system python3. Use the CLI's own interpreter for hooks.
HOOK_COMMAND = "pitstop hook"
LEGACY_COMMAND = "python3 -m pitstop.hook"


def settings_path(root: Path, *, scope: str = "project") -> Path:
    if scope == "user":
        return Path.home() / ".claude" / "settings.json"
    if scope == "local":
        return root / ".claude" / "settings.local.json"
    return root / ".claude" / "settings.json"


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"{path} is not readable JSON, so it will not be edited: {error}") from error
    if not isinstance(payload, dict):
        raise RuntimeError(f"{path} must contain a JSON object. No settings were changed.")
    return payload


def _entry() -> dict[str, Any]:
    return {"matcher": "", "hooks": [{"type": "command", "command": HOOK_COMMAND}]}


def _entries(group: Any) -> list:
    entries = group.get("hooks") if isinstance(group, dict) else None
    return entries if isinstance(entries, list) else []


def _ours(hook: Any) -> bool:
    return (
        isinstance(hook, dict)
        and hook.get("type") == "command"
        and hook.get("command") in (HOOK_COMMAND, LEGACY_COMMAND)
    )


def plan(path: Path) -> list[str]:
    """Which events are missing the hook. Empty means already installed."""
    settings = _load(path)
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    missing = []
    for event in HOOK_EVENTS:
        groups = hooks.get(event) or []
        if not any(_ours(h) and h["command"] == HOOK_COMMAND for g in groups for h in _entries(g)):
            missing.append(event)
    return missing


def install(path: Path) -> list[str]:
    """Add the hook to any event missing it. Returns the events changed."""
    settings = _load(path)
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise RuntimeError(f"{path} has a 'hooks' key that is not an object; refusing to edit it")
    changed = []
    for event in HOOK_EVENTS:
        groups = hooks.setdefault(event, [])
        if not isinstance(groups, list):
            raise RuntimeError(f"{path} has hooks.{event} as {type(groups).__name__}; refusing to edit it")
        ours = [h for g in groups for h in _entries(g) if _ours(h)]
        if not ours:
            groups.append(_entry())
        elif all(h["command"] == HOOK_COMMAND for h in ours):
            continue
        else:
            for hook in ours:
                hook["command"] = HOOK_COMMAND
        changed.append(event)
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return changed


def uninstall(path: Path) -> list[str]:
    """Remove only the entries pitstop added. Returns the events changed."""
    settings = _load(path)
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return []
    changed = []
    for event in HOOK_EVENTS:
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        for index in reversed(range(len(groups))):
            group = groups[index]
            entries = _entries(group)
            if not any(_ours(h) for h in entries):
                continue
            group["hooks"] = [h for h in entries if not _ours(h)]
            if not group["hooks"]:
                del groups[index]
            if event not in changed:
                changed.append(event)
        if not groups and event in changed:
            del hooks[event]
    if changed:
        if not hooks:
            del settings["hooks"]
        path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return changed

"""Wiring the hook into a harness's settings file, without trampling what is there.

Settings files are hand-edited and full of other people's work. This merges one
command into four events and leaves everything else byte-identical, is
idempotent, and can take itself back out again. It never rewrites a hook it did
not add: entries are matched on the pitstop command itself.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

#: Where the lap is driven from. Stop settles the previous turn, SessionStart
#: is how a completed clear announces itself, and the other two are cheap
#: retries for a transition the terminal was not ready for a moment ago.
HOOK_EVENTS = ("Stop", "SessionStart", "UserPromptSubmit", "PreToolUse")
HOOK_COMMAND = "python3 -m pitstop.hook"
MARKER = "pitstop.hook"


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
    return payload if isinstance(payload, dict) else {}


def _entry() -> dict[str, Any]:
    return {"matcher": "", "hooks": [{"type": "command", "command": HOOK_COMMAND}]}


def _has_pitstop(group: Any) -> bool:
    if not isinstance(group, dict):
        return False
    return any(isinstance(hook, dict) and MARKER in str(hook.get("command", "")) for hook in group.get("hooks", []))


def plan(path: Path) -> list[str]:
    """Which events are missing the hook. Empty means already installed."""
    settings = _load(path)
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    missing = []
    for event in HOOK_EVENTS:
        groups = hooks.get(event) or []
        if not any(_has_pitstop(group) for group in groups):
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
        if any(_has_pitstop(group) for group in groups):
            continue
        groups.append(_entry())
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
    for event in list(hooks):
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        kept = [group for group in groups if not _has_pitstop(group)]
        if len(kept) != len(groups):
            changed.append(event)
            if kept:
                hooks[event] = kept
            else:
                del hooks[event]
    if changed:
        path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return changed

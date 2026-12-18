"""Install the optional Claude Code hooks without replacing unrelated settings."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path

from . import state

EVENTS = ("UserPromptSubmit", "SessionStart", "Stop", "SessionEnd", "PreCompact", "PostCompact")
SKILL = Path(__file__).with_name("skills") / "pitstop" / "SKILL.md"
MARKER = "\n<!-- pitstop-managed:"


def _managed_skill(source: str) -> str:
    body = source.rstrip("\n")
    digest = hashlib.sha256(body.encode()).hexdigest()
    return f"{body}{MARKER}{digest} -->\n"


def _is_managed_skill(content: str) -> bool:
    body, marker, trailer = content.rpartition(MARKER)
    return bool(marker and trailer == f"{hashlib.sha256(body.encode()).hexdigest()} -->\n")


def command(*, private: Path | None = None, auto_at: int | None = None, focus: bool = False) -> str:
    args = [sys.executable, "-m", "pitstop", "hook"]
    args += ["--focus" if focus else "--chat", str(private)] if private is not None else ["--direct"]
    if auto_at is not None:
        args += ["--auto-at", str(auto_at)]
    # An uninstalled or moved Python environment must never block Claude.
    return " ".join(shlex.quote(arg) for arg in args) + " || true"


def _direct_command(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parts = shlex.split(value)
    except ValueError:
        return False
    if parts[:3] == ["pitstop", "hook", "--direct"]:
        return len(parts) == 3 or (len(parts) == 5 and parts[3] == "--auto-at" and parts[4].isdigit())
    return (
        len(parts) in (7, 9)
        and Path(parts[0]).is_absolute()
        and parts[1:5] == ["-m", "pitstop", "hook", "--direct"]
        and parts[-2:] == ["||", "true"]
        and (len(parts) == 7 or (parts[5] == "--auto-at" and parts[6].lstrip("-").isdigit()))
    )


def paths(root: Path, scope: str) -> tuple[Path, Path]:
    base = Path.home() / ".claude" if scope == "user" else root / ".claude"
    return base / "settings.json", base / "skills" / "pitstop" / "SKILL.md"


def _read(path: Path) -> dict:
    if path.is_symlink():
        raise RuntimeError(f"{path} is a symlink. Leave this settings file unchanged.")
    if not path.exists():
        return {}
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RuntimeError(f"{path} is not readable JSON. No settings were changed.") from error
    if not isinstance(settings, dict) or not isinstance(settings.get("hooks", {}), dict):
        raise RuntimeError(f"{path} must contain an object with an optional hooks object.")
    for event in EVENTS:
        if event in settings.get("hooks", {}) and not isinstance(settings["hooks"][event], list):
            raise RuntimeError(f"{path} has an invalid hooks.{event} list.")
    return settings


def _write_skill(path: Path, text: str) -> None:
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".pitstop-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _strip(groups: list) -> list:
    cleaned = []
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            cleaned.append(group)
            continue
        remaining = [
            item
            for item in group["hooks"]
            if not (isinstance(item, dict) and item.get("type") == "command" and _direct_command(item.get("command")))
        ]
        if remaining:
            cleaned.append({**group, "hooks": remaining})
    return cleaned


def configure(root: Path, scope: str, *, auto_at: int | None = None, remove: bool = False) -> tuple[Path, Path]:
    settings_path, skill_path = paths(root, scope)
    for directory in (settings_path.parent, skill_path.parent.parent, skill_path.parent):
        if directory.is_symlink():
            raise RuntimeError(f"{directory} is a symlink. Leave this Claude directory unchanged.")
    settings = _read(settings_path)
    if skill_path.is_symlink():
        raise RuntimeError(f"{skill_path} is a symlink. Leave this skill unchanged.")
    source = _managed_skill(SKILL.read_text(encoding="utf-8"))
    existing_skill = skill_path.read_text(encoding="utf-8") if skill_path.exists() else None
    if not remove and existing_skill not in (None, source) and not _is_managed_skill(existing_skill):
        raise RuntimeError(f"An existing skill at {skill_path} differs from Pitstop. No files were changed.")

    updated = json.loads(json.dumps(settings))
    hooks = updated.setdefault("hooks", {})
    hook_command = command(auto_at=auto_at)
    for event in EVENTS:
        groups = _strip(hooks.get(event, []))
        if not remove:
            entry = {"hooks": [{"type": "command", "command": hook_command}]}
            if event in ("PreCompact", "PostCompact"):
                entry["matcher"] = "manual"
            groups.append(entry)
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)
    if not hooks:
        updated.pop("hooks", None)

    changed_skill = False
    try:
        if not remove and existing_skill != source:
            skill_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            _write_skill(skill_path, source)
            changed_skill = True
        if updated != settings:
            settings_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            state.atomic_write(settings_path, updated)
    except BaseException:
        if changed_skill:
            if existing_skill is None:
                skill_path.unlink(missing_ok=True)
            else:
                _write_skill(skill_path, existing_skill)
        raise
    if remove and skill_path.is_file() and _is_managed_skill(skill_path.read_text(encoding="utf-8")):
        skill_path.unlink()
    return settings_path, skill_path

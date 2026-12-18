"""A direct Claude integration changes only its own hooks and skill."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest

from pitstop import cli, integrate, state


def _paths(root: Path, scope: str) -> tuple[Path, Path]:
    base = root / ".claude" if scope == "project" else root / "home" / ".claude"
    return base / "settings.json", base / "skills" / "pitstop" / "SKILL.md"


@pytest.mark.parametrize("scope", ["project", "user"])
def test_integrate_installs_and_removes_only_its_own_hooks_and_skill(root, monkeypatch, scope):
    monkeypatch.setenv("HOME", str(root / "home"))
    settings, skill = _paths(root, scope)
    settings.parent.mkdir(parents=True)
    existing = {
        "theme": "dark",
        "hooks": {"PreCompact": [{"matcher": "manual", "hooks": [{"type": "command", "command": "my-audit-hook"}]}]},
    }
    settings.write_text(json.dumps(existing))
    assert cli.main(["--root", str(root), "integrate", "claude", "--scope", scope, "--auto-at", "160000"]) == 0
    configured = json.loads(settings.read_text())
    assert configured["theme"] == "dark"
    assert configured["hooks"]["PreCompact"][0] == existing["hooks"]["PreCompact"][0]
    assert skill.is_file() and "Pitstop" in skill.read_text()
    assert settings.stat().st_mode & 0o777 == 0o600
    assert skill.stat().st_mode & 0o777 == 0o600
    for event in ["UserPromptSubmit", "SessionStart", "Stop", "SessionEnd", "PreCompact", "PostCompact"]:
        commands = [item["command"] for group in configured["hooks"][event] for item in group["hooks"]]
        assert any(
            shlex.split(command)[:5] == [sys.executable, "-m", "pitstop", "hook", "--direct"]
            and shlex.split(command)[-4:] == ["--auto-at", "160000", "||", "true"]
            for command in commands
        )
    assert configured["hooks"]["PreCompact"][-1]["matcher"] == "manual"
    assert configured["hooks"]["PostCompact"][-1]["matcher"] == "manual"
    snapshot = settings.read_bytes()
    assert cli.main(["--root", str(root), "integrate", "claude", "--scope", scope, "--auto-at", "160000"]) == 0
    assert settings.read_bytes() == snapshot
    assert cli.main(["--root", str(root), "integrate", "claude", "--scope", scope, "--remove"]) == 0
    assert json.loads(settings.read_text()) == existing
    assert not skill.exists()


def test_integration_refuses_an_existing_skill_without_touching_settings(root, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(root / "home"))
    settings, skill = _paths(root, "user")
    skill.parent.mkdir(parents=True)
    skill.write_text("someone else's skill")
    assert cli.main(["integrate", "claude"]) == 1
    assert "existing" in capsys.readouterr().err.lower()
    assert not settings.exists() and skill.read_text() == "someone else's skill"


def test_integration_refuses_settings_symlinks(root, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(root / "home"))
    settings, skill = _paths(root, "user")
    settings.parent.mkdir(parents=True)
    target = root / "other.json"
    target.write_text('{"keep":true}')
    settings.symlink_to(target)
    assert cli.main(["integrate", "claude"]) == 1
    assert "symlink" in capsys.readouterr().err.lower()
    assert target.read_text() == '{"keep":true}' and not skill.exists()


def test_reinstall_upgrades_an_unmodified_managed_skill_but_preserves_user_edits(root, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(root / "home"))
    settings, skill = _paths(root, "user")
    assert cli.main(["integrate", "claude"]) == 0
    assert "pitstop-managed:" in skill.read_text()
    old_settings = json.loads(settings.read_text())

    upgraded_source = root / "upgraded-skill.md"
    upgraded_source.write_text(integrate.SKILL.read_text() + "\nUse the improved handoff.\n")
    monkeypatch.setattr(integrate, "SKILL", upgraded_source)
    assert cli.main(["integrate", "claude"]) == 0
    assert "Use the improved handoff." in skill.read_text()
    assert json.loads(settings.read_text()) == old_settings

    skill.write_text(skill.read_text().replace("improved", "custom"))
    before = skill.read_text()
    assert cli.main(["integrate", "claude"]) == 1
    assert "differs" in capsys.readouterr().err
    assert skill.read_text() == before


def test_failed_settings_update_restores_the_previous_managed_skill(root, monkeypatch):
    monkeypatch.setenv("HOME", str(root / "home"))
    settings, skill = _paths(root, "user")
    assert cli.main(["integrate", "claude"]) == 0
    before_skill, before_settings = skill.read_bytes(), settings.read_bytes()

    upgraded_source = root / "upgraded-skill.md"
    upgraded_source.write_text(integrate.SKILL.read_text() + "\nNew behavior.\n")
    monkeypatch.setattr(integrate, "SKILL", upgraded_source)

    def unavailable(*_args, **_kwargs):
        raise OSError("disk is full")

    monkeypatch.setattr(state, "atomic_write", unavailable)
    assert cli.main(["integrate", "claude", "--auto-at", "1000"]) == 1
    assert skill.read_bytes() == before_skill
    assert settings.read_bytes() == before_settings


def test_removal_keeps_an_edited_skill_and_says_so(root, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(root / "home"))
    settings, skill = _paths(root, "user")
    assert cli.main(["integrate", "claude"]) == 0
    capsys.readouterr()
    skill.write_text(skill.read_text().replace("Pitstop hook", "Custom hook"))
    assert cli.main(["integrate", "claude", "--remove"]) == 0
    assert "kept" in capsys.readouterr().out.lower()
    assert skill.is_file()
    assert json.loads(settings.read_text()) == {}


@pytest.mark.parametrize("link", [".claude", ".claude/skills"])
def test_integration_refuses_parent_directory_symlinks(root, monkeypatch, capsys, link):
    monkeypatch.setenv("HOME", str(root / "home"))
    outside = root / "outside"
    outside.mkdir()
    target = root / link
    target.parent.mkdir(parents=True, exist_ok=True)
    target.symlink_to(outside, target_is_directory=True)
    assert cli.main(["--root", str(root), "integrate", "claude", "--scope", "project"]) == 1
    assert "symlink" in capsys.readouterr().err.lower()
    assert not list(outside.iterdir())


@pytest.mark.parametrize("threshold", ["0", "-1"])
def test_auto_threshold_must_be_positive(root, monkeypatch, capsys, threshold):
    monkeypatch.setenv("HOME", str(root / "home"))
    assert cli.main(["--root", str(root), "integrate", "claude", "--auto-at", threshold]) != 0
    assert "positive" in capsys.readouterr().err.lower()
    assert not list(root.iterdir())

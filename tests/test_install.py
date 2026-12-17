"""Settings files belong to the user. This edits four keys and nothing else."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pitstop import install


def read(path: Path) -> dict:
    return json.loads(path.read_text())


def test_install_adds_every_event(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    assert sorted(install.install(path)) == sorted(install.HOOK_EVENTS)
    assert sorted(read(path)["hooks"]) == sorted(install.HOOK_EVENTS)


def test_install_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    install.install(path)
    before = path.read_text()
    assert install.install(path) == []
    assert path.read_text() == before


def test_install_preserves_unrelated_settings(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"model": "opus", "permissions": {"allow": ["Bash"]}}))
    install.install(path)
    settings = read(path)
    assert settings["model"] == "opus"
    assert settings["permissions"] == {"allow": ["Bash"]}


def test_install_preserves_someone_elses_hooks(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    theirs = {"matcher": "", "hooks": [{"type": "command", "command": "their-tool.sh"}]}
    path.write_text(json.dumps({"hooks": {"Stop": [theirs]}}))
    install.install(path)
    assert theirs in read(path)["hooks"]["Stop"]
    assert len(read(path)["hooks"]["Stop"]) == 2


def test_uninstall_removes_only_our_entry(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    theirs = {"matcher": "", "hooks": [{"type": "command", "command": "their-tool.sh"}]}
    path.write_text(json.dumps({"hooks": {"Stop": [theirs]}}))
    install.install(path)
    install.uninstall(path)
    assert read(path)["hooks"]["Stop"] == [theirs]


def test_uninstall_drops_an_event_it_emptied(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    install.install(path)
    install.uninstall(path)
    assert read(path).get("hooks", {}) == {}


def test_uninstall_on_a_clean_file_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"model": "opus"}))
    assert install.uninstall(path) == []


def test_plan_lists_only_missing_events(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    assert sorted(install.plan(path)) == sorted(install.HOOK_EVENTS)
    install.install(path)
    assert install.plan(path) == []


def test_unreadable_json_is_refused_rather_than_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("{ broken")
    with pytest.raises(RuntimeError, match="not readable JSON"):
        install.install(path)
    assert path.read_text() == "{ broken"


def test_a_hooks_key_of_the_wrong_type_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hooks": "surprise"}))
    with pytest.raises(RuntimeError, match="not an object"):
        install.install(path)


def test_an_event_of_the_wrong_type_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hooks": {"Stop": "surprise"}}))
    with pytest.raises(RuntimeError, match="refusing to edit"):
        install.install(path)


def test_settings_path_scopes(tmp_path: Path) -> None:
    assert install.settings_path(tmp_path).name == "settings.json"
    assert install.settings_path(tmp_path, scope="local").name == "settings.local.json"
    assert install.settings_path(tmp_path, scope="user").is_absolute()


def test_reinstall_upgrades_only_exact_legacy_commands_and_preserves_mixed_groups(tmp_path):
    path = tmp_path / "settings.json"
    legacy = {"type": "command", "command": "python3 -m pitstop.hook", "timeout": 10}
    other = {"type": "command", "command": "echo pitstop.hook"}
    path.write_text(json.dumps({"hooks": {"Stop": [{"matcher": "", "hooks": [legacy, other]}]}}))
    assert "Stop" in install.plan(path)
    assert "Stop" in install.install(path)
    entries = read(path)["hooks"]["Stop"]
    assert entries == [{"matcher": "", "hooks": [dict(legacy, command="pitstop hook"), other]}]
    assert install.install(path) == []
    install.uninstall(path)
    assert read(path)["hooks"] == {"Stop": [{"matcher": "", "hooks": [other]}]}


def test_uninstall_still_recognises_the_previous_install_command(tmp_path):
    path = tmp_path / "settings.json"
    legacy = {"type": "command", "command": "python3 -m pitstop.hook"}
    path.write_text(json.dumps({"hooks": {"Stop": [{"matcher": "", "hooks": [legacy]}]}}))
    assert install.uninstall(path) == ["Stop"]
    assert read(path) == {}


@pytest.mark.parametrize("content", ["[]", "null", '"unexpected"'])
def test_invalid_settings_object_is_preserved(tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_text(content)
    with pytest.raises(RuntimeError, match="object"):
        install.install(path)
    assert path.read_text() == content

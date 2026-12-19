"""The Claude marketplace bundle can run without a PyPI install."""

import io
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from pitstop import chat, machine, state, terminal

ROOT = Path(__file__).resolve().parents[1]
EVENTS = {"UserPromptSubmit", "SessionStart", "Stop", "SessionEnd", "PreCompact", "PostCompact"}


def test_marketplace_points_at_self_contained_plugin():
    manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    marketplace = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    assert manifest["name"] == "pitstop"
    assert marketplace["plugins"][0]["name"] == manifest["name"]
    assert marketplace["plugins"][0]["source"] == "./"
    assert manifest["skills"] == ["./src/pitstop/skills/"]
    assert manifest["userConfig"]["auto_at"]["default"] == 0
    assert manifest["userConfig"]["auto_at"]["min"] == 0
    assert (ROOT / "src/pitstop/skills/pitstop/SKILL.md").is_file()


def test_catalog_can_inventory_hooks_and_display_platform_limits():
    manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    marketplace = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    # A catalog reading inline hooks and default hook files must disclose all six events.
    assert isinstance(manifest["hooks"], dict)
    assert set(manifest["hooks"]) == EVENTS
    for listing in (manifest, marketplace["plugins"][0]):
        for requirement in ("Linux", "macOS", "Python 3.10+", "tmux"):
            assert requirement in listing["description"]


@pytest.mark.parametrize("override", ["sys.platform = 'win32'", "sys.version_info = (3, 9, 18)"])
def test_incompatible_hook_exits_before_loading_pitstop(tmp_path, override):
    code = f"""
import runpy, sys
{override}
try:
    runpy.run_path(sys.argv[1], run_name="__main__")
except SystemExit as exc:
    assert exc.code == 0, exc.code
assert 'pitstop' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(ROOT / "scripts/plugin_hook.py")],
        cwd=tmp_path,
        input="{}",
        capture_output=True,
        text=True,
        env={**os.environ, "PITSTOP_STATE_HOME": str(tmp_path / "state")},
    )
    assert result.returncode == 0, result.stderr
    assert not result.stdout and not result.stderr
    assert not list(tmp_path.iterdir())


def test_only_claude_loads_claude_hooks():
    # Both clients load hooks/hooks.json automatically, even without a manifest entry.
    assert not (ROOT / "hooks/hooks.json").exists()
    manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    assert set(manifest["hooks"]) == EVENTS
    assert not (ROOT / "hooks/claude.json").exists()
    gemini = json.loads((ROOT / "gemini-extension.json").read_text())
    assert gemini["name"] == "pitstop-brief"
    assert not gemini.get("mcpServers")
    assert list(ROOT.glob("skills/*/SKILL.md")) == [ROOT / "skills/pitstop-brief/SKILL.md"]


def test_grok_catalog_indexes_brief_without_falling_back_to_claude_hooks():
    # The marketplace indexer checks client manifests before the portable plugin.json.
    paths = [ROOT / folder / "plugin.json" for folder in (".grok-plugin", ".cursor-plugin", ".claude-plugin")]
    catalog = json.loads(next(path for path in paths if path.is_file()).read_text())
    portable = json.loads((ROOT / "plugin.json").read_text())
    assert catalog["name"] == portable["name"]
    assert catalog == {key: portable[key] for key in ("name", "version", "description", "license")}


def test_copilot_marketplace_installs_only_the_portable_skill():
    manifest = json.loads((ROOT / "plugin.json").read_text())
    marketplace = json.loads((ROOT / ".github/plugin/marketplace.json").read_text())
    gemini = json.loads((ROOT / "gemini-extension.json").read_text())
    assert manifest["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    assert manifest["name"] == gemini["name"] == "pitstop-brief"
    assert manifest["version"] == gemini["version"]
    assert marketplace["name"] == "pitstop-tools"
    (entry,) = marketplace["plugins"]
    assert entry["name"] == manifest["name"]
    assert (ROOT / entry["source"]).resolve() == ROOT
    assert set(manifest["extensions"]) == {"com.openai"}
    assert not (ROOT / "com.github.copilot/hooks/hooks.json").exists()
    assert not (ROOT / "mcp.json").exists()


def test_codex_discovers_brief_without_falling_back_to_claude_marketplace():
    marketplace = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
    assert marketplace["name"] == "pitstop-tools"
    (entry,) = marketplace["plugins"]
    assert entry["name"] == "pitstop-brief"
    assert entry["source"] == {"source": "local", "path": "./"}
    assert entry["policy"]["installation"] == "AVAILABLE"
    manifest = json.loads((ROOT / entry["source"]["path"] / "plugin.json").read_text())
    assert manifest["name"] == entry["name"]
    # The extension contains presentation metadata only. Claude's hooks stay in its manifest.
    overlay = manifest["extensions"]["com.openai"]
    assert set(overlay) == {"interface"}
    ui = overlay["interface"]
    assert ui["displayName"] == "Pitstop Brief"
    assert 0 < len(ui["shortDescription"]) <= 30
    assert "read-only" in ui["longDescription"].lower()
    icon = ROOT / ui["composerIcon"]
    assert icon.resolve() == ROOT / "assets/flag.png"
    assert 0 < icon.stat().st_size < 50 * 1024
    for extra in ("hooks.json", "hooks/hooks.json", "mcp.json", ".mcp.json", ".app.json"):
        assert not (ROOT / extra).exists()


def test_plugin_hooks_use_bundled_source_without_shell_interpolation(tmp_path):
    manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    hooks = manifest["hooks"]
    assert set(hooks) == EVENTS
    for event, groups in hooks.items():
        assert len(groups) == 1
        assert groups[0]["hooks"] == [
            {
                "type": "command",
                "command": "python3",
                "args": ["${CLAUDE_PLUGIN_ROOT}/scripts/plugin_hook.py"],
            }
        ]
        if event in ("PreCompact", "PostCompact"):
            assert groups[0]["matcher"] == "manual"

    # -I ignores the checkout and user site packages. The script must add its
    # own source tree; a machine-level pitstop installation cannot mask failure.
    env = {**os.environ, "PYTHONPATH": "", "PYTHONNOUSERSITE": "1", "PITSTOP_STATE_HOME": str(tmp_path / "state")}
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "scripts/plugin_hook.py")],
        input=json.dumps({"hook_event_name": "SessionEnd", "session_id": "test", "cwd": str(tmp_path)}),
        text=True,
        capture_output=True,
        cwd=tmp_path,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("option", [None, "", "invalid", "0", "-1", "160000"])
def test_plugin_requires_opt_in_before_clearing_an_ordinary_followup(
    option, tmp_path, monkeypatch, capsys, no_detached_waiters
):
    owner = terminal.Owner("/tmp/fake", "%1", 1, "a", 2, "b")
    monkeypatch.setattr(machine, "discover_owner", lambda: owner)
    monkeypatch.setattr(machine, "is_live", lambda owner: True)
    monkeypatch.setenv("PITSTOP_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("PITSTOP_CHAT_SESSION", raising=False)
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_AUTO_AT", raising=False)
    if option is not None:
        monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_AUTO_AT", option)
    monkeypatch.setenv("PYTHONPATH", "")
    monkeypatch.setattr(sys, "path", sys.path.copy())
    transcript = tmp_path / "example.jsonl"
    usage = {"input_tokens": 292, "cache_creation_input_tokens": 5000, "cache_read_input_tokens": 400000}
    transcript.write_text(json.dumps({"type": "assistant", "sessionId": "example", "message": {"usage": usage}}))

    def hook(event, **kwargs):
        payload = dict(session_id="example", cwd=str(tmp_path), hook_event_name=event, **kwargs)
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        with pytest.raises(SystemExit) as exit_info:
            runpy.run_path(str(ROOT / "scripts/plugin_hook.py"), run_name="__main__")
        assert exit_info.value.code == 0
        return capsys.readouterr().out

    assert not hook("UserPromptSubmit", prompt="Remember the meeting room Cedar.")
    assert not hook("Stop", last_assistant_message="Ready.")
    followup = "Which room did we pick?"
    result = hook("UserPromptSubmit", prompt=followup, transcript_path=str(transcript))
    private = chat.direct_path(owner)
    if option == "160000":
        assert json.loads(result)["continue"] is False
        assert state.read(private)["next_user"] == followup
        assert len(no_detached_waiters) == 1
    else:
        assert not result and not state.exists(private) and not no_detached_waiters
        assert chat._checkpoint(private, "example")["user"] == followup

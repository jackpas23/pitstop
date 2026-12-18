"""The Claude marketplace bundle can run without a PyPI install."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVENTS = {"UserPromptSubmit", "SessionStart", "Stop", "SessionEnd", "PreCompact"}


def test_marketplace_points_at_self_contained_plugin():
    manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    marketplace = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    assert manifest["name"] == "pitstop"
    assert marketplace["plugins"][0]["name"] == manifest["name"]
    assert marketplace["plugins"][0]["source"] == "./"
    assert manifest["skills"] == ["./src/pitstop/skills/"]
    assert manifest["userConfig"]["auto_at"]["default"] == 160000
    assert manifest["userConfig"]["auto_at"]["min"] == 0
    assert (ROOT / "src/pitstop/skills/pitstop/SKILL.md").is_file()


def test_plugin_hooks_use_bundled_source_without_shell_interpolation(tmp_path):
    hooks = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]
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
        if event == "PreCompact":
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

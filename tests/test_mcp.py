"""The MCP process only sees one operator-selected queue, with text sharing opt-in."""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from pitstop import __version__, cli, queue, state

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def run(tmp_path):
    data = queue.new_run(briefing="PRIVATE INSTRUCTIONS")
    queue.add(data, queue.new_task("Reconcile", "Compare quotes.", metadata={"key": "PRIVATE METADATA"}))
    queue.add(data, queue.new_task("Other", "PRIVATE FUTURE"))
    queue.start(data)
    data.update(phase="running", history=["PRIVATE PAST"])
    state.write(tmp_path, data)
    return data


def test_registry_tracks_release_and_discloses_package_ownership():
    manifest = json.loads((ROOT / "server.json").read_text())
    (package,) = manifest["packages"]
    assert manifest["version"] == package["version"] == __version__
    assert package["identifier"] == "pitstop-queue"
    assert package["transport"] == {"type": "stdio"}
    assert f"<!-- mcp-name: {manifest['name']} -->" in (ROOT / "README.md").read_text()
    assert 'pitstop-queue = "pitstop.cli:main"' in (ROOT / "pyproject.toml").read_text()


def test_require_explicit_project_and_optional_sdk(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for args in ([], ["--root", "."], ["--root", str(tmp_path / "missing")]):
        assert cli.main([*args, "mcp"]) == 1
        assert "--root" in capsys.readouterr().err
    monkeypatch.setitem(sys.modules, "mcp.server", None)
    assert cli.main(["--root", str(tmp_path), "mcp"]) == 1
    assert "pitstop-queue[mcp]" in capsys.readouterr().err
    assert cli.main(["init"]) == 0


@pytest.mark.parametrize("phase", ["idle", "error", "complete", "prepared", "clear_sent", "resume_pending"])
def test_quiet_during_handoffs_and_inactive_phases(tmp_path, run, phase):
    from pitstop.mcp_queue import snapshot

    run.update(phase=phase, owner={"pane": "%1"})
    state.write(tmp_path, run)
    assert "task" not in snapshot(tmp_path, True)
    if phase == "prepared":
        del run["owner"]
        state.write(tmp_path, run)
        assert snapshot(tmp_path, True)["task"]["title"] == "Reconcile"


def test_reject_large_or_malformed_data(tmp_path, run):
    from pitstop.mcp_queue import snapshot

    run["tasks"][0]["prompt"] = "🌲" * 3000
    state.write(tmp_path, run)
    assert snapshot(tmp_path, False)["total"] == 2
    with pytest.raises(ValueError):
        snapshot(tmp_path, True)
    for invalid in ({"schema_version": 99}, {"phase": "PRIVATE"}, {"tasks": [{"status": "PRIVATE"}]}):
        state.atomic_write(state.run_path(tmp_path), {**run, **invalid})
        with pytest.raises(ValueError):
            snapshot(tmp_path, False)
    with state.run_path(tmp_path).open("wb") as f:
        f.truncate(8_000_001)
    with pytest.raises(ValueError):
        snapshot(tmp_path, False)


def test_no_symlinks_or_pipes(tmp_path, run):
    from pitstop.mcp_queue import snapshot

    project = tmp_path / "nested"
    project.mkdir()
    folder = state.state_dir(project)
    folder.symlink_to(state.state_dir(tmp_path), target_is_directory=True)
    with pytest.raises(OSError):
        snapshot(project, True)
    folder.unlink()
    folder.mkdir()
    path = state.run_path(project)
    path.symlink_to(state.run_path(tmp_path))
    with pytest.raises(OSError):
        snapshot(project, True)
    path.unlink()
    os.mkfifo(path)
    with pytest.raises(ValueError):
        snapshot(project, True)


@pytest.mark.parametrize("include", [False, True])
def test_real_stdio_queue(tmp_path, run, include):
    pytest.importorskip("mcp.server", minversion=None)
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    async def exercise():
        args = ["-m", "pitstop", "--root", str(tmp_path), "mcp"]
        if include:
            args.append("--include-brief")
        params = StdioServerParameters(command=sys.executable, args=args)
        original = state.run_path(tmp_path).read_bytes()
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert set(tools) == ({"pitstop_status", "pitstop_brief"} if include else {"pitstop_status"})
            for name, tool in tools.items():
                assert tool.annotations.read_only_hint
                assert not tool.annotations.open_world_hint
                assert not tool.input_schema.get("properties")
                result = await client.call_tool(name, {})
                assert not result.is_error
                assert "PRIVATE" not in str(result)
                data = result.structured_content
                assert data["counts"]["active"] == 1
                if name == "pitstop_brief":
                    assert data["task"] == {"title": "Reconcile", "prompt": "Compare quotes."}
                else:
                    assert "Reconcile" not in str(result)
            assert state.run_path(tmp_path).read_bytes() == original
            assert list(state.state_dir(tmp_path).iterdir()) == [state.run_path(tmp_path)]
            run.update(phase="prepared", owner={})
            state.write(tmp_path, run)
            current = await client.call_tool(name, {})
            assert current.structured_content["hold"] and "task" not in current.structured_content
            state.run_path(tmp_path).unlink()
            error = await client.call_tool(name, {})
            assert error.is_error and str(tmp_path) not in str(error)

    asyncio.run(asyncio.wait_for(exercise(), 30))

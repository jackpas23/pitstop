"""Run the standalone skill against a real Pitstop CLI, away from user sessions."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pitstop import chat, focus, machine, queue, state

SCRIPT = Path(__file__).resolve().parents[1] / "skills/pitstop-brief/scripts/brief.py"


@pytest.fixture(autouse=True)
def isolated_cli(monkeypatch, tmp_path):
    monkeypatch.setenv("PITSTOP_STATE_HOME", str(tmp_path / "local"))
    monkeypatch.setenv("PATH", str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])


def run(root, *args, success=True):
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *args], cwd=root, capture_output=True, text=True, timeout=15
    )
    if success:
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    assert result.returncode != 0
    assert not result.stdout
    assert "Traceback" not in result.stderr
    return result.stderr


def test_only_the_current_task_and_shared_rules(tmp_path):
    work = queue.new_run(briefing="Round to cents", project=str(tmp_path))
    queue.add(work, queue.new_task("Receipt", "Add tax", metadata={"amount": 10}))
    queue.add(work, queue.new_task("Confidential", "Future task"))
    queue.start(work)
    work["phase"] = machine.RUNNING
    state.write(tmp_path, work)
    before = state.run_path(tmp_path).read_bytes()
    brief = run(tmp_path)
    assert brief["briefing"] == work["briefing"]
    assert brief["task"]["metadata"] == {"amount": 10}
    assert brief["task"]["prompt"] == "Add tax"
    assert "Confidential" not in json.dumps(brief)
    assert state.run_path(tmp_path).read_bytes() == before


@pytest.mark.parametrize("phase", [machine.PREPARED, machine.CLEAR_SENT, machine.RESUME_PENDING])
def test_waiting_hides_even_shared_instructions(tmp_path, phase):
    work = queue.new_run(briefing="Shared private rule", project=str(tmp_path))
    queue.add(work, queue.new_task("Confidential", "Future task"))
    work.update(phase=phase, owner={"pane": "%1"})
    state.write(tmp_path, work)
    assert run(tmp_path) == {"phase": phase, "hold": True}


def test_interrupted_focus_shows_latest_evidence_and_correction_only(tmp_path):
    with focus.session(tmp_path, "Reconcile expenses", None, 50000, 5, None) as (key, _):
        assert run(tmp_path, "--focus", key) == {"id": key, "status": "starting"}
    path = chat.state_home() / "focus" / key / "task.json"
    saved = json.loads(path.read_text())
    saved.update(
        steps=[
            {"step": 1, "result": "Obsolete total", "next": "Check exclusions"},
            {"step": 2, "result": "Excluded refund", "next": "Compare ledger"},
        ],
        facts={"currency": "EUR"},
        note="Use Q2",
        activity={"Read": 2},
    )
    state.atomic_write(path, saved)
    before = path.read_bytes()
    brief = run(tmp_path, "--focus", key)
    assert brief["status"] == "paused"
    assert brief["goal"] == "Reconcile expenses"
    assert brief["note"] == "Use Q2"
    assert brief["activity"] == {"Read": 2}
    assert brief["facts"] == {"currency": "EUR"}
    assert brief["latest"] == saved["steps"][-1]
    assert "Obsolete total" not in json.dumps(brief)
    assert "project" not in brief and "launch" not in brief
    run(tmp_path.parent, "--focus", key, success=False)
    assert path.read_bytes() == before


def test_unavailable_or_oversized_queue_never_prints_a_partial_task(tmp_path):
    run(tmp_path, success=False)
    work = queue.new_run(briefing="", project=str(tmp_path))
    queue.add(work, queue.new_task("Private", "€" * 5000))
    queue.start(work)
    work["phase"] = machine.RUNNING
    state.write(tmp_path, work)
    assert "too large" in run(tmp_path, success=False)

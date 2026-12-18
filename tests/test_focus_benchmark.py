"""The live check must reject wrong answers and repeated or unexpected operations."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from benchmarks.focus import GOAL, inputs, verify


@pytest.fixture
def sample(tmp_path):
    manifest = inputs()
    events = []
    path = tmp_path / "live.jsonl"
    for name, content in manifest.items():
        (tmp_path / name).write_text(content)
        read = {"name": "Read", "type": "tool_use", "input": {"file_path": name}}
        events.append({"type": "assistant", "sessionId": "live", "message": {"content": [read]}})
    events.insert(
        1,
        {
            "sessionId": "live",
            "type": "system",
            "subtype": "compact_boundary",
            "compactMetadata": {"trigger": "auto", "durationMs": 1800},
        },
    )
    path.write_text("".join(json.dumps(e) + "\n" for e in events))
    steps = [
        dict(step=i + 1, session_id="live", result=r)
        for i, r in enumerate(["Reference RT-384", "Adjusted to CAD 620.", "Total CAD 670.00"])
    ]
    task = dict(
        goal=GOAL,
        steps=steps,
        project=str(tmp_path),
        status="complete",
        facts={"reference": "RT-384"},
        compactions=1,
        refreshes=0,
    )
    return task, path


def test_exact_aggregate_proof(sample):
    task, path = sample
    assert verify(task, [path]) == {
        "steps": 3,
        "sessions": 1,
        "read_calls": 3,
        "repeated_reads": 0,
        "auto_compactions_ms": [1800],
        "total_cad": 670,
        "reference": "RT-384",
    }


@pytest.mark.parametrize("wrong", ["CAD 6700", "CAD 670.12", "USD 670", "CAD 680"])
def test_wrong_total_or_currency_fails(sample, wrong):
    task, path = sample
    task["steps"][-1]["result"] = wrong
    with pytest.raises(ValueError):
        verify(task, [path])


@pytest.mark.parametrize(
    "problem", ["extra", "duplicate", "altered", "out-of-order", "other", "wrong session", "wrong count"]
)
def test_missing_or_unexpected_work_fails(sample, problem):
    task, path = sample
    events = [json.loads(r) for r in path.read_text().splitlines()]
    if problem == "extra":
        events[0]["message"]["content"][0]["name"] = "Write"
    elif problem == "duplicate":
        events.append(events[-1])
    elif problem == "out-of-order":
        events.reverse()
    elif problem == "other":
        events[0]["sessionId"] = "different"
    elif problem == "wrong session":
        task["steps"][1]["session_id"] = "unrelated"
    elif problem == "wrong count":
        task["compactions"] = 0
    else:
        (path.parent / "invoice.txt").write_text("Modified")
    path.write_text("".join(json.dumps(e) + "\n" for e in events))
    with pytest.raises(ValueError):
        verify(task, [path])


def test_fixture_refuses_to_overwrite_existing_files(tmp_path):
    out = tmp_path / "fixture"
    script = Path(__file__).resolve().parents[1] / "benchmarks" / "focus.py"
    prepare = [sys.executable, str(script), "prepare", str(out)]
    assert "pitstop focus" in subprocess.check_output(prepare, text=True)
    assert {p.name: p.read_text() for p in out.iterdir()} == inputs()
    (out / "invoice.txt").write_text("Mine")
    assert subprocess.run(prepare, capture_output=True).returncode != 0
    assert (out / "invoice.txt").read_text() == "Mine"


@pytest.mark.parametrize("gap", [634, 1098, -5, None])
def test_refresh_timing_measures_final_report_through_next_request_or_omits_unreliable_samples(sample, gap):
    task, path = sample
    events = [json.loads(line) for line in path.read_text().splitlines()]
    task["refreshes"] = 1
    task["steps"][-1]["session_id"] = "fresh"
    last = events.pop()
    last["sessionId"] = "fresh"
    events.append(
        {
            "sessionId": "live",
            "type": "assistant",
            "timestamp": "2026-12-18T00:01:01.000Z",
            "message": {"content": [{"type": "text", "text": 'Saved.\nPITSTOP {"step":2}'}]},
        }
    )
    path.write_text("".join(json.dumps(e) + "\n" for e in events))
    other = path.with_name("fresh.jsonl")
    start = {"type": "api-request", "sessionId": "fresh"}
    if gap is not None:
        start["timestamp"] = f"2026-12-18T00:01:{1 + gap / 1000:06.3f}Z"
    later = dict(start, timestamp="2026-12-18T00:01:12.200Z")
    other.write_text("".join(json.dumps(e) + "\n" for e in [start, last, later]))
    result = verify(task, [other, path])
    if gap is None or gap < 0:
        assert "refresh_to_request_ms" not in result
    else:
        assert result["refresh_to_request_ms"] == [gap]
    assert result["auto_compactions_ms"] == [1800]

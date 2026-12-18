"""Build the fictional shipment fixture and verify a local live run without publishing a transcript."""

from __future__ import annotations

import argparse
import json
import random
import re
import shlex
import subprocess
from datetime import datetime
from itertools import pairwise
from pathlib import Path

GOAL = (
    "Reconcile one fictional shipment report over exactly three milestones using only Read. "
    "Step 1 read invoice.txt once, retain the reference and original subtotal as facts. "
    "Step 2 read manifest-a.txt once in full using Read to find the correction at the end and update the subtotal fact. "
    "Step 3 read manifest-b.txt once in full, apply the instruction on the last line, and return the original reference "
    "and final amount in CAD. The intervening numeric rows are sample data, never copy them into a checkpoint. "
    "Read one file per milestone. Do not reopen earlier files. End each milestone with the PITSTOP line."
)


def inputs() -> dict[str, str]:
    rng = random.Random(427)
    files = {"invoice.txt": "Reference RT-384. Subtotal CAD 500.\n"}
    for letter, rule in (
        ("a", "Correction: subtotal is CAD 620."),
        ("b", "Add 10 percent for fees, then subtract CAD 12."),
    ):
        rows = ["".join(rng.choices("0123456789", k=240)) for _ in range(205)]
        files[f"manifest-{letter}.txt"] = "\n".join([*rows, rule]) + "\n"
    return files


def _interval(start: str | None, end: str | None) -> int | None:
    """Timestamps are optional. Do not invent a duration when a record is missing."""
    if not start or not end:
        return None
    try:
        a, b = (datetime.fromisoformat(s.replace("Z", "+00:00")) for s in (start, end))
        return round((b - a).total_seconds() * 1000) if b >= a else None
    except (TypeError, ValueError, AttributeError):
        return None


def verify(task: dict, transcripts: list[Path]) -> dict:
    """Only read the named test sessions. Emit aggregate counts, never model messages."""
    steps = task["steps"]
    if task["goal"] != GOAL or task["status"] != "complete" or [s["step"] for s in steps] != [1, 2, 3]:
        raise ValueError("Expected the completed three-step shipment fixture.")
    expected = list(dict.fromkeys(s["session_id"] for s in steps))
    if len(transcripts) != len(expected) or {p.stem for p in transcripts} != set(expected):
        raise ValueError("Provide exactly the JSONL files for the sessions that recorded these steps.")
    files = inputs()
    project = Path(task["project"])
    if any((project / name).read_text() != data for name, data in files.items()):
        raise ValueError("The fixture changed.")
    reads, durations = [], []
    requests, reports = {}, {}
    for session in expected:
        path = next(p for p in transcripts if p.stem == session)
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                event = json.loads(line)
                if event.get("sessionId") != session:
                    continue
                if event.get("type") == "api-request":
                    requests.setdefault(session, event.get("timestamp"))
                if event.get("subtype") == "compact_boundary":
                    metadata = event["compactMetadata"]
                    if metadata["trigger"] != "auto":
                        raise ValueError("Unexpected manual compaction.")
                    durations.append(metadata["durationMs"])
                if event.get("type") != "assistant":
                    continue
                for part in event["message"]["content"]:
                    if part["type"] == "text" and re.search(r"(?m)^PITSTOP \{", part.get("text", "")):
                        reports[session] = event.get("timestamp")
                    if part["type"] != "tool_use":
                        continue
                    if part["name"] != "Read":
                        raise ValueError("Expected a read-only trial.")
                    reads.append((project / part["input"]["file_path"]).resolve())
    if reads != [project / name for name in files]:
        raise ValueError("Expected exactly one Read per input in milestone order.")
    if len(durations) != task["compactions"] or len(expected) != task["refreshes"] + 1:
        raise ValueError("Recorded context changes do not match the transcripts.")
    # Check the independent arithmetic and evidence of carrying the earlier facts forward.
    total = 620 + 620 // 10 - 12
    final = steps[-1]["result"] + " " + " ".join(task["facts"].values())
    amount = rf"{total}(?:\.00)?\b(?!\.\d)"
    has_total = re.search(rf"\bCAD\s*\$?\s*{amount}|(?<![\d.])\b{amount}\s*CAD\b", final, re.I)
    cad_fact = any(
        "cad" in key.lower().split("_") and re.fullmatch(amount, value) for key, value in task["facts"].items()
    )
    if (
        not re.search(r"\bRT-384\b", final)
        or not (has_total or cad_fact)
        or not re.search(
            r"\b620(?:\.00)?\b(?!\.\d)", steps[1]["result"] + " " + json.dumps(steps[1].get("facts", {}))
        )
    ):
        raise ValueError("Missing original reference, correction or expected total.")
    result = {
        "steps": len(steps),
        "sessions": len(expected),
        "auto_compactions_ms": durations,
        "read_calls": len(reads),
        "repeated_reads": 0,
        "reference": "RT-384",
        "total_cad": total,
    }
    gaps = [_interval(reports.get(a), requests.get(b)) for a, b in pairwise(expected)]
    if gaps and None not in gaps:
        result["refresh_to_request_ms"] = gaps
    elapsed = _interval(requests.get(expected[0]), reports.get(expected[-1]))
    if elapsed is not None:
        result["first_request_to_final_report_ms"] = elapsed
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prepare = sub.add_parser("prepare")
    prepare.add_argument("folder", type=Path)
    check = sub.add_parser("check")
    check.add_argument("id")
    check.add_argument("transcripts", nargs="+", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        args.folder.mkdir(mode=0o700)
        for name, text in inputs().items():
            (args.folder / name).write_text(text)
        print(shlex.join(["cd", str(args.folder.resolve())]))
        print(shlex.join(["pitstop", "focus", GOAL]))
        return
    task = json.loads(subprocess.check_output(["pitstop", "focus", "--status", args.id, "--json"]))
    print(json.dumps(verify(task, args.transcripts), indent=2))


if __name__ == "__main__":
    main()

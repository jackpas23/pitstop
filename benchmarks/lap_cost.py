#!/usr/bin/env python3
"""Measure what a pitstop boundary costs locally, with no model in the loop.

This measures the part pitstop is responsible for: settling a task, advancing
the cursor, writing the run file, building the next brief. It deliberately does
not measure the agent, the terminal, or `/clear` itself, because those are not
pitstop's to claim.

The number this prints is the honest answer to "what does the queue machinery
add per task". Compare it against the compaction pause you actually observe in
your own sessions; see docs/benchmark.md for how to capture that.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pitstop import machine, queue, state


def run(tasks: int, trials: int) -> list[float]:
    timings: list[float] = []
    for _ in range(trials):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = queue.new_run(briefing="Standing instructions for every task.")
            for index in range(tasks):
                queue.add(payload, queue.new_task(f"task {index}", f"Do the work for item {index}." * 8))
            payload["phase"] = machine.RUNNING
            queue.start(payload)
            state.write(root, payload)

            started = time.perf_counter()
            for _ in range(tasks):
                with state.transaction(root) as live:
                    current = queue.current(live)
                    if current is None:
                        break
                    queue.settle(live, current["id"], queue.DONE, "done")
                    machine.prepare(live)
                    queue.brief(live)  # what the next context will read
                    queue.start(live)
            timings.append((time.perf_counter() - started) / tasks)
    return timings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", type=int, default=40)
    parser.add_argument("--trials", type=int, default=20)
    args = parser.parse_args()

    timings = run(args.tasks, args.trials)
    per_task_ms = [value * 1000 for value in timings]
    print(f"queue: {args.tasks} tasks x {args.trials} trials")
    print(f"  median   {statistics.median(per_task_ms):.3f} ms per boundary")
    print(f"  mean     {statistics.mean(per_task_ms):.3f} ms")
    print(f"  slowest  {max(per_task_ms):.3f} ms")
    print(f"  total for {args.tasks} boundaries: {statistics.median(per_task_ms) * args.tasks:.1f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

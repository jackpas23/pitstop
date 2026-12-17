from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pitstop import queue, state


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def run(root: Path) -> dict:
    payload = queue.new_run(briefing="Never commit.", project=str(root))
    state.write(root, payload)
    return payload


def seed(root: Path, count: int, **kwargs) -> dict:
    payload = queue.new_run(project=str(root), **kwargs)
    for index in range(count):
        queue.add(payload, queue.new_task(f"task {index}", f"do thing {index}"))
    state.write(root, payload)
    return payload

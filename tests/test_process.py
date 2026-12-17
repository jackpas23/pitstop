"""Process facts on both platforms, and the agreement between the two readers.

The `ps` path only runs on macOS in production, but it runs here on Linux too,
where its answers can be checked against `/proc`. That is the point: the macOS
code path is exercised on every Linux CI job rather than only on the one macOS
job that could skip without anyone noticing.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from pitstop import process
from pitstop.process import ProcessError, ProcessInfo


def info(**overrides) -> ProcessInfo:
    base = {"pid": 1, "ppid": 1, "pgid": 7, "tpgid": 7, "state": "S", "start": "1", "comm": "sh"}
    return ProcessInfo(**{**base, **overrides})


def test_a_running_process_is_alive() -> None:
    assert info(state="S").alive
    assert info(state="R").alive


def test_stopped_and_dead_states_are_not_alive() -> None:
    for state in ("T", "t", "Z", "X"):
        assert not info(state=state).alive, state


def test_bsd_state_flags_are_read_from_the_first_letter_only() -> None:
    """macOS reports states like "S+" and "Ss"; only the first letter is the state."""
    assert info(state="S+").alive
    assert info(state="Ss").alive
    assert not info(state="T+").alive


def test_foreground_requires_the_group_to_own_the_terminal() -> None:
    assert info(pgid=7, tpgid=7).foreground
    assert not info(pgid=7, tpgid=9).foreground


def test_no_controlling_terminal_is_not_foreground() -> None:
    assert not info(pgid=0, tpgid=0).foreground
    assert not info(pgid=7, tpgid=-1).foreground


def test_reading_this_process_works_on_whatever_platform_this_is() -> None:
    me = process.read(os.getpid())
    assert me.pid == os.getpid()
    assert me.ppid == os.getppid()
    assert me.alive
    assert me.start


@pytest.mark.skipif(not process.PROC_AVAILABLE, reason="no /proc on this platform")
def test_both_readers_agree_about_the_same_process() -> None:
    """The macOS reader, verified on Linux against the one it replaces."""
    pid = os.getpid()
    from_proc = process._read_proc(pid)
    from_ps = process._read_ps(pid)
    assert from_proc.ppid == from_ps.ppid
    assert from_proc.pgid == from_ps.pgid
    assert from_proc.tpgid == from_ps.tpgid
    assert from_proc.comm == from_ps.comm
    assert from_proc.alive == from_ps.alive


@pytest.mark.skipif(not process.PROC_AVAILABLE, reason="no /proc on this platform")
def test_proc_parsing_survives_a_process_named_with_brackets(tmp_path, monkeypatch) -> None:
    """`(my (weird) name)` breaks every parser that splits on whitespace."""
    fields = " ".join(["S", "1", "42", "42", "0", "42"] + ["0"] * 13 + ["7777"] + ["0"] * 30)
    stat = tmp_path / "stat"
    stat.write_text(f"123 (my (weird) name) {fields}")

    class FakePath:
        def __init__(self, _):
            pass

        def read_text(self, encoding="utf-8"):
            return stat.read_text()

    monkeypatch.setattr(process, "Path", FakePath)
    parsed = process._read_proc(123)
    assert parsed.comm == "my (weird) name"
    assert parsed.start == "7777"
    assert parsed.pgid == 42


def test_a_missing_process_raises_rather_than_returning_nothing() -> None:
    with pytest.raises(ProcessError):
        process.read(0x7FFFFFFF)


def test_ps_reports_a_missing_process_clearly(monkeypatch) -> None:
    monkeypatch.setattr(
        process.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 1, "", ""),
    )
    with pytest.raises(ProcessError, match="no process"):
        process._read_ps(4242)


def test_ps_rejects_a_short_row(monkeypatch) -> None:
    monkeypatch.setattr(
        process.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, "1 2 3", ""),
    )
    with pytest.raises(ProcessError, match="unreadable row"):
        process._read_ps(4242)


def test_ps_handles_a_full_path_comm_and_a_five_word_date(monkeypatch) -> None:
    """macOS prints comm as a path and lstart as five words; both are handled."""
    row = "501 600 600 S+ /usr/local/bin/claude Thu Dec 17 10:04:11 2026"
    monkeypatch.setattr(
        process.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, row, ""),
    )
    parsed = process._read_ps(600)
    assert parsed.comm == "claude"
    assert parsed.start == "Thu Dec 17 10:04:11 2026"
    assert parsed.ppid == 501
    assert parsed.foreground
    assert parsed.alive


def test_ancestry_starts_at_the_process_and_reaches_a_root() -> None:
    chain = process.ancestry(os.getpid())
    assert chain[0].pid == os.getpid()
    assert len(chain) > 1


def test_ancestry_is_bounded_against_a_reader_that_lies(monkeypatch) -> None:
    """A bad ppid must not spin forever inside a hook."""
    monkeypatch.setattr(process, "read", lambda pid: info(pid=pid, ppid=pid + 1))
    assert len(process.ancestry(10, limit=5)) == 5


def test_proc_is_referenced_in_exactly_one_module() -> None:
    """A platform check belongs in one place, or it is wrong in several.

    /proc does not exist on macOS. The product learned that when CI first ran
    a macOS job, and then a test helper reintroduced it and broke macOS again.
    process.py is the one module allowed to know about /proc; everything else
    asks it. The tests are included, because the second failure came from a
    test.
    """
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    offenders = []
    for path in sorted((repo / "src").rglob("*.py")) + sorted((repo / "tests").rglob("*.py")):
        if path.name in {"process.py", "test_process.py"}:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "/proc" in line and not line.lstrip().startswith("#"):
                offenders.append(f"{path.relative_to(repo)}:{number}: {line.strip()}")
    assert not offenders, "only process.py may reference /proc:\n  " + "\n  ".join(offenders)

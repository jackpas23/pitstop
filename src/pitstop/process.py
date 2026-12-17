"""Reading process facts on Linux and macOS, which disagree about where they live.

pitstop needs five things about a process before it will type anything: who its
parent is, what it is called, whether it is alive, whether it holds the
foreground of its terminal, and whether it is still the same process it was a
minute ago.

Linux keeps all of that in `/proc/<pid>/stat`. macOS has no `/proc` at all, so
the same questions go to `ps`. Both readers return the same `ProcessInfo`, and
every caller is written against that rather than against either source.

Identity across time is the subtle one. Process ids are reused, so a pid alone
cannot say "the same process". Linux has start ticks since boot; macOS has a
start timestamp from `ps -o lstart`. Neither is comparable to the other and
neither needs to be: both are stable strings for one incarnation of one pid,
which is the entire requirement.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

PROC_AVAILABLE = Path("/proc/self/stat").exists()
PS_TIMEOUT = 2.0
#: Process states meaning "not able to accept input right now". Linux spells
#: stopped T and t and dead Z and X; BSD spells them T and Z. The union is
#: safe on both because no live-and-usable state uses those letters.
DEAD_STATES = frozenset({"T", "t", "Z", "X"})


class ProcessError(RuntimeError):
    """A process could not be read: gone, or not visible to this user."""


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    ppid: int
    pgid: int
    tpgid: int
    state: str
    start: str
    comm: str

    @property
    def alive(self) -> bool:
        return self.state[:1] not in DEAD_STATES

    @property
    def foreground(self) -> bool:
        """True when this process group owns its terminal, so input reaches it.

        A process whose terminal has no foreground group reports tpgid -1, and
        one with no controlling terminal reports 0. Neither can receive what we
        type, so both are false.
        """
        return self.pgid > 0 and self.pgid == self.tpgid


def _read_proc(pid: int) -> ProcessInfo:
    """Linux. Split on the last ') ' because a comm can itself contain ') '."""
    raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    comm, rest = raw[raw.index("(") + 1 :].rsplit(") ", 1)
    fields = rest.split()
    return ProcessInfo(
        pid=pid,
        ppid=int(fields[1]),
        pgid=int(fields[2]),
        tpgid=int(fields[5]),
        state=fields[0],
        start=fields[19],
        comm=comm,
    )


def _read_ps(pid: int) -> ProcessInfo:
    """macOS and any other POSIX without /proc.

    `lstart` is a five-word date, so it is read last and the rest are taken
    positionally from the front. `comm` can be a full path, so it is reduced to
    a basename to match what /proc reports.
    """
    completed = subprocess.run(
        ["ps", "-o", "ppid=,pgid=,tpgid=,state=,comm=,lstart=", "-p", str(pid)],
        capture_output=True,
        text=True,
        timeout=PS_TIMEOUT,
        check=False,
    )
    line = completed.stdout.strip()
    if completed.returncode != 0 or not line:
        raise ProcessError(f"ps reported no process {pid}")
    parts = line.split()
    if len(parts) < 10:
        raise ProcessError(f"ps gave an unreadable row for {pid}: {line!r}")
    ppid, pgid, tpgid, state = parts[0], parts[1], parts[2], parts[3]
    start = " ".join(parts[-5:])
    comm = " ".join(parts[4:-5])
    try:
        return ProcessInfo(
            pid=pid,
            ppid=int(ppid),
            pgid=int(pgid),
            tpgid=int(tpgid),
            state=state,
            start=start,
            comm=os.path.basename(comm),
        )
    except ValueError as error:
        raise ProcessError(f"ps gave unparseable numbers for {pid}: {line!r}") from error


def read(pid: int) -> ProcessInfo:
    """Facts about one process, from whichever source this platform has."""
    try:
        return _read_proc(pid) if PROC_AVAILABLE else _read_ps(pid)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
        raise ProcessError(f"could not read process {pid}: {error}") from error


def ancestry(pid: int, limit: int = 64) -> list[ProcessInfo]:
    """This process and its parents, nearest first, stopping at init.

    The seen-set is not paranoia about a cycle in a real process tree; it is
    insurance against a reader that returns a wrong ppid, which would otherwise
    spin here forever inside a hook.
    """
    chain: list[ProcessInfo] = []
    seen: set[int] = set()
    current = pid
    while current > 1 and current not in seen and len(chain) < limit:
        seen.add(current)
        info = read(current)
        chain.append(info)
        current = info.ppid
    return chain

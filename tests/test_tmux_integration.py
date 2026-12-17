"""The terminal module against a real tmux server, not the fake in test_terminal.

The fake encodes my belief about how tmux answers `capture-pane` and
`display-message`. These tests run a private tmux server with a shell that
prints the same prompt glyph the agent uses, and check the real byte stream.
Skipped wherever tmux is not installed, which keeps CI honest about what it
actually verified.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import pytest

from pitstop import terminal
from pitstop.terminal import Owner

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")
GLYPH = terminal.PROMPT_GLYPH

#: A unix socket path lives in `sockaddr_un.sun_path`, which is 104 bytes on
#: macOS and 108 on Linux. pytest's tmp_path under the macOS runner's
#: $TMPDIR is already past that on its own, so these sockets go somewhere
#: short instead. pitstop itself is unaffected: it takes the socket path from
#: $TMUX rather than choosing one.
SUN_PATH_LIMIT = 100


def _short_socket() -> str:
    """A socket path short enough for sun_path, wherever the tests are run."""
    for base in ("/tmp", tempfile.gettempdir()):
        if not Path(base).is_dir():
            continue
        candidate = Path(tempfile.mkdtemp(prefix="ps-", dir=base)) / f"s{uuid.uuid4().hex[:6]}"
        if len(str(candidate)) <= SUN_PATH_LIMIT:
            return str(candidate)
    pytest.skip("no temp directory short enough for a unix socket path")


@pytest.fixture
def server():
    """A private tmux server running a shell with an agent-shaped prompt."""
    socket = _short_socket()
    subprocess.run(
        ["tmux", "-S", socket, "new-session", "-d", "-x", "120", "-y", "40", "-s", "t", "sh"],
        check=True,
        timeout=10,
    )
    try:
        pane = subprocess.check_output(
            ["tmux", "-S", socket, "display-message", "-p", "-t", "t", "#{pane_id}"], text=True, timeout=5
        ).strip()
        pane_pid = int(
            subprocess.check_output(
                ["tmux", "-S", socket, "display-message", "-p", "-t", pane, "#{pane_pid}"], text=True, timeout=5
            ).strip()
        )
        owner = Owner(
            socket=socket,
            pane=pane,
            pane_pid=pane_pid,
            pane_start=terminal.capture_identity(pane_pid).start_ticks,
            cli_pid=pane_pid,
            cli_start=terminal.capture_identity(pane_pid).start_ticks,
        )
        # A prompt that looks like an agent's, and a clear screen to read it on.
        terminal.tmux(owner, "send-keys", "-t", pane, "-l", f"PS1='{GLYPH} '; clear")
        terminal.tmux(owner, "send-keys", "-t", pane, "Enter")
        _settle(owner, "")
        yield owner
    finally:
        subprocess.run(["tmux", "-S", socket, "kill-server"], capture_output=True, timeout=10)
        shutil.rmtree(Path(socket).parent, ignore_errors=True)


def _settle(owner: Owner, expected: str, limit: float = 5.0) -> str | None:
    deadline = time.monotonic() + limit
    seen = None
    while time.monotonic() < deadline:
        seen = terminal.prompt_text(owner)
        if seen == expected:
            return seen
        time.sleep(0.05)
    return seen


def test_a_real_empty_prompt_reads_as_idle(server: Owner) -> None:
    assert terminal.is_idle(server)
    assert terminal.prompt_text(server) == ""


def test_real_typed_text_is_read_back_exactly(server: Owner) -> None:
    terminal.tmux(server, "send-keys", "-t", server.pane, "-l", "echo hello")
    assert _settle(server, "echo hello") == "echo hello"
    assert not terminal.is_idle(server)


def test_send_submits_through_real_tmux(server: Owner) -> None:
    """The whole two-phase send, against tmux: type, confirm, Enter, command runs."""
    marker = f"pitstop-{uuid.uuid4().hex[:8]}"
    terminal.send(server, f"echo {marker}")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        pane = terminal.tmux(server, "capture-pane", "-p", "-t", server.pane)
        # The echoed command line and its output both contain the marker, so a
        # submitted command shows it twice and an unsubmitted one shows it once.
        if pane.count(marker) >= 2:
            return
        time.sleep(0.05)
    pytest.fail(f"command never ran; pane was:\n{pane}")


def test_send_refuses_a_real_prompt_that_already_has_text(server: Owner) -> None:
    terminal.tmux(server, "send-keys", "-t", server.pane, "-l", "leftover")
    _settle(server, "leftover")
    with pytest.raises(terminal.TerminalError, match="idle prompt"):
        terminal.send(server, "echo nope")
    assert terminal.prompt_text(server) == "leftover"


def test_real_copy_mode_reads_as_not_ready(server: Owner) -> None:
    terminal.tmux(server, "copy-mode", "-t", server.pane)
    try:
        assert terminal.prompt_text(server) is None
        assert not terminal.is_idle(server)
    finally:
        terminal.tmux(server, "send-keys", "-t", server.pane, "-X", "cancel")


def test_a_dead_server_reads_as_not_ready_rather_than_raising(server: Owner) -> None:
    subprocess.run(["tmux", "-S", server.socket, "kill-server"], capture_output=True, timeout=10)
    assert terminal.prompt_text(server) is None
    assert not terminal.is_live(server)


def test_is_live_sees_a_replaced_pane_process(server: Owner) -> None:
    """Pid reuse is why start ticks are recorded; this is that check firing."""
    impostor = Owner(
        socket=server.socket,
        pane=server.pane,
        pane_pid=server.pane_pid,
        pane_start=server.pane_start + 1,  # same pid, different incarnation
        cli_pid=server.cli_pid,
        cli_start=server.cli_start,
    )
    assert terminal.is_live(server)
    assert not terminal.is_live(impostor)

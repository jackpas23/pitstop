"""Typing into a terminal is irreversible, so each proof gets its own test."""

from __future__ import annotations

import subprocess

import pytest

from pitstop import terminal
from pitstop.terminal import Owner, TerminalError

OWNER = Owner(socket="/tmp/s", pane="%3", pane_pid=100, pane_start="500", cli_pid=200, cli_start="600")
GLYPH = terminal.PROMPT_GLYPH


class FakeTmux:
    """Answers display-message and capture-pane the way tmux would."""

    def __init__(
        self, *, pane: str, cursor: int, mode: str = "0", pane_pid: int = 100, column: int | None = None
    ) -> None:
        self.pane, self.cursor, self.mode, self.pane_pid = pane, cursor, mode, pane_pid
        # Default the cursor to the end of the typed text, which is where a
        # terminal puts it. Tests that care about a hint set it explicitly.
        self.column = column
        self.keys: list[list[str]] = []

    def __call__(self, owner, *args: str) -> str:
        if args[0] == "display-message":
            field = args[-1]
            if field == "#{pane_pid}":
                return f"{self.pane_pid}\n"
            if field == "#{cursor_x}":
                return f"{self._column()}\n"
            return f"{self.cursor}|{self.mode}\n"
        if args[0] == "capture-pane":
            return self.pane
        if args[0] == "send-keys":
            self.keys.append(list(args))
            if args[-2] == "-l":
                self.cursor = 0
                self.pane = f"{GLYPH} {args[-1]}"
                self.column = None
            return ""
        raise AssertionError(f"unexpected tmux call {args}")

    def _column(self) -> int:
        """Where a real terminal would leave the cursor for this pane."""
        if self.column is not None:
            return self.column
        lines = self.pane.splitlines() or [""]
        row = lines[self.cursor] if 0 <= self.cursor < len(lines) else ""
        return len(row.rstrip()) if GLYPH in row else 0


def _info(pid: int, comm: str):
    """One ancestry entry, for the ownership tests."""
    from pitstop.process import ProcessInfo

    return ProcessInfo(pid=pid, ppid=1, pgid=pid, tpgid=pid, state="S", start="1", comm=comm)


def install(monkeypatch: pytest.MonkeyPatch, fake: FakeTmux, *, live: bool = True) -> FakeTmux:
    monkeypatch.setattr(terminal, "tmux", fake)
    monkeypatch.setattr(terminal, "is_live", lambda owner: live)
    return fake


def test_an_empty_prompt_reads_as_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeTmux(pane=f"{GLYPH} ", cursor=0))
    assert terminal.prompt_text(OWNER) == ""
    assert terminal.is_idle(OWNER)


def test_typed_text_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeTmux(pane=f"{GLYPH} hello there", cursor=0))
    assert terminal.prompt_text(OWNER) == "hello there"
    assert not terminal.is_idle(OWNER)


def test_a_busy_agent_is_never_idle(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeTmux(pane=f"working... (esc to interrupt)\n{GLYPH} ", cursor=1))
    assert terminal.prompt_text(OWNER) is None
    assert not terminal.is_idle(OWNER)


def test_copy_mode_is_never_idle(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeTmux(pane=f"{GLYPH} ", cursor=0, mode="1"))
    assert terminal.prompt_text(OWNER) is None


def test_a_cursor_past_the_pane_is_never_idle(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeTmux(pane=f"{GLYPH} ", cursor=99))
    assert terminal.prompt_text(OWNER) is None


def test_a_row_that_is_not_a_prompt_is_never_idle(monkeypatch: pytest.MonkeyPatch) -> None:
    install(monkeypatch, FakeTmux(pane="just some output", cursor=0))
    assert terminal.prompt_text(OWNER) is None


def test_a_tmux_failure_reads_as_not_ready_rather_than_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(owner, *args):
        raise subprocess.SubprocessError("no server")

    monkeypatch.setattr(terminal, "tmux", broken)
    assert terminal.prompt_text(OWNER) is None
    assert not terminal.is_idle(OWNER)


def test_send_types_then_confirms_then_presses_enter(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = install(monkeypatch, FakeTmux(pane=f"{GLYPH} ", cursor=0))
    terminal.send(OWNER, "/clear")
    typed = [call for call in fake.keys if "-l" in call]
    entered = [call for call in fake.keys if call[-1] == "Enter"]
    assert typed[0][-1] == "/clear"
    assert len(entered) == 1
    assert fake.keys.index(typed[0]) < fake.keys.index(entered[0])


def test_send_refuses_a_busy_pane_without_typing(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = install(monkeypatch, FakeTmux(pane="thinking (esc to interrupt)", cursor=0))
    with pytest.raises(TerminalError, match="idle prompt"):
        terminal.send(OWNER, "/clear")
    assert fake.keys == []


def test_send_refuses_a_dead_session_without_typing(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = install(monkeypatch, FakeTmux(pane=f"{GLYPH} ", cursor=0), live=False)
    with pytest.raises(TerminalError, match="gone"):
        terminal.send(OWNER, "/clear")
    assert fake.keys == []


def test_enter_is_never_sent_when_the_text_does_not_render(monkeypatch: pytest.MonkeyPatch) -> None:
    """The invariant that matters: a half-typed line is left editable, not submitted."""

    class Stubborn(FakeTmux):
        def __call__(self, owner, *args):
            if args[0] == "send-keys" and args[-2] == "-l":
                self.keys.append(list(args))
                return ""  # never updates the pane
            return super().__call__(owner, *args)

    fake = install(monkeypatch, Stubborn(pane=f"{GLYPH} ", cursor=0))
    monkeypatch.setattr(terminal, "RENDER_TIMEOUT", 0.05)
    with pytest.raises(TerminalError, match="did not render"):
        terminal.send(OWNER, "/clear")
    assert [call for call in fake.keys if call[-1] == "Enter"] == []


def test_the_default_agent_names_cover_the_common_clis() -> None:
    assert "claude" in terminal.agent_names()
    assert "codex" in terminal.agent_names()


def test_agent_names_can_be_overridden(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PITSTOP_AGENT_NAMES", "mycli, other ")
    assert terminal.agent_names() == ("mycli", "other")


def test_discover_refuses_outside_tmux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    with pytest.raises(TerminalError, match="not in one"):
        terminal.discover_owner()


def test_discover_refuses_a_malformed_pane_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TMUX", "/tmp/sock,123,0")
    monkeypatch.setenv("TMUX_PANE", "not-a-pane")
    with pytest.raises(TerminalError, match="not in one"):
        terminal.discover_owner()


def test_discover_refuses_a_pane_that_is_not_an_ancestor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TMUX", "/tmp/sock,123,0")
    monkeypatch.setenv("TMUX_PANE", "%7")
    monkeypatch.setattr(terminal, "tmux", lambda owner, *args: "999999\n")
    monkeypatch.setattr(terminal, "ancestry", lambda pid: [_info(pid, "claude")])
    with pytest.raises(TerminalError, match="not an ancestor"):
        terminal.discover_owner()


def test_discover_refuses_when_no_agent_is_in_the_ancestry(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    monkeypatch.setenv("TMUX", "/tmp/sock,123,0")
    monkeypatch.setenv("TMUX_PANE", "%7")
    monkeypatch.setattr(terminal, "tmux", lambda owner, *args: f"{os.getpid()}\n")
    monkeypatch.setattr(terminal, "ancestry", lambda pid: [_info(pid, "bash")])
    with pytest.raises(TerminalError, match="no agent CLI"):
        terminal.discover_owner()


def test_a_painted_hint_in_an_empty_box_is_not_typed_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """The bug a real Claude Code session found: pitstop never sent anything.

    An empty input box is painted with a greyed hint. Reading the row after the
    glyph saw that hint as input, so the prompt was never "empty" and no lap
    ever started. The cursor is what tells them apart: a hint does not move it.
    Column 2 and the hint text are the values a live session reported.
    """
    install(monkeypatch, FakeTmux(pane=f'{GLYPH}\xa0Try "how does <filepath> work?"', cursor=0, column=2))
    assert terminal.readiness(OWNER) == (True, terminal.READY)
    assert terminal.is_idle(OWNER)
    assert terminal.prompt_text(OWNER) == ""


def test_real_input_past_the_hint_column_is_typed_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """Same box, `hello` typed into it. The live session reported column 7."""
    install(monkeypatch, FakeTmux(pane=f"{GLYPH}\xa0hello", cursor=0, column=7))
    ready, reason = terminal.readiness(OWNER)
    assert not ready
    assert "hello" in reason
    assert not terminal.is_idle(OWNER)


def test_send_refuses_a_box_that_only_looks_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = install(monkeypatch, FakeTmux(pane=f"{GLYPH}\xa0half typed", cursor=0, column=13))
    with pytest.raises(TerminalError, match="idle prompt"):
        terminal.send(OWNER, "/clear")
    assert fake.keys == []


def test_typed_text_is_measured_from_the_prompt_prefix() -> None:
    assert terminal.typed_text(f"{GLYPH}\xa0hint text", 2) == ""
    assert terminal.typed_text(f"{GLYPH}\xa0abc", 5) == "abc"
    assert terminal.typed_text(f"{GLYPH} abc", 5) == "abc"
    assert terminal.typed_text("no glyph at all", 4) is None


def test_a_cursor_before_the_prefix_reads_as_empty() -> None:
    """Never negative-index into the row when the cursor sits on the glyph."""
    assert terminal.typed_text(f"{GLYPH}\xa0hint", 0) == ""
    assert terminal.typed_text(f"{GLYPH}\xa0hint", 1) == ""


def test_readiness_names_each_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every not-ready path says which check refused, so a stall is debuggable."""
    install(monkeypatch, FakeTmux(pane=f"{GLYPH} ", cursor=0, mode="1"))
    assert "copy mode" in terminal.readiness(OWNER)[1]

    install(monkeypatch, FakeTmux(pane=f"thinking (esc to interrupt)\n{GLYPH} ", cursor=1))
    assert "mid-turn" in terminal.readiness(OWNER)[1]

    install(monkeypatch, FakeTmux(pane=f"{GLYPH} ", cursor=99))
    assert "outside the captured pane" in terminal.readiness(OWNER)[1]

    install(monkeypatch, FakeTmux(pane="just output", cursor=0))
    assert "not on a prompt row" in terminal.readiness(OWNER)[1]


def test_prompt_text_returns_the_whole_line_not_an_abbreviated_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """Found by the end-to-end suite: a long continuation typed and never sent.

    The reason string abbreviates what is at the prompt to keep `status`
    readable. An earlier refactor had prompt_text parse that string back out,
    so any line over the abbreviation limit came back short, `send` never saw
    its own text render, Enter was never pressed, and the lap hung forever with
    the command sitting in the box.
    """
    long_line = "pitstop: next task 168cfd56. Run `pitstop brief` and do exactly what it says."
    assert len(long_line) > 40
    install(monkeypatch, FakeTmux(pane=f"{GLYPH} {long_line}", cursor=0))
    assert terminal.prompt_text(OWNER) == long_line


def test_send_presses_enter_for_a_line_longer_than_the_abbreviation(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same bug from the caller's side: the continuation must submit."""
    long_line = "pitstop: next task 168cfd56. Run `pitstop brief` and do exactly what it says."
    fake = install(monkeypatch, FakeTmux(pane=f"{GLYPH} ", cursor=0))
    terminal.send(OWNER, long_line)
    assert [call for call in fake.keys if call[-1] == "Enter"], "Enter was never sent"


def test_a_reason_string_stays_short_while_the_text_does_not(monkeypatch: pytest.MonkeyPatch) -> None:
    """Abbreviation belongs in the message for humans, never in the value."""
    long_line = "x" * 200
    install(monkeypatch, FakeTmux(pane=f"{GLYPH} {long_line}", cursor=0))
    ready, reason, typed = terminal.inspect(OWNER)
    assert not ready
    assert len(reason) < 120
    assert typed == long_line

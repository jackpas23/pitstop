"""Typing into a terminal is irreversible, so each proof gets its own test."""

from __future__ import annotations

import subprocess

import pytest

from pitstop import terminal
from pitstop.terminal import Owner, TerminalError

OWNER = Owner(socket="/tmp/s", pane="%3", pane_pid=100, pane_start=500, cli_pid=200, cli_start=600)
GLYPH = terminal.PROMPT_GLYPH


class FakeTmux:
    """Answers display-message and capture-pane the way tmux would."""

    def __init__(self, *, pane: str, cursor: int, mode: str = "0", pane_pid: int = 100) -> None:
        self.pane, self.cursor, self.mode, self.pane_pid = pane, cursor, mode, pane_pid
        self.keys: list[list[str]] = []

    def __call__(self, owner, *args: str) -> str:
        if args[0] == "display-message":
            field = args[-1]
            if field == "#{pane_pid}":
                return f"{self.pane_pid}\n"
            return f"{self.cursor}|{self.mode}\n"
        if args[0] == "capture-pane":
            return self.pane
        if args[0] == "send-keys":
            self.keys.append(list(args))
            if args[-2] == "-l":
                self.cursor = 0
                self.pane = f"{GLYPH} {args[-1]}"
            return ""
        raise AssertionError(f"unexpected tmux call {args}")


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
    monkeypatch.setattr(terminal, "_comm", lambda pid: "claude")
    with pytest.raises(TerminalError, match="not an ancestor"):
        terminal.discover_owner()


def test_discover_refuses_when_no_agent_is_in_the_ancestry(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    monkeypatch.setenv("TMUX", "/tmp/sock,123,0")
    monkeypatch.setenv("TMUX_PANE", "%7")
    monkeypatch.setattr(terminal, "tmux", lambda owner, *args: f"{os.getpid()}\n")
    monkeypatch.setattr(terminal, "_comm", lambda pid: "bash")
    with pytest.raises(TerminalError, match="no agent CLI"):
        terminal.discover_owner()


def test_stat_parsing_survives_a_process_named_with_brackets(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`(my (weird) name)` breaks every parser that splits on whitespace."""
    fields = " ".join(["S", "1", "42", "42", "0", "42"] + ["0"] * 13 + ["7777"] + ["0"] * 30)
    fake_stat = tmp_path / "stat"
    fake_stat.write_text(f"123 (my (weird) name) {fields}")

    class FakePath:
        def __init__(self, _):
            pass

        def read_text(self, encoding="utf-8"):
            return fake_stat.read_text()

    monkeypatch.setattr(terminal, "Path", FakePath)
    assert terminal._comm(123) == "my (weird) name"
    assert terminal.capture_identity(123).start_ticks == 7777

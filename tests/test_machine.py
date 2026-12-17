"""The lap. Every test here is a way the cycle could clear a context it should not."""

from __future__ import annotations

from pathlib import Path

import pytest

from pitstop import machine, queue, state
from pitstop.terminal import TerminalError

OWNER = {"socket": "/tmp/s", "pane": "%1", "pane_pid": 10, "pane_start": 11, "cli_pid": 12, "cli_start": 13}


class FakeTerminal:
    """Records what would have been typed, and can refuse like the real one."""

    def __init__(self, *, live: bool = True, idle: bool = True, fail: bool = False) -> None:
        self.live, self.idle, self.fail = live, idle, fail
        self.sent: list[str] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> FakeTerminal:
        monkeypatch.setattr(machine, "is_live", lambda owner: self.live)
        monkeypatch.setattr(
            machine,
            "readiness",
            lambda owner: (True, "ready") if self.idle else (False, "the pane shows a busy marker"),
        )
        monkeypatch.setattr(machine, "send", self._send)
        return self

    def _send(self, owner, text: str) -> None:
        if self.fail:
            raise TerminalError("pane not ready")
        self.sent.append(text)


def make_run(count: int = 3) -> dict:
    run = queue.new_run()
    for index in range(count):
        queue.add(run, queue.new_task(f"t{index}", f"prompt {index}"))
    run["owner"] = dict(OWNER)
    run["phase"] = machine.RUNNING
    queue.start(run)
    return run


def test_prepare_does_nothing_while_the_current_task_is_unsettled() -> None:
    run = make_run()
    assert machine.prepare(run) == machine.RUNNING
    assert run["cursor"] == 0


def test_prepare_advances_and_arms_a_clear_once_the_task_settles() -> None:
    run = make_run()
    machine.settle_current(run, queue.DONE)
    assert machine.prepare(run) == machine.PREPARED
    assert run["cursor"] == 1


def test_prepare_reports_complete_when_nothing_is_open() -> None:
    run = make_run(1)
    machine.settle_current(run, queue.DONE)
    assert machine.prepare(run) == machine.COMPLETE


def test_a_prepared_run_sends_exactly_one_clear(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal().install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    assert machine.act(run) == machine.CLEAR_SENT
    assert terminal.sent == ["/clear"]


def test_a_busy_pane_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    assert machine.act(run) == machine.PREPARED
    assert terminal.sent == []


def test_a_dead_session_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal(live=False).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    assert machine.act(run) == machine.PREPARED
    assert terminal.sent == []


def test_a_refused_send_keeps_the_phase_and_records_why(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTerminal(fail=True).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    assert machine.act(run) == machine.PREPARED
    assert "pane not ready" in run["last_terminal_error"]


def test_a_new_session_id_acknowledges_the_clear(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    run["phase"] = machine.CLEAR_SENT
    assert machine.act(run, session_id="fresh") == machine.RESUME_PENDING
    assert run["laps"] == 1
    assert terminal.sent == []


def test_the_same_session_id_is_not_an_acknowledgement(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    run["phase"] = machine.CLEAR_SENT
    run["session_id"] = "same"
    assert machine.act(run, session_id="same") == machine.CLEAR_SENT
    assert run["laps"] == 0


def test_resume_sends_a_pointer_and_never_the_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal().install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    run["phase"] = machine.RESUME_PENDING
    assert machine.act(run) == machine.RUNNING
    assert len(terminal.sent) == 1
    sent = terminal.sent[0]
    assert "pitstop brief" in sent
    assert run["tasks"][1]["id"] in sent
    assert "prompt 1" not in sent


def test_the_continuation_stays_one_short_line() -> None:
    run = make_run()
    assert len(machine.continuation(run)) < 120
    assert "\n" not in machine.continuation(run)


def test_resume_marks_the_next_task_active(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTerminal().install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    run["phase"] = machine.RESUME_PENDING
    machine.act(run)
    assert run["tasks"][1]["status"] == queue.ACTIVE


def test_every_transition_mints_a_new_generation() -> None:
    run = make_run()
    first = run["generation"]
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    assert run["generation"] != first


def test_terminal_phases_are_inert(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal().install(monkeypatch)
    for phase in (machine.IDLE, machine.COMPLETE, machine.ERROR):
        run = make_run()
        run["phase"] = phase
        assert machine.act(run, session_id="new") == phase
    assert terminal.sent == []


def test_a_run_with_no_owner_does_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal().install(monkeypatch)
    run = make_run()
    del run["owner"]
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    assert machine.act(run) == machine.PREPARED
    assert terminal.sent == []


def test_a_full_lap_runs_clear_then_resume(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal().install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    machine.act(run)
    machine.act(run, session_id="session-2")
    assert terminal.sent[0] == "/clear"
    assert "pitstop brief" in terminal.sent[1]
    assert run["phase"] == machine.RUNNING
    assert run["laps"] == 1


def test_three_laps_settle_every_task(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTerminal().install(monkeypatch)
    run = make_run(3)
    for lap in range(3):
        machine.settle_current(run, queue.DONE, f"lap {lap}")
        machine.prepare(run)
        machine.act(run)
        machine.act(run, session_id=f"session-{lap}")
    assert run["phase"] == machine.COMPLETE
    assert all(task["status"] == queue.DONE for task in run["tasks"])


def test_tick_persists_through_a_locked_transaction(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTerminal().install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    state.write(root, run)
    assert machine.tick(root) == machine.CLEAR_SENT
    assert state.read(root)["phase"] == machine.CLEAR_SENT


def test_reset_clears_the_error_and_rearms(monkeypatch: pytest.MonkeyPatch) -> None:
    run = make_run()
    run["phase"] = machine.ERROR
    run["last_terminal_error"] = "something"
    assert machine.reset(run) == machine.RUNNING
    assert "last_terminal_error" not in run


def test_history_is_bounded() -> None:
    run = make_run()
    for index in range(machine.HISTORY_LIMIT + 50):
        machine._record(run, "noise", str(index))
    assert len(run["history"]) == machine.HISTORY_LIMIT
    assert run["history"][-1]["detail"] == str(machine.HISTORY_LIMIT + 49)


def test_settling_with_no_current_task_is_refused() -> None:
    run = queue.new_run()
    with pytest.raises(queue.QueueError, match="no current task"):
        machine.settle_current(run, queue.DONE)


def test_a_busy_pane_records_why_it_could_not_act(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    machine.act(run)
    assert "busy marker" in run["waiting_reason"]
    assert run["waiting_since"] > 0


def test_a_successful_send_clears_the_waiting_note(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    machine.act(run)
    assert "waiting_reason" in run
    terminal.idle = True
    machine.act(run)
    assert "waiting_reason" not in run
    assert terminal.sent == ["/clear"]


def test_the_waiting_timestamp_survives_an_unchanged_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    """A wedge is measured from when it started, not from the last poll."""
    FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    machine.act(run)
    first = run["waiting_since"]
    for _ in range(3):
        machine.act(run)
    assert run["waiting_since"] == first


def test_a_new_reason_restarts_the_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    terminal = FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    machine.act(run)
    first = run["waiting_since"]
    terminal.live = False
    machine.act(run)
    assert run["waiting_reason"] != "the pane shows a busy marker"
    assert run["waiting_since"] >= first


def test_a_brief_wait_is_not_a_stall(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    machine.act(run)
    assert machine.stalled_for(run) < 1.0
    assert not machine.is_stalled(run)


def test_a_long_wait_in_an_actionable_phase_is_a_stall(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    machine.act(run)
    run["waiting_since"] = run["waiting_since"] - machine.STALL_SECONDS - 1
    assert machine.is_stalled(run)
    assert machine.stalled_for(run) > machine.STALL_SECONDS


def test_a_run_that_is_not_waiting_on_anything_never_reads_as_stalled() -> None:
    run = make_run()
    assert machine.stalled_for(run) == 0.0
    assert not machine.is_stalled(run)


def test_an_unbound_run_says_so_rather_than_failing_silently(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeTerminal().install(monkeypatch)
    run = make_run()
    del run["owner"]
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    machine.act(run)
    assert "not bound to a pane" in run["waiting_reason"]


def test_ensure_bound_repoints_a_run_set_up_from_another_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """The footgun a live session exposed: `init` had bound the wrong pane.

    A queue created from a second terminal named that terminal as the owner,
    so the first actionable phase would have typed `/clear` into the window
    the operator was sitting in. The hook is a child of the agent, so its pane
    is correct by construction, and it corrects the record.
    """
    from pitstop.terminal import Owner

    real = Owner(socket="/tmp/s", pane="%0", pane_pid=99, pane_start="1", cli_pid=98, cli_start="2")
    monkeypatch.setattr(machine, "discover_owner", lambda: real)
    run = make_run()
    run["owner"] = dict(OWNER)  # bound to %1, some other terminal

    assert machine.ensure_bound(run) is True
    assert run["owner"]["pane"] == "%0"
    assert any(event["event"] == "rebound" for event in run["history"])


def test_ensure_bound_is_a_no_op_when_the_binding_is_already_right(monkeypatch: pytest.MonkeyPatch) -> None:
    from pitstop.terminal import Owner

    same = Owner(
        socket=OWNER["socket"],
        pane=OWNER["pane"],
        pane_pid=OWNER["pane_pid"],
        pane_start=OWNER["pane_start"],
        cli_pid=OWNER["cli_pid"],
        cli_start=OWNER["cli_start"],
    )
    monkeypatch.setattr(machine, "discover_owner", lambda: same)
    run = make_run()
    assert machine.ensure_bound(run) is False


def test_ensure_bound_outside_tmux_is_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_pane():
        raise TerminalError("not in a tmux pane")

    monkeypatch.setattr(machine, "discover_owner", no_pane)
    run = make_run()
    assert machine.ensure_bound(run) is False
    assert run["owner"] == OWNER


def test_rebinding_clears_a_wait_recorded_against_the_old_pane(monkeypatch: pytest.MonkeyPatch) -> None:
    from pitstop.terminal import Owner

    FakeTerminal(idle=False).install(monkeypatch)
    run = make_run()
    machine.settle_current(run, queue.DONE)
    machine.prepare(run)
    machine.act(run)
    assert "waiting_reason" in run

    real = Owner(socket="/tmp/s", pane="%9", pane_pid=99, pane_start="1", cli_pid=98, cli_start="2")
    monkeypatch.setattr(machine, "discover_owner", lambda: real)
    machine.ensure_bound(run)
    assert "waiting_reason" not in run


def test_completion_forgets_a_busy_marker_seen_during_the_last_task(monkeypatch):
    FakeTerminal(idle=False).install(monkeypatch)
    run = make_run(1)
    machine.act(run, session_id="first")
    machine.settle_current(run, queue.DONE)
    assert machine.prepare(run) == machine.COMPLETE
    assert "waiting_reason" not in run and "waiting_since" not in run


def test_a_megabyte_of_previous_notes_adds_no_text_to_the_next_handoff():
    run = make_run(6)
    run["briefing"] = "Keep answers brief."
    for _ in range(5):
        machine.settle_current(run, queue.DONE)
        machine.prepare(run)
        queue.start(run)
    before = machine.continuation(run), queue.brief(run)
    for task in run["tasks"][:5]:
        task["note"] = "x" * 200_000
    assert (machine.continuation(run), queue.brief(run)) == before
    assert "prompt 5" in before[1] and run["briefing"] in before[1]
    assert "prompt 0" not in before[1]


def test_continuation_fits_in_a_narrow_claude_prompt_without_wrapping():
    # The real 80-column UI wrapped the last word and moved the cursor off
    # the prompt glyph. Reserve space for the gutter and a smaller split pane.
    import textwrap

    line = machine.continuation(make_run())
    assert textwrap.wrap(line, width=56) == [line]
    assert "pitstop brief" in line

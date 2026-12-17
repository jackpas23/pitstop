"""The queue decides what crosses a clear, so its edges are the product."""

from __future__ import annotations

import pytest

from pitstop import queue


def test_a_task_without_a_prompt_is_refused() -> None:
    with pytest.raises(queue.QueueError, match="needs a prompt"):
        queue.new_task("title", "   ")


def test_a_task_without_a_title_is_refused() -> None:
    with pytest.raises(queue.QueueError, match="needs a title"):
        queue.new_task("  ", "prompt")


def test_new_tasks_start_pending_with_no_attempts() -> None:
    task = queue.new_task("t", "p")
    assert task["status"] == queue.PENDING
    assert task["attempts"] == 0
    assert task["finished_at"] is None


def test_task_ids_are_distinct() -> None:
    ids = {queue.new_task(f"t{n}", "p")["id"] for n in range(200)}
    assert len(ids) == 200


def test_current_is_none_on_an_empty_queue() -> None:
    assert queue.current(queue.new_run()) is None


def test_start_marks_active_and_counts_the_attempt() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    task = queue.start(run)
    assert task["status"] == queue.ACTIVE
    assert task["attempts"] == 1


def test_start_is_idempotent_so_a_replayed_hook_is_harmless() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    queue.start(run)
    queue.start(run)
    assert run["tasks"][0]["attempts"] == 1


def test_advance_skips_settled_tasks() -> None:
    run = queue.new_run()
    for index in range(3):
        queue.add(run, queue.new_task(f"t{index}", "p"))
    queue.settle(run, run["tasks"][1]["id"], queue.DONE)
    assert queue.advance(run)["title"] == "t2"


def test_advance_wraps_to_reach_a_deferred_task_behind_the_cursor() -> None:
    run = queue.new_run()
    for index in range(3):
        queue.add(run, queue.new_task(f"t{index}", "p"))
    queue.defer(run, run["tasks"][0]["id"], "waiting on a deploy")
    queue.settle(run, run["tasks"][1]["id"], queue.DONE)
    run["cursor"] = 1
    queue.settle(run, run["tasks"][2]["id"], queue.DONE)
    assert queue.advance(run)["title"] == "t0"


def test_advance_parks_the_cursor_past_the_end_when_nothing_is_open() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("only", "p"))
    queue.settle(run, run["tasks"][0]["id"], queue.DONE)
    assert queue.advance(run) is None
    assert queue.current(run) is None
    assert queue.is_complete(run)


def test_a_failed_task_is_terminal_and_does_not_block_completion() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    queue.settle(run, run["tasks"][0]["id"], queue.FAILED, "exploded")
    assert queue.is_complete(run)


def test_a_deferred_task_keeps_the_run_open() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    queue.defer(run, run["tasks"][0]["id"], "blocked")
    assert not queue.is_complete(run)


def test_a_deferral_without_a_reason_is_refused() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    with pytest.raises(queue.QueueError, match="needs a reason"):
        queue.defer(run, run["tasks"][0]["id"], "   ")


def test_an_unknown_status_is_refused() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    with pytest.raises(queue.QueueError, match="not a task status"):
        queue.settle(run, run["tasks"][0]["id"], "finished-ish")


def test_settling_an_unknown_task_names_the_id() -> None:
    with pytest.raises(queue.QueueError, match="nope"):
        queue.settle(queue.new_run(), "nope", queue.DONE)


def test_retrying_a_deferred_task_increments_the_attempt() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    queue.start(run)
    queue.defer(run, run["tasks"][0]["id"], "blocked")
    queue.start(run)
    assert run["tasks"][0]["attempts"] == 2


def test_the_brief_carries_the_prompt_and_the_settle_commands() -> None:
    run = queue.new_run(briefing="Never force-push.")
    queue.add(run, queue.new_task("Migrate auth", "Convert auth.py to async."))
    text = queue.brief(run)
    assert "Convert auth.py to async." in text
    assert "Never force-push." in text
    assert f"pitstop done {run['tasks'][0]['id']}" in text
    assert f"pitstop defer {run['tasks'][0]['id']}" in text


def test_the_brief_renders_task_metadata_as_json() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("t", "p", metadata={"path": "src/a.py"}))
    assert '"path": "src/a.py"' in queue.brief(run)


def test_the_brief_says_so_when_the_run_is_complete() -> None:
    run = queue.new_run()
    queue.add(run, queue.new_task("a", "p"))
    queue.settle(run, run["tasks"][0]["id"], queue.DONE)
    queue.advance(run)
    assert "complete" in queue.brief(run).lower()


def test_the_brief_shows_position_and_open_count() -> None:
    run = queue.new_run()
    for index in range(4):
        queue.add(run, queue.new_task(f"t{index}", "p"))
    queue.settle(run, run["tasks"][0]["id"], queue.DONE)
    run["cursor"] = 1
    assert "task 2 of 4" in queue.brief(run)
    assert "1 settled" in queue.brief(run)


def test_summary_counts_every_status(root) -> None:
    run = queue.new_run()
    for index in range(4):
        queue.add(run, queue.new_task(f"t{index}", "p"))
    queue.settle(run, run["tasks"][0]["id"], queue.DONE)
    queue.settle(run, run["tasks"][1]["id"], queue.FAILED)
    queue.defer(run, run["tasks"][2]["id"], "later")
    counts = queue.summary(run)["counts"]
    assert counts == {queue.ACTIVE: 0, queue.DEFERRED: 1, queue.DONE: 1, queue.FAILED: 1, queue.PENDING: 1}

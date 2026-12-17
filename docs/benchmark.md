# Measuring it yourself

Two numbers matter and only one of them is pitstop's.

## What pitstop costs

```bash
python benchmarks/lap_cost.py --tasks 40 --trials 20
```

```
queue: 40 tasks x 20 trials
  median   0.150 ms per boundary
  mean     0.151 ms
  slowest  0.159 ms
  total for 40 boundaries: 6.0 ms
```

That is the queue machinery: settle the task, advance the cursor, write the run
file, build the next brief. It is measured with no model and no terminal in the
loop, because neither is pitstop's to claim.

Two things it does not include, both small and both real: `/clear` itself,
which is a local operation inside the agent CLI, and the agent's one file read
to fetch the brief.

## What compaction costs

This is the number worth having, and it is yours to measure because it depends
on your transcript, your model and your machine.

Claude Code reports compaction events in the transcript. The straightforward
method:

1. Run a representative queue **without** pitstop, in one session, and let
   auto-compact fire as it will.
2. Count the compactions and time them with a wall clock. Users report
   [30 to 60 seconds each](https://github.com/anthropics/claude-code/issues/32691).
3. Multiply.

For a forty-task run that compacts six times at forty-five seconds, that is
about four and a half minutes of waiting, against six milliseconds of queue
overhead.

## What is harder to measure, and matters more

The time is the easy part. The expensive failure is the one in
[issue #29890](https://github.com/anthropics/claude-code/issues/29890): work
redone because the record of having done it was summarised away, and
constraints dropped because the summariser did not judge them important.

A rough way to see it: put a distinctive instruction in your briefing
("prefix every commit message with `QUEUE:`"), run twenty tasks each way, and
count how many outputs obey it. With pitstop the briefing is re-read from disk
at every task, so the count should not decay with queue position. Under
compaction it generally does.

If you measure this, please open an issue with the numbers. Honest data about
when it does *not* help is as useful as data about when it does.

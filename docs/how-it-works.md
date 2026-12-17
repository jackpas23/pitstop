# How it works

## The lap

```
  running ──task settled──▶ prepared ──/clear──▶ clear_sent
     ▲                                               │
     │                                        new session seen
     └──── continuation sent ◀── resume_pending ◀────┘
```

| Phase | Meaning | What moves it on |
|---|---|---|
| `running` | The agent is working the cursor task | The task's outcome being recorded |
| `prepared` | The cursor has advanced; a clear is owed | An idle prompt, which lets `/clear` be sent |
| `clear_sent` | `/clear` was submitted | A new session id arriving at a hook |
| `resume_pending` | Context is empty; the pointer is owed | An idle prompt, which lets the pointer be sent |
| `complete` | Nothing is open | Nothing; the run is finished |
| `error` | A human needs to look | `pitstop reset` |

Every transition mints a new generation id. Anything acting on the run carries
the generation it was scheduled under and does nothing if that no longer
matches. This is why a hook that fires late cannot clear a context the agent
has already moved on from.

## Why a new session id is the acknowledgement

There is no reliable way to ask a terminal "did that slash command finish".
But a clear starts a new agent session, and the harness tells every hook which
session it is in. So the arrival of a session id that differs from the one in
the run file is proof the clear landed, because nothing else produces one. That
single observation is what advances `clear_sent` to `resume_pending`, and it is
the only place the lap counter moves.

## Why the agent is told to stop, and then stopped

A capable agent settles its task and reaches straight for the next one. On the
first live run against Claude Code it finished all three tasks in a single
context and the run recorded zero laps: every task done, the tool doing
nothing. The turn never ended, so the terminal never went idle, so no clear
was ever sendable.

Being asked nicely is not enough, so there are two mechanisms. The brief ends
by telling the agent to record its outcome and end its turn. And `pitstop
brief` refuses to hand out another task while a clear is owed, answering with
a stop notice instead. The second is what makes the first true.

An unbound run is exempt. Outside tmux nothing will deliver a clear, so
holding the brief back would strand someone clearing by hand.

## Why a waiter exists

Hooks are edge-triggered and readiness is a level.

The Stop hook fires while the busy marker is still painted, so the pane reads
as mid-turn and the lap is correctly deferred. A moment later the agent goes
idle, the condition everyone was waiting for becomes true, and there is no
event left to notice it. The run sits in `prepared` beside a perfectly ready
terminal. That is the second half of the same live run.

So a hook that finds work the terminal is not ready for leaves a detached
waiter behind: it polls readiness, acts the instant it arrives, and exits. It
carries the generation it was spawned for and stops the moment the run moves
on without it, there is one per generation, and it has a deadline. A stall
that outlives the deadline stays a stall, visible in `pitstop status`, rather
than becoming a process that polls forever.

## Why the cursor only moves on a recorded outcome

A turn ending means nothing. An agent stops because it finished, because it
asked a question, because it hit an error, or because it decided to tell you
about something. Three of those four must not advance a queue.

So the cursor moves when a task's outcome is *written down*, by the agent
calling `pitstop done`, `defer` or `fail`. An agent that stops without settling
leaves the run exactly where it was, and `pitstop status` shows a task stuck in
`active`.

That is the correct reading. A task whose outcome was never recorded is
indistinguishable from one that never ran, and the only safe thing to do
between those two is stop and be visible about it.

## The three proofs before anything is typed

**Ownership.** The pane's process must be an ancestor of the agent process, and
an agent CLI must appear in that ancestry. Checking `TMUX_PANE` alone is not
enough: it is inherited by every child process, so a shell the agent spawned in
another window would claim the pane and pass.

**Liveness.** The CLI must be running, must hold the foreground process group
of its terminal (which is what says input reaches it rather than some child),
and must be the same process it was at bind time. Process ids get reused, so a
start marker is recorded and re-checked: same pid with a different start is a
different process wearing its number.

Those facts come from `/proc/<pid>/stat` on Linux and from `ps` on macOS, which
has no `/proc` at all. Both readers return the same record, and on Linux the
`ps` reader is checked against `/proc` in the test suite, so the macOS path is
exercised on every Linux run rather than only on the one macOS job.

**Readiness.** The prompt must be visibly empty. The pane is captured, the
cursor row is read, and anything ambiguous returns "no prompt" rather
than "empty prompt". That covers copy mode, a busy marker, a row that is not a
prompt, and a cursor outside the pane. Not-ready always means do nothing and
try again.

## The two-phase send

```
type the literal text  ─▶  poll until that exact string is at the prompt  ─▶  Enter
                                          │
                                       timeout
                                          ▼
                              leave it editable, send nothing
```

`send-keys -l` types without key interpretation. Enter is a separate call, sent
only after the pane confirms the full string rendered. If it never renders, the
failure is a visible line of unsubmitted text, never half a command submitted
into an agent's input.

## What crosses the boundary

One line:

```
pitstop: next task 7a2f91. Run `pitstop brief` and do exactly what it says.
```

The brief itself is regenerated from `.pitstop/run.json` when the agent asks
for it. Nothing is cached, so nothing can go stale: edit the briefing mid-run
and the next task sees the new text.

## Cost

The queue machinery costs **0.150 ms per boundary** (median, 40 tasks × 20
trials, `benchmarks/lap_cost.py`). That covers settling the task, advancing the
cursor, writing the run file and building the next brief: six milliseconds
across a forty-task run.

What it replaces is a model round-trip over the entire conversation, which
Claude Code users report as
[30 to 60 second pauses](https://github.com/anthropics/claude-code/issues/32691).
See [benchmark.md](benchmark.md) for measuring the real end-to-end difference
on your own queue rather than taking either number on faith.

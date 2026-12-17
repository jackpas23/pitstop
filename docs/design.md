# Design notes

Four decisions that are easy to get wrong, and why they went the way they did.

## Why a pointer and not a summary

A summary is a lossy encoding of the past, chosen by a model, under time
pressure, with no way to inspect what it dropped. You find out it dropped the
wrong thing several tasks later, when the agent does something you had already
ruled out.

A pointer encodes nothing. The brief is rebuilt from the run file at the moment
it is read, so it is always current and always complete. Change the briefing
mid-run and the next task sees the new text. Nothing decays, because nothing
is carried.

The cost is a real constraint: tasks must be independent. If task 12 needs
something task 11 found, task 11 writes it to disk. The queue is not a
conversation and does not pretend to be one. That constraint is the feature,
because it is what makes clearing safe.

## Why disk and not memory

The conversation is the thing being thrown away. Anything held only in it is
gone by definition. So the run file is the single source of truth, every write
is atomic, and every read-modify-write holds a lock, because the hooks fire
often and concurrently.

A half-written run file would lose work that a summariser would at least have
guessed at, which would make this strictly worse than the thing it replaces.
Hence temp-file-plus-rename, fsync before rename, and a lock file that is never
unlinked.

## Why it refuses to guess

Every ambiguous state resolves to "do nothing and try again". No timeout forces
a decision.

The asymmetry justifies it. A stalled run costs you the time until you look at
`pitstop status`, and the work is all still on disk. A context cleared in the
middle of a task costs you that task's work with no way to get it back. One of
those is recoverable and visible; the other is neither.

This is also why the cursor advances on a recorded outcome rather than on a
turn ending. An agent stops for four different reasons and only one of them
means "finished".

## Why the hook can never fail loudly

Hooks run around every turn and most tool calls. A hook that raises is not a
bug in pitstop, it is an agent that will not start, and the person debugging it
has no reason to suspect the queue tool they installed last week.

So every failure path in `hook.py` exits 0 and writes the error into the run
file, where `pitstop status` surfaces it. The tool degrades to doing nothing,
which is the same as not being installed.

## Things deliberately not built

**Dependency ordering between tasks.** It would make clearing unsafe and turn
the queue back into a conversation. Write intermediate results to disk instead.

**Automatic retry of failed tasks.** A failure usually needs a human to decide
whether the task, the prompt or the premise was wrong. `defer` exists for the
case where you already know it is worth another pass.

**Parallel workers.** One queue, one pane, one agent. Fan-out across panes is a
real want, but it needs a different ownership model than "the pane that is my
ancestor", and getting that wrong types into the wrong terminal.

**Summarising anything, anywhere.** If a summary would help, the tasks were not
independent and the queue is wrong.

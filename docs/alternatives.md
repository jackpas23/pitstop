# How this compares to the built-in options

Claude Code ships five ways to work on several tasks at once, and `/batch` on
top of them. If one of those fits your problem, use it. This page is here so
you can tell quickly, and so the overlap is stated rather than discovered.

Every quote below is from Anthropic's own documentation.

## The short version

All of the built-in options **fan work out**: a subagent, a background
session, a worktree, the cloud. The work happens elsewhere and a summary comes
back.

pitstop does the opposite. The work stays in your session, one task at a time,
and the *context* is what gets thrown away between tasks. It is the only
option that fixes the conversation you are sitting in.

So the question is not "parallel or serial". It is whether you want to be in
the room while the work happens.

## The idea is Anthropic's, not mine

Their cost guide recommends exactly this, by hand:

> **Clear between tasks**: Use `/clear` to start fresh when switching to
> unrelated work. Stale context wastes tokens on every subsequent message.

And it is explicit about the cost difference pitstop is built on:

> `/compact` reads the conversation it summarizes, so compacting a large
> context is itself a large request. When you want a fresh start instead of
> continuity, **`/clear` costs nothing**.

pitstop automates that advice for a queue, and makes it survive a crash. That
is the whole product.

## `/batch`

> `/batch` is a skill that has Claude split one large change into 5 to 30
> worktree-isolated subagents. It's a packaged use of subagents and worktrees,
> not a separate coordination style.

**Use `/batch` when** the change really is one change, the tasks do not need
watching, and you are in a git repository. Parallel is genuinely faster and
worktrees solve the file-conflict problem properly.

**pitstop instead when** you want to see each task land and correct course
mid-queue, the work is not a git repository, or the queue needs to survive the
session ending. `/batch` has no durable queue: lose the session and you lose
the run.

## Subagents

> Each subagent starts with a fresh, isolated context window. It doesn't see
> your conversation history, the skills you've already invoked, or the files
> Claude has already read.

That is the same fresh-context benefit pitstop gives, so the overlap is real.
Three differences that are not about parallelism:

**The parent still fills up.** A subagent "returns only the summary", and
those summaries land in your conversation. Anthropic says so directly:

> Running many subagents that each return detailed results can consume
> significant context, and each subagent spends tokens of its own while it
> runs.

Forty subagents means forty summaries accumulating in the main thread, which
then compacts. Delegation moves the problem up a level. pitstop clears the
main thread itself, so nothing accumulates anywhere.

**You cannot steer one mid-task.** The docs list this as a poor fit for
subagents outright:

> The task needs frequent back-and-forth or iterative refinement

pitstop's work happens in your session, so correcting it is typing.

**Each one starts cold.** Also from the docs:

> Latency matters. A subagent that isn't a fork starts fresh and may need time
> to gather context

pitstop's briefing and task notes are re-read from disk every task, so the
next context starts with exactly what you decided it needs and nothing else.

## Dynamic workflows

> A script that runs many subagents and cross-checks their results, for work
> too big to coordinate one turn at a time ... a codebase-wide audit, a
> 500-file migration

This is the closest overlap, and for a 500-file migration you should probably
use it. It is first-party, it verifies results against each other, and it
scales past what one session can watch.

**pitstop instead when** the queue is tens of tasks rather than hundreds, you
want to watch rather than audit afterwards, or you want to stop halfway
through and resume on Thursday.

## Agent teams

Disabled by default, and expensive:

> Agent teams use approximately 7x more tokens than standard sessions when
> teammates run in plan mode, because each teammate maintains its own context
> window and runs as a separate Claude instance.

Different problem: coordinated workers that message each other. pitstop has
one worker, which is you.

## `claude -p` in a shell loop

```bash
while read -r file; do
  claude -p "Add type hints to $file" --permission-mode acceptEdits
done < files.txt
```

**This is the honest competitor** and for one-shot, fully-specified, headless
tasks it is simpler than pitstop and you should use it. Fresh context per
task, no tmux, no hook, no install.

**pitstop instead when** you want the interactive session: to watch it work,
to answer a question it asks, to interrupt. A `-p` loop cannot ask you
anything, and if it goes wrong on file 3 you find out at file 40. pitstop also
records an outcome and a note per task, and resumes a part-finished queue.

## Turning auto-compact off

```bash
export DISABLE_AUTO_COMPACT=1
```

This alone just moves the problem. You hit `Context limit reached` instead,
and then have to clear by hand anyway. It is a prerequisite for pitstop, not
an alternative to it.

## Where pitstop is the wrong tool

Stated plainly, because a comparison page that finds no losses is marketing:

- **Tasks that depend on each other.** The queue is not a conversation. If
  task 12 needs what task 11 found, write it to disk in task 11 or use
  something else.
- **Work you do not want to watch.** If you are going to lunch, `/batch` or a
  `-p` loop finishes sooner.
- **Hundreds of tasks.** Serial is the wrong shape. Use dynamic workflows.
- **No tmux.** The queue and the briefs still work, but you clear by hand, and
  at that point a `-p` loop is probably simpler.
- **Parallelism is what you need.** pitstop is deliberately serial. See
  [design.md](design.md) for why parallel workers are unbuilt.

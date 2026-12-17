<div align="center">

# pitstop

**Run Claude Code through a long queue of tasks without auto-compact ever firing.**

Clears the context between tasks and resumes from disk, so the agent starts every
task fresh instead of dragging a summary of the last twenty behind it.

[![CI](https://github.com/recursor-srt/pitstop/actions/workflows/ci.yml/badge.svg)](https://github.com/recursor-srt/pitstop/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pitstop-queue.svg)](https://pypi.org/project/pitstop-queue/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

<img src="https://raw.githubusercontent.com/recursor-srt/pitstop/main/assets/demo.gif" alt="pitstop running a five-task queue in five steps: queue the work, the agent gets one brief, it records the outcome and stops, the context is cleared, the next task arrives fresh" width="880">

</div>

## Quickstart

```bash
pip install pitstop-queue      # or: uv tool install pitstop-queue
```

Inside tmux, in your project, with your agent running:

```bash
pitstop install                                    # wire the hook into .claude/settings.json
pitstop init --briefing "Run the linter before marking anything done."
git ls-files 'src/*.py' | pitstop load - --prompt-template "Add type hints to {item}."
```

Then tell the agent, once:

```
pitstop start
```

That prints the first brief into the conversation. The agent does the task,
records it, and the hook takes over: clear, resume, next brief. It keeps going
until the queue is empty and the context never grows past one task.

The distribution is `pitstop-queue`; the command is `pitstop`.

*Compaction is a summariser guessing what mattered. A pitstop is you deciding.*

## Turn auto-compact off

pitstop replaces auto-compact, so leaving both on means the compactor can still
fire mid-task and undo the thing you installed this for.

```bash
export DISABLE_AUTO_COMPACT=1
```

Or switch Auto-compact off in `/config`. Manual `/compact` still works if you
ever want it.

## The problem

You hand Claude Code forty files to migrate. It does the first few well.

Around task six the context window fills. Auto-compact fires. The agent stops
for [30 to 60 seconds](https://github.com/anthropics/claude-code/issues/32691)
while a model reads the entire conversation and writes a summary of it. Then it
carries on, with a summary that
[dropped something you said earlier](https://github.com/anthropics/claude-code/issues/29890).
Instructions in `CLAUDE.md` survive, because it is re-read from disk. What you
said in the conversation is only in the summary now.

By task fifteen it is redoing work it already finished, because the record of
having finished it was in the part of the transcript that got summarised away.

Compaction happens again. And again. Every few tasks, forever, each one slower
and lossier than the last, because the thing being summarised now includes
summaries of summaries.

The tasks were independent. None of that context needed to survive.

## The fix

Don't compact. At each task boundary, clear the context to zero and re-inject a
pointer to durable state on disk.

```
  running ──task settled──▶ prepared ──/clear──▶ clear_sent
     ▲                                               │
     │                                        new session seen
     └──── continuation sent ◀── resume_pending ◀────┘
```

The line that crosses the boundary is this, and only this:

```
pitstop: next task 7a2f91. Run `pitstop brief` and do exactly what it says.
```

The agent then reads its own brief, in a fresh context, from a file you control.

|  | `/compact` | pitstop |
|---|---|---|
| What crosses the boundary | A model-written summary of the transcript | A task id |
| What it costs | A model round-trip over the whole conversation | A file read |
| What survives | Whatever the summariser judged important | Exactly what you wrote down |
| What it does to earlier work | Compresses it, then compresses the compression | Leaves it on disk, unchanged |
| Where the record of "task 4 is done" lives | In the transcript, until it isn't | In `.pitstop/run.json`, forever |

If you already write a handoff note at 70% context, run `/clear`, and paste the
note into the fresh session, you have been doing this by hand. pitstop is that
loop, automated, crash safe, and driven by hooks so you never have to watch the
context meter again.

## What the agent is told, and what it is not allowed to do

Each task arrives as a brief: the prompt, any task data, your standing
instructions, and the two commands that settle it. The brief ends by telling
the agent to record its outcome and **end its turn**.

That instruction alone is not enough, and the first live run proved it. A
capable agent settles a task and reaches straight for the next one, so the
turn never ends, the terminal never goes idle, and no clear is ever sendable.
It finished a three-task queue in one context and recorded zero laps: every
task done, the tool doing nothing.

So `pitstop brief` refuses to hand out another task while a clear is owed. It
answers with a stop notice instead, and the next brief arrives in a fresh
context on its own. The refusal is what makes the instruction true.

If you run outside tmux there is nothing to deliver a clear, so the brief is
served normally and you clear between tasks yourself.

## Doesn't `/batch` already do this?

Partly. Claude Code ships five ways to work on several tasks at once, and
`/batch` on top of them, so the overlap is real and worth being straight
about.

They all **fan work out**: a subagent, a background session, a worktree, the
cloud. The work happens elsewhere and a summary comes back. pitstop does the
opposite, keeping the work in your session one task at a time and throwing
away the *context* between tasks. It is the only option that fixes the
conversation you are sitting in.

Three consequences, each from Anthropic's own documentation:

**Delegation moves the problem rather than removing it.** A subagent
"returns only the summary", and those summaries land in your conversation:
"Running many subagents that each return detailed results can consume
significant context." Forty subagents is forty summaries in the main thread,
which then compacts.

**You cannot steer a subagent mid-task.** The docs list "the task needs
frequent back-and-forth or iterative refinement" as a poor fit for them
outright. pitstop's work happens in your session, so correcting it is typing.

**The idea is Anthropic's.** Their cost guide recommends it by hand, and says
why: "Clear between tasks ... Stale context wastes tokens on every subsequent
message", and "`/compact` reads the conversation it summarizes, so compacting
a large context is itself a large request. When you want a fresh start
instead of continuity, `/clear` costs nothing." pitstop automates that for a
queue and makes it survive a crash.

For hundreds of tasks you do not want to watch, use `/batch` or a dynamic
workflow; they will finish sooner. [alternatives.md](docs/alternatives.md)
compares all of them, including `claude -p` in a shell loop, and says where
pitstop is the wrong tool.

## Why a pointer and not a summary

A summary is a lossy encoding of the past chosen by a model under time
pressure. You cannot tell what it dropped, and you find out several tasks
later when the agent does something you had already ruled out.

A pointer encodes nothing. The brief is regenerated from the run file at the
moment the agent reads it, so it is always current and always exactly what you
wrote. Change the briefing mid-run and every later task sees the new one.

The cost is a real constraint, stated plainly: **your tasks have to be
independent.** If task 12 needs something task 11 discovered, write it to disk
in task 11. The queue is not a conversation and will not pretend to be one.

## What it will not do

A tool that types into a terminal has to be paranoid, so:

- **It will not type into a pane it cannot prove it owns.** The pane process
  must be an ancestor of the agent process. An inherited `TMUX_PANE` from
  another window fails this and nothing is sent.
- **It will not type while the agent is working.** Mid-turn, copy mode, or a
  prompt with text in it all read as not-ready, and not-ready means do nothing
  and try again.
- **It will never submit a half-typed line.** Text is typed, the pane is polled
  until that exact string renders, and only then is Enter sent. A timeout
  leaves a visible, editable line and no keypress.
- **It will not advance on a turn ending.** The cursor moves when an outcome is
  *recorded*, because a task whose outcome was never written down cannot be
  told from one that never ran.
- **It will not hand out work while a clear is owed**, so a queue cannot be run
  start to finish inside one context.
- **It will not guess at an uncertain transition.** Anything ambiguous stays on
  disk. A stalled run is visible in `pitstop status`; a context cleared
  mid-task is not recoverable.
- **It will not break your agent, or stall silently.** Every hook failure exits
  0 and records itself, and a run that cannot act reports why, for how long,
  and the command that clears it.

## Commands

| Command | What it does |
|---|---|
| `pitstop init` | Start a run, optionally with a standing briefing |
| `pitstop add <title> --prompt <text>` | Append one task |
| `pitstop load <file>` | Bulk load from JSON, JSONL, or lines + `--prompt-template` |
| `pitstop start` | Print the first brief and begin, no clear needed |
| `pitstop brief` | Print the current brief, which is what the agent reads |
| `pitstop done <id> --note <text>` | Settle a task and trigger the next lap |
| `pitstop defer <id> --reason <text>` | Park a task; the queue wraps back to it |
| `pitstop fail <id> --note <text>` | Settle as failed and move on |
| `pitstop status` / `pitstop list` | See where the run is |
| `pitstop doctor` | Check every precondition and say which one is unmet |
| `pitstop reset --phase <phase>` | Clear an error and re-arm |

Everything the agent touches also takes `--json`.

## Requirements

- Linux or macOS
- Python 3.10+, no dependencies
- tmux. The agent must run inside a pane, which is how `/clear` is driven
- An agent CLI with hooks. Claude Code works out of the box; set
  `PITSTOP_AGENT_NAMES` for others.

## Documentation

- [How it works](docs/how-it-works.md): the lap, the phase machine, the proofs
- [Installing](docs/install.md): hooks, scopes, other harnesses
- [Measuring it yourself](docs/benchmark.md): how to measure the difference on your own queue
- [Alternatives](docs/alternatives.md): `/batch`, subagents, workflows, `claude -p`,
  and when each of them is the better answer
- [Design notes](docs/design.md): why a pointer, why disk, why it refuses to guess
- [Releasing](docs/releasing.md): how a version gets cut and published

## Good fits

A long list of items that do not depend on each other: migrating a directory
file by file, adding tests package by package, reviewing a backlog of PRs,
auditing every endpoint in a service, porting a config across thirty repos.
Worked examples are in [examples/](examples/).

## FAQ

### How do I stop Claude Code from auto-compacting?

Set `DISABLE_AUTO_COMPACT=1` or turn Auto-compact off in `/config`. That alone
just moves the problem: you now hit "Context limit reached" instead. pitstop is
what makes turning it off workable, because it clears and resumes at task
boundaries you chose rather than wherever the window happened to fill.

### What actually survives a `/clear` with pitstop?

The run file, which holds every task, its status, its note and your standing
briefing. That is the whole point: the only things that survive are the things
you wrote down, so there is no question of what the summariser kept.

### Why not just write a handoff document and `/clear` myself?

That works, and it is the right instinct. pitstop automates it, regenerates the
brief from disk so it can never be stale, and survives a crash mid-handoff.
Doing it by hand forty times is also forty chances to clear before the note was
written.

### Does this work with Codex, Gemini CLI, or other agents?

Anything with turn-end and session-start hooks and a clear command. Set
`PITSTOP_AGENT_NAMES` to your CLI's executable name. Claude Code works out of
the box.

### Will it type into the wrong terminal?

It refuses to type into any pane it cannot prove is an ancestor of the agent
process, refuses while the agent is working, and never presses Enter until the
pane confirms the full line rendered. See
[what it will not do](#what-it-will-not-do).

### What if my tasks depend on each other?

Then this is the wrong tool. Write the shared result to disk in the earlier
task, or see [alternatives.md](docs/alternatives.md) for what fits better.

### My run is stuck. What now?

`pitstop status` shows the phase and any recorded error, `pitstop doctor` checks
each precondition separately, and `pitstop reset` re-arms. A stall is
deliberate: pitstop stops and stays visible rather than guessing.

## License

MIT.

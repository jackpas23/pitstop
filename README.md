<div align="center">

# pitstop

**Run a coding agent through a queue of tasks, clearing context between each one instead of compacting.**

Compaction is a summariser guessing what mattered. A pitstop is you deciding.

[![CI](https://github.com/recursor-srt/pitstop/actions/workflows/ci.yml/badge.svg)](https://github.com/recursor-srt/pitstop/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

</div>

---

## The problem

You hand Claude Code forty files to migrate. It does the first few well.

Around task six the context window fills. Auto-compact fires. The agent stops
for [30 to 60 seconds](https://github.com/anthropics/claude-code/issues/32691)
while a model reads the entire conversation and writes a summary of it. Then it
carries on — with a summary that
[dropped the constraint you set at task one](https://github.com/anthropics/claude-code/issues/29890).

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

## Quickstart

```bash
pip install pitstop-cli
```

Inside tmux, in your project, with your agent running:

```bash
pitstop install                 # add the hook to .claude/settings.json
pitstop init --briefing "Run the linter before marking anything done."
```

Queue up the work. One task per line, with a template:

```bash
git ls-files 'src/**/*.py' | pitstop load - \
  --prompt-template "Add complete type hints to {item}. Run mypy on it. Do not touch other files."
```

Then tell the agent to start:

```
pitstop start
```

That prints the first brief into the conversation. The agent works the task,
runs `pitstop done <id> --note "..."`, and the hook takes it from there: clear,
resume, next brief. It keeps going until the queue is empty, and the context
never grows past one task.

```
$ pitstop status
run 8f3c1a2e   phase running   laps 23
████████████████████▚░░░  23 done · 0 failed · 1 deferred · 16 pending

current  7a2f91  src/auth/session.py
```

## Why a pointer and not a summary

This is the whole design, so it is worth being explicit.

A summary is a lossy encoding of the past chosen by a model under time
pressure. You cannot tell what it dropped, and you find out it dropped the
wrong thing several tasks later, when the agent does something you had already
told it not to do.

A pointer is not an encoding of anything. The brief is regenerated from the run
file at the moment the agent reads it, which means it is always current, always
complete, and always exactly what you wrote. Change the briefing mid-run and
every subsequent task sees the new one. Nothing decays.

The cost of this is a real constraint, stated plainly: **your tasks have to be
independent.** If task 12 needs something task 11 discovered, write it to disk
in task 11. The queue is not a conversation and will not pretend to be one.

## What it will not do

A tool that types into a terminal has to be paranoid, so:

- **It will not type into a pane it cannot prove it owns.** The pane process
  must be an ancestor of the agent process. An inherited `TMUX_PANE` from a
  process in another window fails this check and nothing is sent.
- **It will not type while the agent is working.** Mid-turn, copy mode, or a
  prompt with text already in it all read as not-ready, and not-ready always
  means do nothing and try again later.
- **It will never submit a half-typed line.** Text is typed, the pane is polled
  until that exact string renders at the prompt, and only then is Enter sent. A
  timeout leaves a visible, editable line and no keypress.
- **It will not advance on a turn ending.** The cursor moves when a task's
  outcome is *recorded*. An agent that stops without settling its task leaves
  the run exactly where it was, because a task whose outcome was never written
  down is indistinguishable from one that never ran.
- **It will not guess at an uncertain transition.** Anything ambiguous stays on
  disk in the phase it was in. A stalled run is visible in `pitstop status`; a
  context cleared mid-task is not recoverable.
- **It will not break your agent.** Every hook failure exits 0 and records
  itself in the run file. pitstop stalling must never stop you working.

## Commands

| Command | What it does |
|---|---|
| `pitstop init` | Start a run, optionally with a standing briefing |
| `pitstop add <title> --prompt <text>` | Append one task |
| `pitstop load <file>` | Bulk load from JSON, JSONL, or lines + `--prompt-template` |
| `pitstop start` | Print the first brief and begin, no clear needed |
| `pitstop brief` | Print the current brief — this is what the agent reads |
| `pitstop done <id> --note <text>` | Settle a task and trigger the next lap |
| `pitstop defer <id> --reason <text>` | Park a task; the queue wraps back to it |
| `pitstop fail <id> --note <text>` | Settle as failed and move on |
| `pitstop status` / `pitstop list` | See where the run is |
| `pitstop doctor` | Check every precondition and say which one is unmet |
| `pitstop reset --phase <phase>` | Clear an error and re-arm |

Everything the agent touches also takes `--json`.

## Requirements

- Python 3.10+, no dependencies
- tmux — the agent must run inside a pane, which is how `/clear` is driven
- An agent CLI with hooks. Claude Code works out of the box; set
  `PITSTOP_AGENT_NAMES` for others.

## Documentation

- [How it works](docs/how-it-works.md) — the lap, the phase machine, the proofs
- [Installing](docs/install.md) — hooks, scopes, other harnesses
- [Measuring it yourself](docs/benchmark.md) — how to get real numbers on your own queue
- [Design notes](docs/design.md) — why a pointer, why disk, why it refuses to guess

## Good fits

Migrating a directory file by file. Adding tests package by package. Reviewing
a backlog of PRs. Auditing every endpoint in a service. Porting a config across
thirty repos. Anything where the list is long, the items don't depend on each
other, and you would otherwise watch an agent slowly forget what it was doing.

## License

MIT.

# Pitstop · A task queue for Claude Code

**Give Claude Code a list of files. Start each one with fresh context.**

Pitstop saves the queue and each outcome in `.pitstop/run.json`. Between tasks,
Claude Code hooks and tmux run `/clear` in the same pane. The next brief brings
back your standing instructions and one task.

[![CI](https://github.com/jackpas23/pitstop/actions/workflows/ci.yml/badge.svg)](https://github.com/jackpas23/pitstop/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pitstop-queue.svg)](https://pypi.org/project/pitstop-queue/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Zero Python dependencies](https://img.shields.io/badge/Python_dependencies-0-brightgreen.svg)](pyproject.toml)

[Setup](docs/install.md) · [Examples](examples/) · [Compare alternatives](docs/alternatives.md) · [Discussions](https://github.com/jackpas23/pitstop/discussions)

## Quickstart

On Linux or macOS, use a Python 3.10+ virtual environment.

```bash
python3 -m pip install pitstop-queue
```

The package is `pitstop-queue`. The command is `pitstop`.

<img src="assets/demo.gif" alt="Five-task run in tmux. Claude reads one brief, records its outcome and stops. Pitstop clears the conversation and hands over the next task." width="880">

### Try the queue without Claude Code

Run this in a shell. It creates a temporary queue, marks the first file done
and prints the next brief. No hooks, tmux, model calls or project edits are needed.

```bash
(
  unset TMUX TMUX_PANE
  cd "$(mktemp -d)" || exit 1
  pitstop init --briefing "Check one file at a time."
  printf '%s\n' parser.py formatter.py | pitstop load - --prompt-template "Review {item}."
  pitstop start
  pitstop done --note "Reviewed parser.py"
  pitstop brief
)
```

Look for **task 2 of 2** and **1 settled**. The second brief contains
`formatter.py` and the same standing instruction. This example advances the
queue by hand. The automatic clear needs a live Claude Code session.

### Run a real queue in tmux

In a project with Python files under `src/`, open a tmux pane. Activate the
same environment you installed Pitstop in so `python3` can import the hook.

```bash
pitstop install --scope local
pitstop init --briefing "Run the linter before marking anything done."
git ls-files 'src/*.py' | pitstop load - --prompt-template "Add type hints to {item}."
pitstop list
claude
```

Review the tasks before starting. At the Claude Code prompt, ask it to
**run `pitstop start` and follow the brief**. Approve the project hooks if
prompted. To follow along from another shell in the same directory, use
`pitstop status`. See [hook setup and removal](docs/install.md).

### What happens between files?

Suppose you're adding type hints to 40 files. When Claude finishes
`parser.py`, it records a note with `pitstop done` and ends its turn.
Pitstop waits for an idle prompt, sends `/clear`, waits for a new session ID,
then sends one line like this.

```text
pitstop: next task 7a2f91ab. Run `pitstop brief` and do exactly what it says.
```

Claude reads the brief for `formatter.py` from disk. The edits to `parser.py`
remain in your working tree. The queue retains its note, and the new brief
omits the previous conversation. A clean run through 40 files has 39 clears.

**Use independent tasks that each fit in one context window.** If the next task
needs a result from this one, write it to a shared file and name that file in
the briefing. For a conversation that needs to stay intact, see the
[comparison with compaction, subagents and batch work](docs/alternatives.md).

## Why the agent has to stop

The first live run finished three tasks and cleared context zero times. The
agent recorded each outcome and immediately fetched the next brief. Its turn
never ended, so the terminal never went idle.

Now `pitstop brief` returns a stop notice while a bound run owes a clear.
The next task becomes available after the handoff. Outside tmux the queue
still works and you handle the transition yourself.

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

## FAQ

### How do I stop Claude Code from auto-compacting?

Pitstop clears context **between** tasks. Auto-compaction can still happen
**during** a large task. To disable it for one session, replace `claude` in
the quickstart with `DISABLE_AUTO_COMPACT=1 claude`. Manual `/compact` remains
available. If a task reaches the context limit, split it into smaller pieces.
See [Claude Code's environment variables](https://code.claude.com/docs/en/env-vars).

### When should I use `/clear`, `/compact` or `/batch`?

Use `/clear` to start unrelated work. Use `/compact` to continue a long
conversation with a summary. Use `/batch` for parallel changes in separate
worktrees. Pitstop automates repeated `/clear` calls for a sequential queue
you can watch and steer in one pane. [Compare workflows](docs/alternatives.md).

### Does this work with Codex or Gemini CLI?

The installer writes Claude Code hooks. Pitstop can recognise other process
names, but those tools also need compatible hooks, a prompt it can read and
a clear command. See [other agents](docs/install.md#other-agents).

### My run is stuck. What now?

Check `pitstop status` for the phase and last error. Ask Claude to run
`pitstop doctor --scope local` if you used the local quickstart. Match the
scope to your installation. Check the queue with `pitstop list` before
using `pitstop reset` to re-arm it.

## Documentation and support

- [Install and remove hooks](docs/install.md) and [try a worked example](examples/)
- [How the handoff works](docs/how-it-works.md) and [design notes](docs/design.md)
- [Measure a run](docs/benchmark.md) and [compare alternatives](docs/alternatives.md)
- [Ask a question](https://github.com/jackpas23/pitstop/discussions) or [report a bug](https://github.com/jackpas23/pitstop/issues/new/choose)
- [Contribute](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Releases](docs/releasing.md) · [MIT license](LICENSE)

# Pitstop · A task queue for Claude Code

**Give Claude Code your whole to-do list. Give each task a fresh conversation.**

Compare printing quotes, pull action items from meeting notes, check receipts,
translate an invitation, draft an email and review code. Pitstop saves each
outcome to disk and runs `/clear` between tasks in the same tmux pane.

[![CI](https://github.com/jackpas23/pitstop/actions/workflows/ci.yml/badge.svg)](https://github.com/jackpas23/pitstop/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pitstop-queue.svg)](https://pypi.org/project/pitstop-queue/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Zero Python dependencies](https://img.shields.io/badge/Python_dependencies-0-brightgreen.svg)](pyproject.toml)

[Interactive demo](https://jackpas23.github.io/pitstop/) · [Six sample tasks](examples/everyday/) · [More workflows](examples/) · [Setup](docs/install.md) · [Compare options](docs/alternatives.md) · [Discussions](https://github.com/jackpas23/pitstop/discussions)

<img src="assets/demo.gif" alt="Pitstop steps through quotes, meeting notes, expenses, translation, an email draft and a code review. Five automatic clears leave all six example notes available." width="960">

[Try this queue](examples/everyday/) or [read the example answers](examples/everyday/README.md).
The animation uses illustrative answers. The [end-to-end test](tests/test_end_to_end.py)
verifies six briefs and five clears with real tmux, real hooks and a stand-in agent.

## Quickstart

Use Python 3.10+ on Linux or macOS. In an active virtual environment, install
`pitstop-queue`. The command is `pitstop`.

```bash
python3 -m pip install pitstop-queue
```

### Try the queue without Claude Code

Run this in a shell. You play the agent for the first task, then inspect the
next brief and the saved note. It uses a temporary folder and needs no Git
repository, model access, hooks or tmux.

```bash
(
  unset TMUX TMUX_PANE
  cd "$(mktemp -d)" || exit 1
  pitstop init --briefing "Keep each answer to one sentence."
  pitstop add "Invitation" --prompt "Translate 'See you Friday' into Spanish."
  pitstop add "Meeting" --prompt "Who owns this action? Maya will book the hall."
  pitstop start
  pitstop done --note "Nos vemos el viernes."
  pitstop brief
  pitstop list
)
```

Look for **task 2 of 2** and **1 settled**. The meeting brief has your
one-sentence rule. The Spanish answer stays in the task list. In this example
you move through the queue manually.

### Automate the handoffs with Claude Code

Inside tmux, activate the same Python environment so the hook can import
Pitstop. Open a folder with your files or use the
[sample folder](examples/everyday/). For example, with `meeting.md` and `invite.txt`:

```bash
pitstop install --scope local
pitstop init --briefing "Keep the originals intact. Save each answer in the task note."
pitstop add "Meeting" --prompt "List the action items in meeting.md."
pitstop add "Invitation" --prompt "Translate invite.txt into Spanish."
pitstop list
claude
```

Review the tasks before starting. At the Claude Code prompt, ask it to
**run `pitstop start` and follow the brief**. Approve the project hooks if
prompted. From another shell in the same directory, check `pitstop status`
for progress or `pitstop list` for the notes. See [hook setup and removal](docs/install.md).

## Why use a queue?

| If you normally… | What Pitstop handles |
| --- | --- |
| Keep unrelated requests in one long chat | Each new brief starts without the previous conversation. The quote comparison stays out of the email draft. |
| Open a new chat for every job | Enter the list and shared instructions once. Hooks handle the five clears and five handoffs in this example. |
| Keep a separate checklist | Each task has a saved status, note and attempt count. Inspect what finished, failed or was deferred. |
| Run a script in the background | Follow work in one interactive pane, answer questions and interrupt when needed. |
| Repeat a request for dozens of files | Load a list with one prompt template, or mix different tasks in JSON or JSONL. |

**Choose independent tasks that each fit in one context window.** For an
ongoing conversation, a summary can preserve useful context. For simultaneous
work in separate worktrees, consider `/batch`. [Compare approaches](docs/alternatives.md).

## What can I put in a queue?

- **Everyday admin** · Compare quotes, spot duplicate receipts or group items in a CSV.
- **Writing and research** · Summarize each interview, translate product descriptions or draft replies for review.
- **Software projects** · [Review pull requests](examples/pr-review.md), [migrate files](examples/type-hints.md) or [update dependencies](examples/dependency-bump.md).

Pitstop organizes the tasks. Your agent does the work with its existing tools
and permissions. Start with local copies. A fresh conversation still has
access to the same project files and project instructions.

## How does the handoff work?

After an outcome is recorded, Pitstop waits for an idle prompt, sends
`/clear`, waits for a new session ID and then sends one line like this.

```text
pitstop: next task 7a2f91ab. Run `pitstop brief` and do exactly what it says.
```

The brief comes from `.pitstop/run.json`. It includes the current prompt, task
data and shared instructions. Notes on earlier tasks stay on disk. If a later
task needs a result, save it in a shared file and name it in the brief.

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

### How is this different from queuing prompts in Claude Code?

[Queue a message in Claude Code](https://code.claude.com/docs/en/interactive-mode#queue-messages-while-claude-works)
when you want to add something to the current conversation. For example,
ask Claude to make the invitation more formal while it writes the draft.
For a separate job like checking receipts, Pitstop waits for a recorded
outcome, clears the conversation and delivers the next brief from disk.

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

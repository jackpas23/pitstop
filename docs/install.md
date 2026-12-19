# Install Pitstop for Claude Code

Use Python 3.10 or newer on Linux or macOS. Choose one installation method.

- For handoffs with no separate CLI install, use the [Claude Code plugin](#install-the-claude-code-plugin).
- With uv, run `uv tool install pitstop-queue`. If your shell can’t find the command, run `uv tool update-shell` and open a new terminal.
- In an active virtual environment, run `python3 -m pip install pitstop-queue`. Keep it active when launching Claude.

Check `pitstop --version`. The queue uses only the Python standard library.
For automatic handoffs, install [Claude Code](https://code.claude.com/docs/en/setup)
and tmux. On macOS use `brew install tmux`. On Ubuntu or Debian use
`sudo apt install tmux`. Check `tmux -V` and open `claude` once to sign in.

## Work on one long task

With the CLI installed and Claude Code signed in, run
`pitstop focus "Review the design against the checklist. Save a report."`
from the project folder. This opens one session with temporary hooks.
No separate marketplace install or `pitstop integrate` step is needed.
See [long tasks and recovery](focus.md) for limits, examples and local storage.

## Install the Claude Code plugin

On Linux or macOS, install tmux and Claude Code 2.1.292 or newer.
Check that `python3 --version` reports Python 3.10 or newer. The plugin
does not support native Windows. Claude Code may still offer it there.
If `python3` is missing, Claude Code cannot start the hook. On a supported
system, run the following commands.

```bash
claude plugin install pitstop --marketplace jackpas23/pitstop
tmux new -s work  # skip if already inside tmux
claude
```

The plugin bundles its Python hook, so this needs no `pip`, `uv`, or Pitstop
CLI install. Type `/compact` to hand off recorded text and ask Claude to
continue unfinished work. For a specific next step, type
`/pitstop:pitstop Read PLAN.md and finish the draft.` The plugin's skill is
namespaced by Claude Code. [Check what carries over](#what-compact-preserves).

Use `claude plugin details pitstop` to inspect the loaded skill and hooks.
Automatic switches are off by default as of plugin 0.1.1. To opt in, set
`auto_at` to a positive threshold such as `160000` in Claude Code's
`/config` panel and restart Claude. A switch is possible after a single
complete exchange, even on the same task. Leave it at `0` if you want to
choose when to switch. Upgrading from 0.1.0? Check for a saved override.

To remove it, run `claude plugin uninstall pitstop@jackpas23-pitstop` and
restart Claude Code. If you already use the CLI integration below, remove it
with `pitstop integrate claude --remove` before installing the plugin, so one
hook set handles each event. The plugin does not install the `pitstop` shell
command or the task queue; install `pitstop-queue` separately for those.

## Use Pitstop in your usual Claude Code command

Install the integration once for all your projects. It preserves unrelated
Claude settings and works with the ordinary `claude` executable.

```bash
pitstop integrate claude
tmux new -s work  # skip if already inside tmux
claude
```

Use `/compact` after a completed text exchange. To start from a specific
instruction, use `/pitstop Read PLAN.md and finish the draft.`

`--auto` checks recent usage before a new user turn. At 160,000 tokens, it
can hand off one complete exchange and the next request. Earlier turns,
forks and resumed sessions prevent the switch. This threshold includes cache
reads and writes. It cannot identify a new task. Use
`--auto-at 120000` to choose a different threshold, or omit both flags for
manual handoffs only. The threshold is a usage signal from Claude's transcript,
not a guarantee of remaining context. Auto handoffs require a complete prior
text exchange. Claude's own auto-compaction may still run during a long turn.
Pitstop does not block it because blocking at the context limit can fail the
active request. If the hook cannot safely hand off, Claude handles `/compact`
normally.

For just one project, run `pitstop integrate claude --scope project`
from that folder. To remove the user integration, run
`pitstop integrate claude --remove`. Add `--scope project` when removing a
project install. Restart Claude after changing settings. The integration
needs tmux for automatic clears; `pitstop chat` below starts tmux for a single
session. Pitstop stores a short private
checkpoint under `~/.local/state/pitstop/chat/` or your `XDG_STATE_HOME`.
`PITSTOP_STATE_HOME` can set a dedicated location. A broken or missing hook
exits without blocking Claude.
Reinstalling updates an unchanged Pitstop skill. An edited skill is preserved;
the command tells you if it cannot safely update or remove it.

## What `/compact` preserves

With a verified tmux pane, Pitstop keeps completed user messages and final
assistant replies in order. Each message must fit in 4,000 characters and
the entire serialized checkpoint in 10,000 bytes. If any turn is missing,
too large, or contains attachments, Pitstop lets native compaction run.
The same applies after resuming, forking or inheriting earlier context.
This avoids restarting with just the final exchange from a long conversation.

An eligible manual `/compact` skips the summary request, verifies a fresh
session, then sends one fixed continuation. **The continuation uses a model
turn.** Claude is asked to check progress, continue only unfinished work and
avoid repeating completed actions. Review the result before authorizing
anything irreversible. Files stay in the project. Raw tool results,
environment changes and shell history are outside the checkpoint.

When Claude writes its own summary, Pitstop uses the
[`PostCompact` hook](https://code.claude.com/docs/en/hooks#postcompact)
to ask Claude to continue **in the same session**. This happens once after
a successful manual compaction in a verified, idle tmux pane. Submitting
another request or leaving the session cancels a pending continuation.
Background auto-compaction never triggers this extra turn.

Pitstop shows `claude --resume <previous-session-id>` after a successful
switch when the prior session has a standard UUID. Run it in the original
directory to revisit an available transcript. Check work done since the
switch before repeating anything. Claude Code controls transcript retention.

## Start fresh without a queue

Run `pitstop chat` from the directory where you work. This starts Claude Code
in tmux and loads the bundled `/pitstop` command and its hooks for that session.
Your project and user settings stay as they were. You can skip `pitstop install`.
In the chat, enter a short instruction when you want to switch.

```text
/pitstop The client approved option B. Read the saved outline and write a short introduction.
```

Claude Code stops the current prompt locally. Pitstop waits until the pane
is idle, sends `/clear` and checks that Claude has a new session ID. A
session-start hook supplies the handoff text and Pitstop submits a fixed
request to follow it. Your instruction is never typed into a shell.
The temporary note is removed from Pitstop’s state at delivery.
Claude Code can still retain session history according to its own settings.

Use text only. Name files directly if you want Claude to read them again.
Save important decisions first. This skips the summary request and starts
new work, which uses your Claude account. With a complete checkpoint, a manual
`/compact` also starts a Pitstop handoff. Otherwise Claude can summarize the
conversation and continue in place. Use `pitstop chat --auto` for proactive
turn-boundary handoffs.

If the command is missing, start a new session with **`pitstop chat`**. Check `claude --version` and `pitstop --version`.
This flow was tested with Claude Code 2.1.352. It needs local plugins and
command hooks enabled. Wait for the handoff to finish before typing again.
A running task queue has its own handoffs, so finish it first.

## Use your usual Claude Code launcher

Both commands start `claude` by default. If you use a wrapper, substitute
its executable name or absolute path.

```bash
pitstop chat --launcher /path/to/your/launcher
pitstop run --launcher /path/to/your/launcher  # after preparing a queue
```

The launcher must be an executable that forwards arguments to Claude Code.
If you use a shell alias or function, pass the executable it calls or put
its options in a wrapper script. Pitstop runs the program directly. For
chat, it passes `--plugin-dir` and leaves `--settings` to your launcher.
For queues, it passes the initial prompt. The chat and direct integration hooks
use the absolute Python interpreter that installed Pitstop, so wrappers may
set their own `PATH`.

## Your first queue

```bash
pitstop demo
cd pitstop-demo
pitstop list
```

You can stop here to explore the six sample jobs offline. The new folder
contains fictional files, a queue and local hooks. It leaves any existing
`pitstop-demo` folder intact.

When you’re ready, run `pitstop run`. It opens Claude Code in the current
tmux pane or creates a tmux session, then asks Claude to run `pitstop start`.
Review the folder, hooks and tool requests before approving them. Your usual
Claude Code permissions apply. Only this step needs model access.

In a second terminal in the same folder, check `pitstop status` for progress
or `pitstop list` for notes. To stop the agent, use the usual Claude Code
interrupt controls. Check the current state before attempting to resume.

## Customize a queue

Use one setup command per new folder. Preview a list with `--dry-run`
before saving. Setup writes `.pitstop/run.json` and merges hooks into
`.claude/settings.local.json`. It refuses to replace an existing queue.

| Input | Example |
| --- | --- |
| Tasks typed directly | `pitstop setup -t "Translate invite.txt" -t "Find duplicates in receipts.csv"` |
| One task per line | `pitstop setup todo.txt` |
| Markdown checklist | `pitstop setup checklist.md --dry-run` |
| Filenames, one per line | `pitstop setup names.txt --prompt-template "Summarize {item}"` |
| Structured data | `pitstop setup tasks.json --briefing "Use one sentence."` |
| A script or pipeline | `find notes -name '*.md' \| pitstop setup - --prompt-template "Proofread {item}"` |
| Shared instructions | `pitstop setup jobs.jsonl --briefing-file style.md` |

For plain lists, blank lines and lines starting with `#` are ignored.
If the list contains Markdown checkboxes, only unchecked items such as
`- [ ] Draft a reply` are queued. Checked items and surrounding prose
are skipped. Keep one task per line. In a template, `{item}` expands to
each line. With `--dry-run --json` you can inspect the prompts and metadata
before writing any files.

Use JSON for different tasks with different inputs. Each object needs
a title and prompt. Other fields become task data. JSONL takes one object
per line. See the [sample manifest](../examples/everyday/tasks.json).

```json
[
  {"title": "Translate", "prompt": "Translate the invitation into Spanish.", "file": "invite.txt"},
  {"title": "Receipts", "prompt": "Check for duplicate receipts.", "file": "expenses.csv"}
]
```

Add tasks to a prepared queue with `pitstop load more.txt` or
`pitstop add "Reply" --prompt-file reply.md`. Review `pitstop list` before
`pitstop run`. For a dashboard, read `pitstop status --json` and
`pitstop list --json`. Keep task data and notes private.

## Upgrading

Run `uv tool upgrade pitstop-queue` or, in your virtual environment,
`python3 -m pip install --upgrade pitstop-queue`. If you already installed
hooks with 0.1.8, repeat `pitstop install` **in the original scope**.
For example, `pitstop install --scope local` changes the old
`python3 -m pitstop.hook` command to `pitstop hook` so it uses the
installed CLI’s Python. Restart Claude Code to load changed settings.

## Wiring the hook

```bash
pitstop install                  # .claude/settings.json      (committed)
pitstop install --scope local    # .claude/settings.local.json (ignored)
pitstop install --scope user     # ~/.claude/settings.json     (every project)
```

Choose one scope. Installing adds one command to four events and leaves the rest of the file untouched.
It is idempotent, and `pitstop uninstall` removes only the entries it added.

| Event | Why |
|---|---|
| `Stop` | The agent finished a turn; the previous task may have settled |
| `SessionStart` | A new session id is how a completed `/clear` announces itself |
| `UserPromptSubmit` | Cheap retry for a transition the terminal was not ready for |
| `PreToolUse` | Same, at the next tool call |

The hook exits 0 on every failure and records the error in the run file. A
broken pitstop must never stop the agent that hosts it.

## Checking it

After `pitstop init`, ask Claude Code to run the following from the project
directory. Add `--scope local` or `--scope user` if you used that scope at
install time. A standalone shell may fail the pane ownership check because it
is outside the agent process tree.

```bash
pitstop doctor
```

Each precondition is checked separately so a failure names its own cause:

```
ok    tmux pane owns this agent     pane %38, cli pid 2712388
ok    agent process is live         pid 2712388
ok    prompt is readable            idle and empty
ok    hook installed                .claude/settings.json
ok    run file present              /home/you/project/.pitstop/run.json
ok    run file readable             phase running, 40 tasks
```

## tmux

pitstop drives `/clear` by typing it into the agent's pane, so the agent has to
be running inside tmux:

```bash
tmux new -s work
claude
```

To start an existing queue manually, ask Claude to run `pitstop start` and follow the brief.

Outside tmux everything except the automatic lap still works. The queue, the
briefs and settling tasks all behave normally; you just clear the context
yourself between tasks.

## Monitor a queue from an MCP client

[Connect the optional read-only MCP server](mcp.md) to check progress
without installing hooks or sharing task text. The client starts the server
for one project you choose.

<a id="read-a-handoff-in-codex-or-gemini-cli"></a>

## Read a handoff with Pitstop Brief

Pitstop Brief brings one queue assignment or a paused Focus checkpoint into
a second agent on the same machine. It works on macOS and Linux with
Python 3.10+ and `pitstop-queue` 0.3 or newer on your PATH. If you already
have the CLI, check with `pitstop --version`. Otherwise run
`uv tool install pitstop-queue`. Reading a brief needs no tmux session.

Choose the client that will read the handoff.

| Client | Install |
| --- | --- |
| Codex CLI | Install the plugin below or use the standalone skill with `npx skills add jackpas23/pitstop --skill pitstop-brief -a codex`. Choose one. |
| Gemini CLI | `gemini extensions install https://github.com/jackpas23/pitstop --ref main` |
| Claude Code | Included with the [Claude Code plugin](#install-the-claude-code-plugin) from 0.2.0 as `/pitstop:pitstop-brief`. |
| GitHub Copilot CLI | Install the plugin below. |
| Grok Build | Review the [skill and helper](../skills/pitstop-brief/) first. Run `grok plugin install jackpas23/pitstop --trust` and check `grok plugin details pitstop-brief` for one skill. |

For Codex CLI, run these commands.

```bash
codex plugin marketplace add jackpas23/pitstop
codex plugin add pitstop-brief@pitstop-tools
codex plugin list --marketplace pitstop-tools
```

For GitHub Copilot CLI, run these commands.

```bash
copilot plugin marketplace add jackpas23/pitstop
copilot plugin install pitstop-brief@pitstop-tools
copilot plugin list
```

Look for `pitstop-brief` in the enabled plugins. Both clients use the
project's own marketplace and load one read-only skill. Codex displays
the qualified skill name `pitstop-brief:pitstop-brief`. The Claude Code
hooks stay with the separate Claude plugin.

Grok Build installs the skill directly from GitHub. The helper reads
local Pitstop state through the CLI and needs no network access or
credentials. It does not register hooks or an MCP server.

Open the project that owns the queue and ask, “Use pitstop-brief to show
my current assignment.” For interrupted work, get the ID with
`pitstop focus --list` and ask, “Use pitstop-brief for Focus ID
`0123456789ab`. What was verified and what still needs checking?”
Replace the example ID with yours.

The helper filters the CLI output locally. A paused checkpoint includes
the goal, correction, saved facts, latest result and next step. Active
Focus tasks show only their ID and status. During a pending automatic
queue switch the helper withholds the next assignment. It refuses output
above 10,000 UTF-8 bytes to avoid dropping part of an instruction.
The receiving agent can send the displayed brief to its model provider.
Review the [privacy notes](../PRIVACY.md) before switching clients.

To remove the Codex plugin run `codex plugin remove pitstop-brief@pitstop-tools`
and then `codex plugin marketplace remove pitstop-tools`.
To remove the standalone skill use `npx skills remove pitstop-brief -a codex`
in the same project or `gemini extensions uninstall pitstop-brief`. For
Copilot CLI run `copilot plugin uninstall pitstop-brief@pitstop-tools`
and then `copilot plugin marketplace remove pitstop-tools`. For Grok Build
run `grok plugin uninstall pitstop-brief`. These commands
leave the source queue and checkpoints intact.

## Other agents

`PITSTOP_AGENT_NAMES` sets which executables count as an agent CLI. The default
covers `claude`, `codex`, `gemini`, `opencode`, `crush` and `amp`.

```bash
export PITSTOP_AGENT_NAMES=claude,my-agent
```

Your harness also needs hooks that fire on turn end and session start, and a
`/clear` equivalent. If the clear command differs, that is currently a one-line
change in `machine.CLEAR_COMMAND`; a config key is on the list.

## Uninstalling

```bash
pitstop uninstall
python3 -m pip uninstall pitstop-queue
```

For a uv installation, remove the package with `uv tool uninstall pitstop-queue` instead of pip.
Match the scope you installed, for example `pitstop uninstall --scope local`.
The queue and notes remain in `.pitstop/`. Archive or delete that directory
only when you no longer need the run.

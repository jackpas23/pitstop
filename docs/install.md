# Installing

```bash
pip install pitstop-queue
```

Use Python 3.10+ on Linux or macOS. Install in an active virtual environment
and start Claude Code from that same environment. The hook runs
`python3 -m pitstop.hook`, so putting only the `pitstop` executable on PATH
(for example via an isolated tool install) can leave the hook unable to import
the package. Check with `python3 -c "import pitstop"` before starting Claude.
The queue itself has no third-party Python dependencies.

## Wiring the hook

```bash
pitstop install                  # .claude/settings.json      (committed)
pitstop install --scope local    # .claude/settings.local.json (ignored)
pitstop install --scope user     # ~/.claude/settings.json     (every project)
```

This adds one command to four events and leaves the rest of the file untouched.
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

Outside tmux everything except the automatic lap still works. The queue, the
briefs and settling tasks all behave normally; you just clear the context
yourself between tasks.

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

Match the scope you installed, for example `pitstop uninstall --scope local`.
The queue and notes remain in `.pitstop/`. Archive or delete that directory
only when you no longer need the run.

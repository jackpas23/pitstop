# Installing

```bash
pip install pitstop-cli
```

Zero dependencies, Python 3.10+.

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
pip uninstall pitstop-cli
rm -rf .pitstop
```

# Keep one Claude Code task moving across context windows

Use Focus when later steps depend on earlier work. A report might need the
reference from the first invoice, a corrected amount from a second file and
the shipping rule from a third. You can give Claude one goal and come back
to a record of what it did.

## Start

[Install the CLI](install.md) on Linux or macOS with Python 3.10+, tmux and
a signed-in Claude Code. From a trusted project folder, run one command.

```bash
pitstop focus "Check every invoice against corrections.csv. Save discrepancies to review.md. Do not pay or send anything."
```

Give the goal in your own words. Claude decides where to checkpoint. You
can also specify milestones when order matters. Focus opens Claude with a
temporary plugin and leaves existing settings alone. Normal permissions
and model charges apply. To detach and come back,
start inside a tmux session you control. Keep the launcher running. For a
custom Claude Code executable, use `--launcher /path/to/launcher`.

Other examples include reviewing a migration file by file while preserving
compatibility decisions, or drafting a research report chapter by chapter
against the same source list. Put exact constraints in your original goal
and point to files for detailed requirements.

## Check or resume

From the same folder, run `pitstop focus --list`. Substitute the displayed
ID below.

```bash
pitstop focus --status ID
pitstop focus --status ID --json
```

You can inspect a running task from another terminal. To take over, interrupt
Claude or send your own message. Focus pauses. Check the results on disk
and the counts of any tool calls since the last saved step. Exit that Claude
session before resuming. Choose one of these commands.

```bash
pitstop focus --resume ID
pitstop focus --resume ID --note "The reference on row 8 is correct. Leave that row alone."
```

A resume starts a new Claude session from the saved record. A note replaces
the previous resume note and keeps the original goal. A task marked complete
cannot be restarted by accident. To remove its checkpoint, use
`pitstop focus --forget ID`. Project files and Claude transcripts remain.

## How a milestone works

1. Claude receives the goal, constraints, saved facts, recent results and next action.
2. Claude works on one milestone and ends its update with a structured
   `PITSTOP` line. Pitstop checks the step number, fields and size, then
   saves the reported result and any changed facts. A later value for the
   same fact key replaces its earlier value.
3. Below the threshold, Claude receives a [Stop hook continuation](https://code.claude.com/docs/en/hooks#stop-decision-control)
   in the current conversation. At or above the threshold, Pitstop can
   clear the verified idle tmux pane, restore the checkpoint and send one
   fixed continuation. This skips the model request to summarize the
   previous transcript. The goal and tool content never become
   terminal keystrokes. If usage is unavailable, the conversation stays in place.
4. If Claude auto-compacts during a turn, a [SessionStart hook](https://code.claude.com/docs/en/hooks#sessionstart)
   returns the saved checkpoint alongside Claude’s summary. It never injects
   an extra user turn for that event.

## How Focus avoids waiting for a summary

The usual threshold is **120,000 recent input tokens** including cached
input. When you launch Pitstop with a smaller [Claude auto-compact window](https://code.claude.com/docs/en/model-config#set-the-auto-compact-window)
in `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, Focus caps the threshold at 60% of
that window. With both the window and `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`
set, it also caps the threshold at 80% of the requested trigger. For
example, a 120,000-token window gives a 72,000-token threshold at 95%.
These estimates leave room for another tool result. They only use the
launch environment. An explicit `--auto-at` takes precedence.

During a long step, a [tool hook](https://code.claude.com/docs/en/hooks#posttooluse)
can remind Claude once to checkpoint when recent usage reaches the threshold.
Only a completed milestone with matching usage can trigger a refresh. A
large tool response can still fill the context in one turn. Focus leaves
[native recovery](https://code.claude.com/docs/en/hooks#precompact) enabled
because blocking it at the context limit can fail the request.

Choose a smaller budget for a trial. This example pauses after at most
three reported milestones and checks for a refresh at 70,000 tokens.

```bash
pitstop focus "Review this change against PLAN.md. List outstanding risks." --max-steps 3 --auto-at 70000
```

The default is **12 milestones per launch**, configurable from 1 to 100.
This bounds milestone continuations. A single step can still use multiple
tools, turns and compactions. Model, runtime and permission limits still
apply. Each resume has a new budget. An invalid report, repeated progress,
a request for input or outstanding background work pauses automation.

## What survives

**Does Pitstop search past conversations?** Focus reads the task's local
JSON file and [selects fields by fixed rules](../src/pitstop/focus.py).
There is no vector index, embedding service or semantic search. The saved
history can grow without putting every step back into the model's context.
In an ongoing session Claude still sees the current conversation. After
native compaction Claude also has its own summary.

The working brief is bounded to 9,500 UTF-8 bytes. It prioritizes the goal,
latest user correction, facts and next action, then includes up to six recent
outcomes that fit. The full step history remains available through
`--status ID --json`. Goal, correction and cumulative facts have separate
limits of 2,400, 800 and 3,000 JSON bytes. Keep long evidence in project files.

For example, if step one records a currency as a fact, it survives step
100 unless a later milestone changes it. A comment that only appears in
the first result falls out of the recent list. To use it later, review
`pitstop focus --status ID --json` and include it in a resume note, or
reference a file Claude can read. Tool counts describe unfinished work
without storing the original arguments or output.

Claude reports the results. Pitstop cannot verify that a payment, upload or
other external action occurred exactly once. In particular, a process can
stop after a tool call but before the report. Verify external state before
resuming. Tool activity counts can flag an unfinished step but cannot
reconstruct tool output or shell state.

Checkpoints are local to the project path. Their default location is
`~/.local/state/pitstop/focus/ID/task.json`. An absolute
`PITSTOP_STATE_HOME` or `XDG_STATE_HOME` changes the base directory.
Keep checkpoints and transcripts private. See [privacy](../PRIVACY.md)
and [the independent live check](benchmark.md#one-task-across-context-windows).

# When to clear Claude Code context between tasks

## When one task outgrows the context window

Use [`pitstop focus`](focus.md) when later steps depend on earlier results.
For example, the last step of a reconciliation needs the invoice ID from
the first file and the correction from the second. Focus saves those facts
when Claude reports them. At a milestone over the threshold, it can refresh
the session without asking Claude to summarize the transcript. A queue
works best when each job has its own inputs.

## Can Pitstop replace `/compact`?

If you know the decision and the next step, yes. Run
`pitstop integrate claude` once and use `/compact` in your usual Claude
Code session inside tmux.
When all recorded text exchanges fit the checkpoint, Pitstop carries them into
a fresh session and asks Claude to continue unfinished work. An incomplete or
oversized history uses native compaction. After a successful manual summary,
Pitstop asks Claude to continue in the same session. For a specific handoff, use
`/pitstop Keep the approved price of $84. Read email.txt and draft the reply.`
The new session can continue in the same project or work on another task.

If you need Claude to infer which tradeoffs mattered, `/compact` keeps a
summary. If the next step needs exact details, save a document and point
the new session at it. Shared files and project instructions remain accessible.
[Set up the slash command](install.md#start-fresh-without-a-queue).

| Workflow | Where the next task starts | A good fit |
| --- | --- | --- |
| [Queued message](https://code.claude.com/docs/en/interactive-mode#queue-messages-while-claude-works) | The current conversation, sometimes in the same turn | A follow-up instruction that needs the existing context |
| Native `/compact` | A summary of the current conversation | One problem that needs decisions spread across many turns |
| [`pitstop focus`](focus.md) | A checkpoint with the goal, facts and next action | A long task with verifiable milestones that you want Claude to continue automatically |
| `/clear` | A fresh session with project memory | A manual switch to unrelated work |
| `/pitstop` | Your handoff text in a new session | An immediate switch without a queue or a summary request |
| Direct Pitstop `/compact` | Completed text exchanges within the checkpoint budget | Continue unfinished work when the exchanges fit and important tool results are saved |
| Pitstop `--auto` | Last exchange and next request in a new session | A proactive switch at a user-turn boundary |
| Pitstop queue | The next brief from disk in the same tmux pane | Independent tasks you want to watch, pause or correct in order |
| `claude -p` in a loop | A new process per invocation | Scriptable jobs with well-defined inputs |
| `/batch` | Separate worktrees | A large Git change that can run in parallel |
| Subagents | Their own context, returning results to the parent | Research or review that feeds one conversation |

See the [Claude Code command reference](https://code.claude.com/docs/en/commands)
and [guidance on clearing between tasks](https://code.claude.com/docs/en/costs).

## What you save between unrelated tasks

Imagine checking 25 unrelated invoices. You need the same review rules each
time. Carrying the details of the first 24 invoices into the last review can
waste input tokens and mix up customers. A manual clear removes the history
but leaves you responsible for the next 24 prompts and the checklist.

Pitstop gives each invoice its own brief and the same review rules. You can
keep all 25 results on disk without asking Claude to read them again.
Compared with compacting at every switch, this also avoids waiting for 24
summary requests. A long chat might compact far less often. Measure that
baseline separately, including the time spent fetching each new brief.

## Keeping a decision across a clear

If you decide that every migrated file needs a particular check, put it in
the standing briefing. If the checks generate a shared report, give the
agent a file path to read or update. Pitstop records task notes, but it
doesn't replay the earlier conversation or attach old notes to each brief.

When the next step depends on reasoning you haven't written down, keep
working in the current conversation. Use `/compact` if you need room.
For a manual switch, run `/clear` and open the next task yourself.

## Running a loop without tmux

For read-only, self-contained reviews, a shell loop may be enough.

```bash
while IFS= read -r file; do
  claude -p "Review $file for missing type hints." </dev/null || break
done < files.txt
```

Each invocation starts fresh. Decide how to save results and where to
restart if a call fails. Pitstop keeps the queue, notes and cursor on disk
and leaves you at an interactive prompt. See [the file-by-file example](../examples/type-hints.md).

## Running tasks in parallel

Use [parallel agents](https://code.claude.com/docs/en/agent-teams) for
coordinated work, `/batch` for independent changes in Git worktrees, or
[subagents](https://code.claude.com/docs/en/sub-agents) to bring results back
to the current conversation. For larger scripted jobs, consider
[workflows](https://code.claude.com/docs/en/workflows).

Pitstop has one active task per queue. You can follow it in a single pane
and adjust the instructions for later tasks. See [the design tradeoffs](design.md).

## Can I turn off auto-compaction?

Claude Code supports `DISABLE_AUTO_COMPACT=1 claude`, but a single large task
can then reach the context limit. Pitstop's opt-in `--auto` mode can clear
before the next user turn after one complete exchange. It leaves Claude's in-flight auto-compaction as a
fallback. The queue only clears after an outcome is recorded and another task
remains.

[Claude Code environment variables](https://code.claude.com/docs/en/env-vars)
describe the setting. [Measure your own run](benchmark.md) before assuming
the change will save time or tokens.

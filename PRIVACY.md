# Pitstop privacy

Pitstop runs on your machine. Its Claude Code hooks keep a local checkpoint
of completed user text and assistant replies, up to 10,000 serialized bytes.
Tool outputs are excluded. With automatic handoffs enabled, the hooks also
read recent token usage from Claude's local transcript. That option is off
by default. A successful handoff starts a Claude turn using your account.
After manual native compaction, Pitstop hashes the session ID and summary
to recognize duplicate events. It saves the digest locally. The continuation
is a fixed instruction sent to the same Claude session.
Pitstop removes the pending handoff at delivery. It keeps a bounded
checkpoint for the active session. Normal session exit removes it. An
interrupted process can leave local state behind. Avoid pasting secrets.
The old Claude transcript remains governed by Claude Code's own settings.

An explicit [Focus session](docs/focus.md) keeps a separate, persistent
checkpoint under `~/.local/state/pitstop/focus/ID/` by default. It contains
your goal and resume note, project path, session IDs, reported results,
facts, next steps, tool counts and recent token counts. Its hooks use the
latest matching Claude transcript entry for usage. They discard raw tool
arguments and output. Claude can still include sensitive text in a progress
report. Avoid secrets in prompts, reports and shell history. Exit the session
and use `pitstop focus --forget ID` to delete the saved checkpoint and
temporary session data left by an interrupted launcher. Empty lock files
can remain.
Claude's transcripts and any project files have their own lifetimes.

Pitstop Brief runs the local CLI in the project you choose. Its helper reads
the current queue brief or filters a Focus status report in memory. The
displayed data enters the receiving agent's context and may go to that
agent's model provider. Check the project and client before sharing a brief.

Pitstop's task queue stores briefs, status and results in `.pitstop/run.json`
inside the folder where you start it. Those files can contain your work. Keep
the folder private or remove the run when you no longer need it.

Pitstop does not send data to a Pitstop server and has no built-in analytics or
telemetry. Claude Code still sends prompts to the model provider under your
Claude account and settings. For the exact local paths and removal commands,
see the [install guide](docs/install.md).

## Optional MCP queue reader

The MCP server only runs when you configure a client to start it. It reads
one selected project's local queue on each request. By default the client
receives counts, phase and handoff status. Adding `--include-brief` also
lets that client request the current title and prompt. As the queue moves
forward, a later request can see a different task. The client can keep
results or forward them to its model provider. Choose a trusted project and
client and keep secrets out of task text. Remove the server entry and stop
the process to end access.

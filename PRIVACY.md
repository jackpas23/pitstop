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

Pitstop's task queue stores briefs, status and results in `.pitstop/run.json`
inside the folder where you start it. Those files can contain your work. Keep
the folder private or remove the run when you no longer need it.

Pitstop does not send data to a Pitstop server and has no built-in analytics or
telemetry. Claude Code still sends prompts to the model provider under your
Claude account and settings. For the exact local paths and removal commands,
see the [install guide](docs/install.md).

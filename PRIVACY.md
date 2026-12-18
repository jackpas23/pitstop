# Pitstop privacy

Pitstop runs on your machine. Its Claude Code hooks receive the last complete
text exchange from hook events and read recent token usage from Claude's local
transcript. They use those details only to prepare a bounded handoff when you
ask for one, or when an enabled automatic threshold is reached. Pitstop writes
the handoff under your local state directory and removes it after delivery.
The old Claude transcript remains governed by Claude Code's own settings.

Pitstop's task queue stores briefs, status and results in `.pitstop/run.json`
inside the folder where you start it. Those files can contain your work. Keep
the folder private or remove the run when you no longer need it.

Pitstop does not send data to a Pitstop server and has no built-in analytics or
telemetry. Claude Code still sends prompts to the model provider under your
Claude account and settings. For the exact local paths and removal commands,
see the [install guide](docs/install.md).

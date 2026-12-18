---
name: pitstop
description: Start fresh with one instruction. Save important details to a file first.
argument-hint: "Read PLAN.md and finish the draft"
disable-model-invocation: true
metadata:
  internal: "true"
---

The Pitstop hook normally handles this command locally. If you see this text,
the hook did not run. Leave the conversation and files untouched. Tell the user
to start `pitstop chat` or run `pitstop integrate claude` and launch Claude
inside tmux. Then retry the command.

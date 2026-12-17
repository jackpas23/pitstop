# Six tasks in one folder

The files in this folder are fictional. Each task has a short prompt and a
filename in [tasks.json](tasks.json). The prompts work independently and
the queue runs in order. These are example answers for comparison.

| Input | What to ask | One possible note |
| --- | --- | --- |
| [Printer quotes](quotes.csv) | Which printer is cheapest for Friday? | Oak Print costs $84 delivered. River Press arrives late. |
| [Meeting notes](meeting.md) | Who owns the next action? | Maya will book the hall by Tuesday. |
| [Expenses](expenses.csv) | Which receipt appears twice? | R-104 repeats a $38 train ticket. |
| [Invitation](invite.txt) | Translate the invitation into Spanish. | ¡Ven a cenar el viernes! |
| [Email](email.txt) | Draft a reply with both pickup times. | Can you come at 2 or 4 pm? |
| [Shipping change](shipping.diff) | What changes for a $50 order? | The order now gets free shipping. |

## Run the example

Copy this folder to a new directory or open `examples/everyday` in a checkout.
Open a tmux pane in the copy. With the [Pitstop environment](../../docs/install.md)
active, run the following commands there. The hooks and run state stay in
that directory. No Git commands are needed.

```bash
pitstop install --scope local
pitstop init --briefing "Read the file in the task data. Leave it unchanged. Save your answer as a one-line note. Never send messages."
pitstop load tasks.json
pitstop list
claude
```

At the Claude Code prompt ask it to **run `pitstop start` and follow the
brief**. This uses your Claude Code account and can consume tokens. Review
permission requests and inspect the results.

In another shell in the same directory, run `pitstop status` and
`pitstop list`. A successful uninterrupted run ends with six done tasks,
five laps and six notes. You can inspect the queue without starting Claude
by stopping after `pitstop list`.

To remove the hooks, run `pitstop uninstall --scope local`. The recorded
prompts, file names and notes remain in `.pitstop/`. Keep that folder private.

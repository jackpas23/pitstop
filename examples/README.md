# What can you queue in Claude Code?

A queue works best when each item can be finished on its own. Use a different
prompt for each job, or apply the same prompt to a whole list.

## A mixed to-do list

[Run the six-task example](everyday/) with sample quotes, meeting notes,
a CSV expense report, an invitation, a draft email and a code change.
The [JSON file](everyday/tasks.json) pairs each task with one input.
A folder of text files is enough.

## One job across many inputs

In a fresh folder with interview transcripts, use one standing instruction
and one template. Start Claude Code after [installing the hook](../docs/install.md)
in the same folder.

```bash
pitstop init --briefing "Use only the current transcript. Preserve the original."
printf '%s\n' interview-1.txt interview-2.txt | pitstop load - \
  --prompt-template "Read {item}. Save three takeaways in {item}.summary.md."
pitstop list
```

Ask Claude to run `pitstop start` and follow the brief. Each task produces
a separate output. Here are other prompts for the same pattern.

| Give one per line | Prompt template |
| --- | --- |
| Class notes | Turn {item} into five revision questions in {item}.quiz.md. |
| Product descriptions | Translate {item} into French in {item}.fr.md. Preserve the product names. |
| Support requests | Draft a reply in {item}.draft.md. Flag anything that needs a human decision. Do not send. |
| Event programs | Extract the date, location and accessibility details from {item}. Mark missing fields unknown. |
| CSV exports | Count rows with missing IDs in {item}. Save the count in the task note. |

Treat prompts and task lists as instructions. Review imported content before
giving it to your agent. For work that needs a comparison across all inputs,
give one task the full set, or save the intermediate results as files.

## Software projects

- [Review pull requests](pr-review.md)
- [Add type hints file by file](type-hints.md)
- [Update a dependency across repositories](dependency-bump.md)

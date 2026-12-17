# Review a backlog of pull requests

```bash
gh pr list --state open --json number,title \
  --jq '.[] | {title: ("PR #" + (.number|tostring) + " " + .title), prompt: ("Review PR #" + (.number|tostring) + " with `gh pr diff`. Comment on correctness bugs only. Post with `gh pr review --comment`."), number: .number}' \
  > prs.jsonl

pitstop init --briefing "Correctness bugs only. No style, no nits. If the diff is clean, say so and move on."
pitstop load prs.jsonl
pitstop start
```

A review is the worst possible thing to carry across a context: the last five
diffs you read are pure noise against the one in front of you, and worse, they
bias it. A fresh context per PR is not just cheaper, it is a better review.

The notes become the audit trail:

```bash
pitstop list --json | jq -r '.[] | "\(.status)\t\(.title)\t\(.note)"'
```

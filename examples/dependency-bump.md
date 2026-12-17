# Apply the same change across many repositories

```bash
pitstop init --briefing "$(cat <<'BRIEF'
For each repository: branch, make the change, run the test suite, open a PR.
If the test suite fails for a reason unrelated to the change, defer with the failure.
Never merge. Never force-push.
BRIEF
)"

cat repos.txt | pitstop load - --prompt-template \
  "In {item}: bump the pinned requests version to >=2.32, run the suite, open a PR titled 'deps: bump requests'."

pitstop start
```

Thirty repositories is thirty clones, thirty test runs and thirty diffs. Under
one context that is a guaranteed compaction loop, and the constraint that
matters most here — *never merge* — is exactly the kind of standing instruction
that gets summarised out.

In the run file it is re-read at every single task.

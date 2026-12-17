# Add type hints, one file at a time

The classic case. Two hundred files, each a small independent edit, and an
agent that starts strong and is visibly degraded by file thirty.

```bash
pitstop init --briefing "$(cat <<'BRIEF'
Work on exactly one file per task. Do not edit any other file.
Run `mypy <file>` before marking the task done, and paste the result in the note.
If a file needs a change outside itself to typecheck, defer it with that reason.
BRIEF
)"

git ls-files 'src/*.py' | pitstop load - --prompt-template \
  "Add complete type hints to {item}. Run mypy on it. Do not touch any other file."

pitstop start
```

The glob is `src/*.py` and not `src/**/*.py` on purpose. In git's default
pathspec a `*` already matches `/`, so `src/*.py` finds every Python file at
any depth, while `src/**/*.py` requires at least one directory and silently
skips the files sitting directly in `src/`. Check what a pattern returns
before you queue from it: `git ls-files '<pattern>' | wc -l`.

Each task gets a fresh context holding one file and the briefing. Nothing from
file 1 is in the window when file 200 is worked, which is the point. None of it
was relevant and all of it was costing you.

Deferred files collect the real work:

```bash
pitstop list --status deferred
```

Those are the ones that need a cross-file decision, which is exactly the set a
compaction-driven run would have silently guessed at.

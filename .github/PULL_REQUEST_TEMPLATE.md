## What this changes

<!-- The behaviour that is different afterwards, in a sentence or two. -->

## Why

<!-- What broke, or what was awkward. If something failed, the output of it. -->

## Checks

- [ ] A test fails without this change and passes with it
- [ ] `python -m pytest` passes, including the tmux suites rather than skipping them
- [ ] `ruff check src tests benchmarks assets` and `ruff format --check` are clean
- [ ] If it touches `terminal.py`, the real-tmux integration tests still pass
- [ ] No test leaves a process running

<!--
Two things worth knowing before you spend time:

`CONTRIBUTING.md` asks for the failing test first, confirmed failing for the
reason you expect. A test written after a fix proves the fix compiles.

Nothing may send Enter without first confirming the typed text rendered. That
invariant is why this is safe to install, and a change that bypasses it will be
asked to put it back.
-->

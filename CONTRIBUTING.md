# Contributing

## Running the tests

```bash
python -m venv .venv && .venv/bin/pip install -e . pytest pytest-cov ruff
.venv/bin/python -m pytest
.venv/bin/ruff check src tests benchmarks assets
```

The suite has no network and no model. Three parts of it touch real things:
`test_tmux_integration.py` runs a private tmux server, `test_end_to_end.py`
drives a stand-in agent through one, and `test_durability.py` spawns real
processes to exercise the file lock. All skip cleanly where tmux is absent.

CI holds coverage at 90% and fails if any test leaves a `pitstop.waiter`
process running. Both gates exist because both were broken once.

## What a good change looks like

**Tests come first and must fail first.** Write the failing test, confirm it
fails for the reason you expect, then fix it. A test written after a fix proves
the fix compiles, not that the bug is gone.

**A test measures one thing and its name says which.** `test_enter_is_never_sent_when_the_text_does_not_render`
is a better name than `test_send_timeout`, because the first one tells you what
breaks for a user when it goes red.

**Assertions must measure what they claim.** An early version of
`test_list_filters_by_status` asserted `"b" not in output`, which quietly
collided with hex task ids and failed for a reason that had nothing to do with
filtering. Prefer distinctive fixtures over substrings that could match
anything.

**Comments explain why, not what.** The code says what it does. Say why it does
it that way, and what broke when it did not.

## Touching the terminal module

This is the only code that types into a terminal, so changes there need the
real-tmux integration tests, not just the fakes in `test_terminal.py`. The
fakes encode a belief about how tmux behaves; the integration tests check that
belief against tmux.

Never add a path that sends Enter without first confirming the typed text
rendered. That invariant is the reason this is safe to install.

## The suite must leave nothing behind

`hook.main` spawns a detached waiter by design. A test that calls the real
hook therefore spawns a real one, and two were once found still alive after a
suite had finished, polling temp directories that had been deleted.

An autouse fixture in `conftest.py` replaces the spawn for every test and
returns the generations it would have started. One test opts back out and
exercises the real detached path against a run that does not exist. If you
add a test that needs the real spawn, make sure it ends.

## Reporting a bug

`pitstop doctor --json` and the contents of `.pitstop/run.json` with anything
sensitive removed. The run file's `history` is a bounded log of recent
transitions and usually says exactly where a lap stalled.

## Images in the README

They must use absolute `raw.githubusercontent.com` URLs, not repository-relative
paths. GitHub resolves a relative path fine; PyPI renders the same README on the
project page and cannot, so a relative image is a broken image on every release
page. That shipped once, in 0.1.4.

A test asserts it, because the mistake is invisible on the surface where it is
written and only visible on the one where it is read.

# Contributing

## Running the tests

```bash
python -m venv .venv && .venv/bin/pip install -e . pytest ruff
.venv/bin/python -m pytest
.venv/bin/ruff check src tests
```

The suite is fast and has no network, no model and no sleeps worth noticing.
`tests/test_tmux_integration.py` runs a private tmux server and skips cleanly
where tmux is absent.

## What a good change looks like

**Tests come first and must fail first.** Write the failing test, confirm it
fails for the reason you expect, then fix it. A test written after a fix proves
the fix compiles, not that the bug is gone.

**A test measures one thing and its name says which.** `test_enter_is_never_sent_when_the_text_does_not_render`
is a better name than `test_send_timeout`, because the first one tells you what
breaks for a user when it goes red.

**Assertions must measure what they claim.** An early version of
`test_list_filters_by_status` asserted `"b" not in output` — which quietly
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

## Reporting a bug

`pitstop doctor --json` and the contents of `.pitstop/run.json` with anything
sensitive removed. The run file's `history` is a bounded log of recent
transitions and usually says exactly where a lap stalled.

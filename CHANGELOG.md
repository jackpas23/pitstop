# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - unreleased

First release.

### Added
- Durable task queue with pending, active, done, deferred and failed states,
  stored in `.pitstop/run.json` with atomic writes and cross-process locking.
- The lap: settle a task, `/clear` the context, resume with a pointer to the
  next brief. Driven entirely by harness hooks.
- Terminal ownership proof: the pane process must be an ancestor of the agent
  process, with pid-reuse detection via `/proc` start ticks.
- Two-phase send that confirms typed text rendered before pressing Enter, so a
  partial line can never be submitted.
- `pitstop` CLI: `init`, `add`, `load`, `start`, `brief`, `done`, `defer`,
  `fail`, `status`, `list`, `reset`, `install`, `uninstall`, `doctor`.
- Bulk loading from JSON, JSONL, or plain lines with `--prompt-template`.
- Idempotent hook installer that preserves unrelated settings and hooks.
- Portable process reader: `/proc` on Linux, `ps` on macOS, one record for
  both. The two are cross-checked against each other on Linux.
- 145 tests, including real-tmux integration tests.

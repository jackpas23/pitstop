# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The Claude Code plugin and Pitstop Brief have their own versions, separate
from the PyPI package.

## Pitstop Brief 0.1.1 - 2026-12-18

- Install the read-only [Pitstop Brief plugin](docs/install.md#read-a-handoff-in-codex-or-gemini-cli)
  from the repository in Codex CLI. It exposes one skill without Claude Code hooks.
- Add a plugin icon and starter prompts for checking one assignment or a paused task.

## Claude Code plugin 0.2.1 - 2026-12-18

- Show all six hook events and the Linux or macOS requirements in plugin catalogs.
  The same events and manual handoff defaults still apply.
- Exit the hook before loading Pitstop on unsupported platforms or Python versions.

## [0.4.0] - 2026-12-18

- Add an optional [MCP server](docs/mcp.md) to check Claude Code queue
  progress from a desktop or editor. Task text requires explicit opt-in.
- Support launching the CLI by its distribution name with
  `uvx pitstop-queue --version`. The base CLI still has no dependencies.

## Claude Code plugin 0.2.0 and Pitstop Brief 0.1.0 - 2026-12-18

- Add [Pitstop Brief](docs/install.md#read-a-handoff-in-codex-or-gemini-cli)
  for Codex, Gemini CLI, GitHub Copilot CLI and Claude Code. Check the current queue assignment
  or a paused Focus checkpoint without advancing the run.
- Load the six Claude hooks through the Claude plugin manifest so that
  installing the Gemini extension registers only the read-only skill.

## [0.3.0] - 2026-12-18

### Added
- Run `pitstop focus "your goal"` to keep one task moving across context
  windows. Pitstop records reported results, decisions and the next action
  locally. It can skip the summary request at a completed milestone and
  restore the checkpoint if Claude auto-compacts during a step.
- Focus adjusts the refresh threshold for smaller auto-compact windows
  set in the launch environment. It can remind Claude to checkpoint
  during tool-heavy work. Use `--auto-at` to choose your own threshold.
- Inspect tasks with `pitstop focus --list` or `--status ID`. Resume an
  interrupted task with `--resume ID`, add a correction with `--note`, or
  delete its checkpoint with `--forget ID`.
- Focus runs in its own CLI session. Existing chats, the standalone plugin
  and the task queue keep their previous defaults.

## [0.2.2] and Claude Code plugin 0.1.1 - 2026-12-18

### Changed
- Automatic threshold switches are **off by default** in the plugin.
  If you previously enabled them, set `auto_at` to `0` for manual use.
  Install the updated plugin and restart Claude Code to load the new hooks.
- A successful manual `/compact` hands off the completed text exchanges that
  fit together and submits one continuation. This uses a Claude model turn.
  The new session shows how to reopen the previous session by ID.
- Checkpoints now retain bounded text from multiple turns locally. If the
  conversation is incomplete or exceeds the checkpoint budget, manual
  compaction stays with Claude Code. After a successful manual summary,
  Pitstop asks Claude to continue in place once the prompt is idle.
  Background compaction never triggers this extra turn.

### Fixed
- A token threshold alone could interrupt ongoing work. Even when opted in,
  automatic switches now require a single complete exchange. Earlier turns,
  resumed sessions, forks and prior compactions keep their context.
- Unsupported messages invalidate the checkpoint so a later reply cannot
  be paired with a stale request. Invalid plugin thresholds stay off.
- `pitstop list --json --status done` now applies the same filter as the
  text output. Empty matches return an empty array.

## [0.2.1] - 2026-12-18

### Changed
- The PyPI description now includes the one-command Claude Code plugin install,
  its live handoff check, and the plugin setup and privacy links. The CLI and
  hook behavior are unchanged from 0.2.0.

## Claude Code plugin 0.1.0 - 2026-12-18

- Publish a self-hosted Claude Code marketplace in this repository. The plugin
  bundles the Python hook and `/pitstop:pitstop` skill, so handoffs need no
  PyPI install.
- Enable bounded manual `/compact` handoffs and automatic turn-boundary
  handoffs. The default threshold is 160,000 recent tokens; the `auto_at`
  plugin option can change it or disable the automatic path with `0`.
- Add an icon, local-data privacy notes, a one-command install guide and a
  live Claude Code plugin check.

## [0.2.0] - 2026-12-18

### Added
- `pitstop integrate claude --auto` installs a direct user or project integration
  for ordinary `claude` and wrapper launches. A verified manual `/compact`
  hands off the last complete exchange into a fresh session without a summary
  request or extra model turn. `/pitstop` still accepts an explicit handoff.
- Optional `--auto` or `--auto-at TOKENS` starts a fresh session at the next
  user turn when recent usage reaches the threshold. The current request is
  delivered in that session. Claude Code keeps control of in-flight auto-compaction.
- Session checkpoints are bounded, owner-scoped and stored with private file
  permissions. Hooks use the installed Python path and fail open when unavailable.
- Reinstalling upgrades an unchanged Pitstop skill and preserves user edits.

### Security
- Pin GitHub Actions to commit hashes, drop checkout credentials, guard release
  tags against the package version and main branch, use Node 24 action versions,
  and add Dependabot updates.
- Reject symlinked Claude settings directories during direct installation.

## [0.1.10] - 2026-12-17

### Added
- `pitstop chat` and `pitstop run` accept `--launcher` to start Claude Code
  through a wrapper. The default remains `claude`.

### Fixed
- `pitstop chat` loads its hooks and slash command together in a temporary
  plugin. Launchers can now supply their own `--settings` without a conflict.

## [0.1.9] - 2026-12-17

### Added
- `pitstop chat` loads `/pitstop` in Claude Code. Start fresh with one explicit
  instruction and skip the compaction summary. No queue or persistent settings required.
- `pitstop demo` sets up a six-task example with local hooks and fictional inputs.
- `pitstop setup` accepts checklists, plain text, inline tasks, stdin, JSON and
  JSONL. Preview the result with `--dry-run`. Use `pitstop run` to launch Claude
  Code in an existing tmux pane or open a new session.
- `pitstop status` and `--json` show recent handoff times.
- An [interactive demo](https://jackpas23.github.io/pitstop/) and a six-task
  example covering quotes, meeting notes, expenses, translation, email drafts
  and code review. Try the queue in a regular folder without a Git repository.
- A quickstart you can run without a Claude account, plus a comparison of
  manual clears, compaction and parallel workflows.

### Fixed
- Documentation, license and example links in the PyPI description now open
  the corresponding files and folders on GitHub.
- The installation guide now names the correct package to uninstall and
  explains which Python environment the Claude Code hook uses.
- Hooks use `pitstop hook` so isolated installations work. Reinstalling hooks
  updates the earlier command while preserving other hooks in the same group.
- The shorter handoff fits narrow panes. Completed runs clear stale waiting reasons.
- Shorter briefs avoid repeating plain-text tasks and reduce the six sample
  briefs from 5,663 to 3,551 UTF-8 bytes.

## [0.1.8] - 2026-12-17

### Fixed
- The README banner was invisible on GitHub. 0.1.5 made the image URL
  absolute so PyPI could render it, and `raw.githubusercontent.com` will not
  serve a private repository's files to an unauthenticated browser, so the
  banner 404'd for exactly the people reviewing it before launch.

  Both renderers now get what they need: the file on disk keeps a relative
  path, which GitHub resolves at every stage of a repository's life, and a
  build hook rewrites it to an absolute URL while building the distribution,
  which is the only moment PyPI's answer matters. Choosing one surface to
  break was the obvious move and the wrong one.
- 230 tests, 95% coverage.

## [0.1.7] - 2026-12-17

### Changed
- The project moved to `github.com/jackpas23/pitstop`. Releases up to 0.1.6
  carry the old URLs in their metadata, which is immutable; this one and
  everything after it carry the new ones. A test now fails if any GitHub URL
  in the repository names more than one owner.
- Only a tag publishes. A manual workflow run builds, tests and checks the
  artifacts without trying to upload a version that is already released.

### Documentation
- `docs/alternatives.md` compares `/batch`, subagents, dynamic workflows,
  agent teams and `claude -p` in a loop, says what each is better at, and
  lists the cases where pitstop is the wrong tool.
- The README answers the first question anyone asks, quoting Anthropic's own
  documentation rather than asserting anything.
- Corrects a claim: `CLAUDE.md` is re-read from disk after compaction, so it
  survives. Only what you said in the conversation is summarised.
- 227 tests, 95% coverage.

## [0.1.6] - 2026-12-17

### Fixed
- The quickstart's own example queued two files out of four. `git ls-files
  'src/**/*.py'` means "at least one directory deep" and silently skips
  anything sitting directly in `src/`; git's default pathspec already lets a
  `*` match `/`, so `src/*.py` is what finds them all. Nothing errored, the
  queue was just short. Found by following the quickstart from `pip install`
  in a clean environment rather than by reading it.
- A test fails on any documented `ls-files` command containing `**/`.

### Changed
- Releases publish themselves through PyPI Trusted Publishing. No token is
  stored in the repository, in Actions secrets, or anywhere else.
- 226 tests, 95% coverage.

## [0.1.5] - 2026-12-17

### Fixed
- The README used a repository-relative image path, so every PyPI project
  page rendered a broken image at the top. Absolute URLs now, with tests
  for the other mistakes that are invisible where the README is written and
  only visible where it is read.

### Documentation
- The demo is five captioned beats at a readable pace instead of one
  accumulating wall of text in eight seconds. Three times longer and
  slightly smaller, because a screen that clears compresses better than one
  that only gains text.
- 225 tests, 95% coverage.

## [0.1.4] - 2026-12-17

### Fixed
- `pitstop status` left `active` out of its tally, so a five-task run
  mid-flight printed four tasks and the numbers silently did not add up to
  the queue. Every state is counted now.

### Documentation
- A generated demo of a real five-task run, and a quickstart on the first
  screen instead of below two sections explaining the problem.
- Issue and pull request templates, a security policy and a code of conduct.
  The bug template asks for `pitstop doctor --json` first, because that
  usually answers the question before anyone reads the report.
- 220 tests, 95% coverage, community profile at 100%.

## [0.1.3] - 2026-12-17

No change to the tool. The 0.1.2 sdist shipped a test that fails on macOS,
so anyone running the suite from source on a Mac saw a red suite for a
problem that was not theirs.

### Fixed
- A test helper enumerated processes by walking `/proc`, which macOS does
  not have. It uses `pgrep` now. The product itself had already moved that
  knowledge into `process.py`; the helper reintroduced it.
- A guard fails the suite if any module outside `process.py` reads a
  `/proc` path. It parses the AST rather than searching for the characters,
  because the first version matched docstrings explaining why `/proc` is
  avoided, and it ships with a test proving it still catches the construct
  that broke macOS.

## [0.1.2] - 2026-12-17

No behaviour changes. The README on PyPI was missing the thing a reader
most needs to know, and the suite was missing the cases that only matter
when something goes wrong.

### Documentation
- The README now states that the agent is told to end its turn after
  settling, that `pitstop brief` enforces it by withholding work while a
  clear is owed, and why the instruction alone was not enough.
- `uv tool install` is documented, and the distribution name is stated
  plainly next to the command name, since they differ.

### Tests
- Durability: a run read by an unrelated process, a lap interrupted
  between settling and clearing, a crash after `/clear` but before the
  new session, concurrent writers across threads and processes through
  the real file lock, a thousand-task queue, and prompts full of quotes,
  backticks and unicode.
- The stall diagnostics, which existed and were never exercised.
- CI holds coverage at 90% and fails if a test leaves a waiter process
  running. 217 tests, 95% coverage.

## [0.1.1] - 2026-12-17

The first release that does what it says. 0.1.0 completed a queue without
ever clearing a context, which is the one thing the tool exists to do.

### Fixed
- A capable agent settled a task and pulled the next brief in the same turn,
  so the turn never ended, the terminal never went idle and no clear was ever
  sendable. Measured on a live Claude Code session: three tasks, zero laps.
  The brief now tells the agent to end its turn, and `pitstop brief` refuses
  to serve another task while a clear is owed. The refusal is what makes the
  instruction true.
- Hooks are edge-triggered and readiness is a level. `Stop` fires while the
  busy marker is still painted, and the idle prompt arriving a moment later
  had no event attached to it, so a correctly deferred lap never ran. A
  detached waiter now polls for that moment, acts, and exits.
- The test suite spawned real detached processes and left them running
  against deleted temp directories.

### Verified
- Live, against an authenticated Claude Code session, with no human input:
  five tasks, four context clears, four real session id changes, five correct
  files on disk.

## [0.1.0] - 2026-12-17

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
- `readiness()` reports why the pane refused input, and a run that cannot
  act records when the wait started. `status` and `doctor` surface a stall
  with its cause instead of sitting quiet.
- The brief tells the agent to end its turn after settling, and `pitstop
  brief` refuses to serve another task while a clear is owed, so a queue
  cannot be run start to finish inside one context.
- A detached waiter closes the gap between edge-triggered hooks and
  level-triggered readiness, so a lap deferred during a busy turn still
  runs when the prompt goes idle.
- 193 tests, including an end-to-end suite that drives a stand-in agent
  through a real tmux pane and a real hook process, with nobody typing.
  Verified end to end against a live Claude Code session: three tasks,
  two context clears, no human input.

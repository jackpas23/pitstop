# Measure context, tokens and time separately

For independent work, Pitstop avoids carrying the previous chat forward
and waiting for a summary at every switch. The new brief still takes tokens,
and reading it takes time. Here is how to measure both sides.

## Live task switches

We timed two pairs of independent tasks on December 17, 2026 using
Pitstop 0.1.10 and a hosted model in Claude Code 2.1.352. Each trial
started in a fresh `pitstop chat` session with a local Claude Code launcher on Linux.
Claude read the same 120-order CSV and reported the last order and amount.
We then switched to a question that needed none of the order history.

| Order of trials | `/pitstop` through answer | `/compact` then question through answer |
| --- | ---: | ---: |
| `/compact` first | 3.97 s | 29.90 s |
| `/pitstop` first | 3.93 s | 39.16 s |

We started the timer on Enter and stopped at the first visible correct
answer, sampling the tmux pane about every 0.08 seconds. The question was
`New task. No tools. What is 19 plus 26? Reply with the number only.`
With `/pitstop` we included it on the command line. With `/compact` we
submitted it as soon as the summary finished, allowing 0.55 seconds
between inserting the text and pressing Enter. All four answers were `45`.

This small example illustrates the cost of waiting for a summary you can
skip. If you need earlier decisions, the summary does useful work that
Pitstop leaves to you. Model latency, history, caching and hooks vary.
We didn't measure token or billing differences in these trials.

## One task across context windows

On December 18, 2026 we used Claude Code 2.1.352 in disposable tmux sessions
with the 0.3.0 CLI candidate. A local launcher restricted the test to Read.
The three inputs contained a reference (RT-384), a CAD 500 subtotal, a
correction to CAD 620 and a final rule. The expected answer was
`620 + 62 - 12 = CAD 670`. No single file contained the answer.

The [local verifier](../benchmarks/focus.py) checked the fixture and the
saved results against the actual tool calls and compaction boundaries in
the test transcripts. Each row below had three milestones, exactly one
Read per file in order, no other tool calls and the expected reference and total.

| Test settings | Claude auto-compactions | Focus refresh times | First request to final report |
| --- | ---: | ---: | ---: |
| Force a fresh context at each non-final milestone with `--auto-at 1` | 0 | 1.098 s, 0.521 s | 28.967 s |
| Refresh only at 70,000 recent input tokens | 0 | 0.634 s | 20.230 s |
| 70,000 threshold plus a reduced Claude auto-compact window | 1 | 0.867 s | 73.349 s |

Each refresh starts at the timestamp of Claude's last `PITSTOP` report in
the old transcript and ends at the first `api-request` in the new one.
That includes saving the checkpoint, waiting for the idle prompt, clearing
and submitting the continuation. The next answer takes additional time.
The last column includes model and tool time and excludes CLI startup.
The verifier omits a timing if a required timestamp is missing or reversed.

In the combined run, Claude recorded a 46,869 ms native compaction while
processing the first large manifest. The three matching input counts were
62,809, 84,340 and 80,119 tokens, including cached input. Pitstop kept the
first conversation through the correction, refreshed after milestone two,
then stopped at completion. The final step kept the reference and correction.
The native compaction and the Focus refresh happened at different points
in the same run. The trials used different settings and development builds.
Dividing those timings would give a misleading speedup. We did not measure
total billed tokens or cost.

### Did the refresh actually skip a summary request?

We ran Claude Code 2.1.352 against a local scripted Messages endpoint
with two order slips. Both runs used the same two reads and two milestone
reports. The endpoint reported 74,000 input tokens for a fresh step and
96,000 on the next read if the first slip remained in context. The test
set a 120,000-token auto-compact window and 95% override.

| Focus setting | Work requests | Summary requests | Other background requests | Fresh sessions after startup |
| --- | ---: | ---: | ---: | ---: |
| `--auto-at 999999` to let Claude compact | 4 | 1 | 1 | 0 |
| Automatic threshold of 72,000 | 4 | 0 | 4 | 1 |

The fresh session kept the first decision and omitted the first slip's
raw content. It skipped a summary request even though Claude made more
small background requests. A longer scripted run completed 12 milestones
across 11 refreshes, retaining the first decision through the final step.
These checks use the real terminal and hooks with scripted responses and
usage counts. They test which requests happen. Use the hosted trials above
for observed timing.

### What reaches step 100?

In a separate terminal run with the same local endpoint, we set
`--max-steps 100` and used 100 different fictional order slips. The
transcripts recorded 100 distinct reads, 99 fresh sessions after startup,
200 work requests and zero native compactions. The final session's
`SessionStart` hook received the batch identifier saved in step one,
the results of steps 94 through 99 and the next action. The Focus brief
was 1,547 UTF-8 bytes plus a 31-byte handoff label. The final local JSON
file held all 100 steps. These byte counts exclude Claude's ordinary
instructions and any other context it loads.

In a separate interruption test, we paused after milestone one, exited
Claude and resumed the same ID. The second process used the saved reference
and only read the two remaining files. A development run also exposed a
launcher replay after a usage limit. Its repeated read failed the acceptance
criterion. Regression tests cover refusal of repeated Pitstop prompts, and
the checkpoint records counts of tool calls since the previous report.
An external launcher can still act outside Pitstop. Review unfinished work.

### Run the shipment check

Install the CLI and start in this checkout. The fixture generator creates
a new directory and prints the exact commands to launch the test.

```bash
python3 benchmarks/focus.py prepare /tmp/pitstop-shipment
```

Run the printed commands. To force an early refresh, append `--auto-at 1`.
For the combined trial we used `--auto-at 70000` with
`CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000` and
`CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=95` only in that test session.
Model and system context affect when compaction happens.
These [Claude environment options](https://code.claude.com/docs/en/env-vars)
are unnecessary in ordinary use.

Use `pitstop focus --list` and `pitstop focus --status ID --json` in the
fixture directory. Each step records its Claude session ID. Run the verifier
from that directory with the path to the script and **only** the JSONL files
from this test, one per distinct session. The verifier prints aggregate
results locally. Keep transcripts private.

```bash
python3 /path/to/pitstop/benchmarks/focus.py check ID /path/to/SESSION-A.jsonl /path/to/SESSION-B.jsonl
```

## Continuation and context checks

We tested the 0.2.2 CLI and 0.1.1 plugin candidate with Claude Code
2.1.352 in isolated tmux sessions on December 18, 2026. A local launcher
started the normal Claude binary. These are functional checks.

| Test | Observed result |
| --- | --- |
| Manual `/compact` | The first turn set a fictional room and color. The second changed the color and paused. After `/compact`, Claude replied `RAVEN-832, plum` in a new session without a third question. The UI showed the old session ID for recovery. |
| Explicit plugin skill | `/pitstop:pitstop` started a new session and returned the requested `SUNSET-918`. |
| Manual native fallback | After an explicit handoff, we asked Claude to pause until compaction and then return a fictional ID. It replied `PAUSED`. We ran `/compact` and Claude wrote its own summary. One automatic continuation returned `CLEARWATER-52 RESUMED` in the same session. |
| Opt-in threshold | With a one-token test threshold, a follow-up after one completed exchange moved to a fresh session and returned `BIRCH-341, coral`. The next turn stayed in that session and reversed the pair correctly. |
| Resumed conversation | With the same low threshold, the resumed session kept three details across further turns and returned `LARK-582, violet, Maple`. |
| Independent queue | A calculation and translation recorded `42` and `pomme` with one intervening clear and zero open jobs. |

These examples use fictional text. Tool output, shell state and older
history outside the checkpoint are separate concerns. The continuation
uses a model turn. Compare the historical results below by version.

## Direct integration live check

On December 18, 2026, we installed the project integration from the 0.2.0
source in a temporary folder and ran Claude Code 2.1.352 through an
authenticated local launcher. It starts the normal Claude Code
binary. A fictional `brief.txt` contained a room name and access code. We
tested three switches in one tmux pane:

| Input | Observed result |
| --- | --- |
| `/compact` after a complete exchange | `PreCompact` blocked the summary and Pitstop cleared the session without another model turn. A later request could use the bounded handoff. |
| A new user request with `--auto-at 1000` | Pitstop moved the request to a new session and Claude answered from `brief.txt`. |
| `/pitstop Reply with only the room name from brief.txt.` | Claude answered `Cedar Hall` in a new session. |

We then tested what the handoff carries with a detail absent from project
files. Claude was told to remember `ORCHID-931` and answered `READY`. After
`/compact`, the new session stayed idle. Asked for the code with tools
disabled, Claude answered `ORCHID-931` in one second. No project files
changed. Exiting Claude removed the private checkpoint and run state.

In a separate auto test with `--auto-at 1`, Claude was told `PINE-482` and
answered `READY`. The next user request crossed the threshold, moved to a
new session, and returned `PINE-482` without tools. The private checkpoint
stored that real request and answer, not Pitstop's fixed follow-up prompt.

The low threshold was for this test; the public `--auto` default is 160,000
tokens. We did not price these switches, and they do not establish a universal
speedup. The unwrapped `claude` executable loaded the project hooks but its
separate local login was expired, so the model-backed check used the
authenticated wrapper.

<details>
<summary>Recreate the input in an empty folder</summary>

```python
from pathlib import Path

cities = ["Portland", "St Louis", "Chicago"]
with Path("orders.csv").open("x", encoding="utf-8") as orders:
    orders.write("order,city,amount_usd,boxes,status\n")
    for i in range(1, 121):
        orders.write(f"ORD-{i:04d},{cities[i % 3]},{10 + (29 * i) % 199},{i % 5 + 1},pending\n")
```

In each fresh chat, send `Use Read once to read the entire orders.csv file.
Reply with just the last order ID and its dollar amount. Do not change files
or use other tools.` Check for `ORD-0120` and `$107` before timing the switch.
Use the same launcher and model settings for both paths.

</details>

## Claude Code plugin live check

This test describes the original 0.1.0 behavior. The
[current checks](#continuation-and-context-checks) cover opt-in automatic
switches and continuation after manual compaction.

On December 18, 2026, we installed the 0.1.0 plugin from a local Claude Code
marketplace and ran Claude Code 2.1.352 through a local launcher in a new empty folder.
`claude plugin details pitstop` showed the skill and all five hooks. The hook
used the Python source bundled with the plugin, without a PyPI install.

Claude acknowledged a code that existed only in the chat: `MARIGOLD-517`.
Typing `/compact` cleared to a fresh idle prompt. The next no-tools request
asked for the code; Claude answered `MARIGOLD-517`. The plugin's explicit
`/pitstop:pitstop` command then cleared and answered a new instruction.

For the automatic path, we temporarily set the plugin's `auto_at` option to
`1`. After Claude acknowledged `WILLOW-684`, the next user request triggered
a clear, was delivered to the new session, and received `WILLOW-684` with no
tools. We restored the default 160,000-token threshold afterward. This proves
the handoff in that environment; it is not a speed or billing benchmark.

## What does `/pitstop` skip?

We tested `pitstop chat` in a regular terminal and inside an existing tmux
session. In the real Claude Code 2.1.352 UI connected to a scripted local
Messages endpoint, we sent a normal request, two `/pitstop` instructions and
a follow-up. The four main turns produced four requests to the test model.
Each new conversation included the new handoff and excluded distinctive
phrases from the earlier one. A regular follow-up kept the current context.

There was no request to summarize the transcript. Claude may make other
requests in the background. This tests the handoff protocol. To measure
hosted model speed and token usage, follow the comparison steps below.

## How much text reaches the next task?

We passed the [same six tasks](../examples/everyday/tasks.json) and the
same standing instructions through both versions. Each brief had to contain
the original prompt, input filename and standing instructions.

| Installed version | Combined size of six CLI briefs |
| --- | ---: |
| 0.1.8 | 5,663 UTF-8 bytes |
| 0.1.9 | 3,551 UTF-8 bytes |

That is **2,112 fewer bytes (37%)**. Shorter completion instructions account
for the change. The measurement covers the text printed by `pitstop start`
and five calls to `pitstop brief`. The percentage applies to brief size
alone. Tokens, total requests and cost depend on the model and the work.

Run the [comparison script](../benchmarks/brief_size.py) from a checkout.
It uses temporary folders and the `pitstop` command on your path.
With uv you can run both versions without switching your normal install.

```bash
uv run --no-project --isolated --with pitstop-queue==0.1.8 python benchmarks/brief_size.py
uv run --no-project --isolated --with pitstop-queue==0.1.9 python benchmarks/brief_size.py
```

A separate [test](../tests/test_machine.py) adds 200,000 ASCII characters
to each of the first five notes. The command and brief sent to the sixth
task remain byte-for-byte identical. Larger notes still take local storage.
Claude can read earlier results if you tell it to open the file.

## How long does a switch take?

Run `pitstop status` in the working folder or use `pitstop status --json`
for the sample count, median and latest times in `handoffs`.

The clock starts when an outcome is recorded and the next task is ready.
It includes the wait for an idle terminal, the clear, the new session
acknowledgement and the next prompt being submitted. It ends **before**
Claude fetches the new brief. A slow final response or a busy pane can
increase the time. Pitstop uses completed pairs of events from the last
200 history entries and discards incomplete or manually reset intervals.

Running `pitstop run` through a local launcher with the hosted model and
[six sample tasks](../examples/everyday/) produced six saved answers in
six distinct sessions. The median of five automatic handoffs was **3.80
seconds**. All six source files stayed byte-for-byte identical.

For example, a local test of the six tasks in an 80-column tmux pane
recorded a median of **0.192 seconds over five handoffs**. It used the real
Claude Code 2.1.352 terminal, hooks and file reads with scripted responses
from a local test server. This measured terminal behavior. It did not measure
hosted model latency, generation quality or the duration of `/compact`.

For just the local queue bookkeeping, run
`python benchmarks/lap_cost.py --tasks 40 --trials 20`. This excludes
agent calls, CLI startup, hooks, terminal I/O and the clear itself.

## Does it save tokens or wall time on my work?

1. Pick independent tasks and a fixed set of inputs. Use copies of the
   same folder with the same model, tools, permissions and instructions.
   Decide what counts as a correct answer before you start.
2. Run them the way you normally do. Record the actual number of compactions,
   elapsed time through the last usable answer, usage and corrections.
   Keep a manual `/clear` workflow and a single long conversation separate
   if you want to compare both.
3. Repeat with Pitstop. Include getting the briefs and all tool calls.
   Check the saved notes for correctness. Record the same measurements.
4. Repeat in alternating order. Report medians, variability and retries.
   Use [Claude Code’s usage tools](https://code.claude.com/docs/en/costs)
   to account for cached and uncached input, output and summary requests.
   Subscription limits and API charges use different units.

The [interactive estimate](https://jackpas23.github.io/pitstop/#savings)
multiplies the number of switches by the difference between old context
and Pitstop-specific overhead. It assumes one switch between successive
tasks and counts input once at each start. It omits work common to both,
repeated turns, caching and the cost of producing a summary. If you already
clear manually, the biggest benefit may be automating handoffs and saving
a record of the work. A single large task can still auto-compact.

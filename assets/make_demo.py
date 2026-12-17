#!/usr/bin/env python3
"""Render assets/demo.gif: pitstop running a queue, in beats you can follow.

Every line of terminal output below was produced by actually running the
commands. The typing animation, the pacing and the captions are the additions,
because a still frame cannot show a queue advancing and a queue advancing is
the product.

The first version of this was one long accumulating wall of text at eight
seconds, which is unreadable: by the time you work out what you are looking at
it has moved on. So it is cut into five beats, each with a caption saying what
is happening, each clearing before the next, and each held long enough to read
at a normal pace. Slower and longer beats a dense loop nobody finishes.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

COLS = 88
#: Tall enough for the longest beat and no taller. Dead space below the text
#: shrinks the type in a README thumbnail for nothing.
ROWS = 6
PAD, LINE, CHAR = 20, 22, 10
HEADER = 44

BG, FG, DIM = (13, 17, 23), (201, 209, 217), (125, 133, 144)
GREEN, CYAN, AMBER, WHITE = (63, 185, 80), (86, 182, 194), (210, 153, 34), (246, 248, 250)
PANEL, EDGE = (22, 27, 34), (48, 54, 61)
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONOB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
#: Every colour the render can emit. The GIF palette is built from this so
#: no colour can be dropped for being absent from whichever frame was sampled.
PALETTE = [BG, FG, DIM, GREEN, CYAN, AMBER, WHITE, PANEL, EDGE]

#: Centiseconds. Typing is slow enough to read along with, and every beat ends
#: on a hold long enough to finish the screen before it is replaced.
TYPE_CHUNK, TYPE_HOLD = 2, 6
#: How long each line sits before the next appears. Slow enough to watch the
#: screen build rather than having it arrive all at once.
OUT_HOLD = 30

Beat = tuple[str, list[tuple[str, str, tuple[int, int, int] | None]]]

#: Reading speed. Careful reading of a terminal runs nearer three words a
#: second than the five of easy prose, and a GIF gives you no way to pause, so
#: every beat is held for its own word count plus a beat to take in the shape
#: of the screen. Guessed holds were three to six times too short.
WORDS_PER_SECOND = 3.6
SETTLE_SECONDS = 1.3


#: A line with a wide gap in it is two columns, and a column is scanned
#: rather than read. Counting those at the prose rate held the use-case beat
#: for thirteen seconds, which is longer than anyone looks at a table.
TABULAR = "   "
TABULAR_DISCOUNT = 0.55


def hold_for(steps: list[tuple[str, str, tuple[int, int, int] | None]]) -> int:
    """Centiseconds to hold a finished beat, from how much there is to read."""
    words = 0.0
    for kind, text, _ in steps:
        if kind not in {"out", "cmd", "cmd2", "card"}:
            continue
        count = len(text.split())
        words += count * TABULAR_DISCOUNT if TABULAR in text.strip() else count
    return int((words / WORDS_PER_SECOND + SETTLE_SECONDS) * 100)


#: An opening card. It states the problem in prose rather than staging a fake
#: compaction transcript, because every other frame in this file is real
#: captured output and mixing the two would make all of it worth less.
OPENING: Beat = (
    "The problem",
    [
        ("card", "Forty independent tasks. The context fills,", WHITE),
        ("card", "compaction fires, and work gets redone.", WHITE),
    ],
)

BEATS: list[Beat] = [
    OPENING,
    (
        "1 of 5    Queue any list. The template makes each line a task.",
        [
            ("cmd", "git ls-files 'src/*.py' | pitstop load - \\", None),
            ("cmd2", "    --prompt-template 'Add type hints to {item}.'", None),
            ("out", "loaded 5 tasks (5 in queue)", GREEN),
        ],
    ),
    (
        "2 of 5    The agent gets one task, and nothing else.",
        [
            ("cmd", "pitstop start", None),
            ("out", "# pitstop task 1 of 5", WHITE),
            ("out", "## src/auth.py", WHITE),
            ("out", "Add type hints to src/auth.py.", FG),
            ("gap", "", None),
            ("out", "### When you finish, record it and then stop", WHITE),
        ],
    ),
    (
        "3 of 5    It records the outcome, and stops there.",
        [
            ("cmd", "pitstop done ce0201e9 --note 'typed, mypy clean'", None),
            ("out", "ce0201e9 done. 4 open.", GREEN),
            ("gap", "", None),
            ("out", "Stop here. This context is about to be cleared.", AMBER),
        ],
    ),
    (
        "4 of 5    Context cleared. The next task arrives fresh.",
        [
            ("out", "  /clear                context -> 0 tokens", DIM),
            ("gap", "", None),
            ("out", "  pitstop: next task a394fc2e. Run `pitstop brief`.", CYAN),
            ("gap", "", None),
            ("out", "  That one line is the whole handover.", WHITE),
            ("bar", "3", None),
        ],
    ),
    (
        "5 of 5    Anything that is a long list of independent work.",
        [
            ("out", "git ls-files     migrate a directory, file by file", FG),
            ("out", "gh pr list       review a backlog, one PR each", FG),
            ("out", "cat repos.txt    one change across thirty repos", FG),
            ("out", "find . -name     audit every doc, one at a time", FG),
            ("gap", "", None),
            ("out", "The context never grows past one task.", GREEN),
        ],
    ),
]
TOTAL_TASKS = 5


def bar_line(done: int) -> list[tuple[str, tuple[int, int, int]]]:
    width, per = 24, 24 // TOTAL_TASKS
    cells: list[tuple[str, tuple[int, int, int]]] = []
    for index in range(TOTAL_TASKS):
        glyph, colour = (
            ("\u2588", GREEN) if index < done else (("\u259a", WHITE) if index == done else ("\u2591", EDGE))
        )
        cells.append((glyph * per, colour))
    cells.append(("\u2591" * (width - per * TOTAL_TASKS), EDGE))
    cells.append((f"  {done} done · 1 active · {TOTAL_TASKS - done - 1} pending", DIM))
    return cells


def render(caption: str, lines: list[list[tuple[str, tuple[int, int, int]]]], cursor: bool) -> Image.Image:
    width, height = COLS * CHAR + PAD * 2, ROWS * LINE + PAD * 2 + HEADER
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    regular, bold = ImageFont.truetype(MONO, 16), ImageFont.truetype(MONOB, 16)

    # A caption bar, so a reader always knows which beat they are watching.
    d.rectangle([0, 0, width, HEADER - 1], fill=PANEL)
    d.line([(0, HEADER - 1), (width, HEADER - 1)], fill=EDGE)
    d.text((PAD, 13), caption, font=bold, fill=WHITE)

    for row, runs in enumerate(lines[-ROWS:]):
        x = PAD
        for text, colour in runs:
            d.text((x, HEADER + PAD + row * LINE), text, font=bold if colour == WHITE else regular, fill=colour)
            x += len(text) * CHAR
    if cursor and lines:
        row = min(len(lines), ROWS) - 1
        x = PAD + sum(len(t) for t, _ in lines[-1]) * CHAR
        d.rectangle([x, HEADER + PAD + row * LINE + 2, x + CHAR - 2, HEADER + PAD + row * LINE + 17], fill=FG)
    return img


def build(out: Path) -> None:
    frames: list[Image.Image] = []
    delays: list[int] = []

    for caption, steps in BEATS:
        lines: list[list[tuple[str, tuple[int, int, int]]]] = []

        # caption and lines are bound as defaults rather than closed over.
        # Closing over a loop variable is correct only while the closure is
        # called inside the same iteration, which is true here and is exactly
        # the kind of true-for-now that breaks when someone moves a call.
        def snap(hold: int, cursor: bool = True, caption: str = caption, lines: list = lines) -> None:
            frames.append(render(caption, lines, cursor))
            delays.append(hold)

        snap(70, cursor=False)  # the caption alone, so it is read first
        for kind, text, colour in steps:
            if kind in {"cmd", "cmd2"}:
                lines.append([("$ ", GREEN)] if kind == "cmd" else [("  ", BG)])
                for start in range(0, len(text), TYPE_CHUNK):
                    lines[-1].append((text[start : start + TYPE_CHUNK], FG))
                    snap(TYPE_HOLD)
                snap(30)
            elif kind == "out":
                lines.append([(text, colour or FG)])
                snap(OUT_HOLD, cursor=False)
            elif kind == "card":
                lines.append([(text, colour or FG)])
                snap(38, cursor=False)
            elif kind == "gap":
                lines.append([("", FG)])
                snap(4, cursor=False)
            elif kind == "bar":
                lines.append(bar_line(int(text)))
                snap(OUT_HOLD, cursor=False)
        snap(hold_for(steps), cursor=False)

    out.parent.mkdir(parents=True, exist_ok=True)
    # Build the palette from a swatch of every colour the render uses, not
    # from one frame. Deriving it from the last frame dropped amber, because
    # no amber appears there, and the warning lines came out grey.
    swatch = Image.new("RGB", (len(PALETTE), 1))
    swatch.putdata(PALETTE)
    palette = swatch.resize((len(PALETTE) * 8, 8), Image.Resampling.NEAREST).quantize(
        colors=16, method=Image.Quantize.MAXCOVERAGE
    )
    paletted = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    paletted[0].save(
        out,
        save_all=True,
        append_images=paletted[1:],
        duration=[d * 10 for d in delays],
        loop=0,
        optimize=True,
        disposal=2,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "demo.gif")
    args = parser.parse_args()
    build(args.out)
    print(f"wrote {args.out} ({args.out.stat().st_size / 1024:.0f} kB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

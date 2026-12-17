#!/usr/bin/env python3
"""Render assets/demo.gif: a terminal running pitstop, from real captured output.

Every line in SCRIPT below was produced by actually running the commands. The
only things added here are the typing animation and the pacing, because a
still frame cannot show a queue advancing and a queue advancing is the product.

Generated rather than screen-recorded so it can be regenerated when the output
changes, and so the frames are crisp text rather than a video of text.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

COLS, ROWS = 92, 25
PAD, LINE = 18, 21
CHAR = 10
#: Characters typed per frame. Nobody reads an animation one letter at a
#: time, and one frame per letter tripled the file for no legibility.
TYPE_CHUNK = 3
TYPE_HOLD = 7

BG, FG, DIM = (13, 17, 23), (201, 209, 217), (125, 133, 144)
GREEN, CYAN, AMBER, WHITE = (63, 185, 80), (86, 182, 194), (210, 153, 34), (246, 248, 250)
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONOB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

#: (kind, text, colour). `cmd` types out a character at a time; `out` appears
#: whole, the way a terminal prints it; `wait` holds the frame.
SCRIPT: list[tuple[str, str, tuple[int, int, int] | None]] = [
    ("cmd", "pitstop init --briefing 'Run mypy before marking anything done.'", None),
    ("out", "started run 126b32c9", DIM),
    ("wait", "6", None),
    ("cmd", "git ls-files 'src/*.py' | pitstop load - \\", None),
    ("cmd2", "    --prompt-template 'Add type hints to {item}. Run mypy on it.'", None),
    ("out", "loaded 5 tasks (5 in queue)", DIM),
    ("wait", "8", None),
    ("cmd", "pitstop start", None),
    ("out", "# pitstop task 1 of 5  ·  0 settled  ·  5 open", WHITE),
    ("out", "", None),
    ("out", "## src/auth.py", WHITE),
    ("out", "Add type hints to src/auth.py. Run mypy on it.", FG),
    ("out", "", None),
    ("out", "### When you finish, record it and then stop", WHITE),
    ("out", "    pitstop done ce0201e9 --note '<what you did>'", CYAN),
    ("wait", "20", None),
    ("cmd", "pitstop done ce0201e9 --note 'typed, mypy clean'", None),
    ("out", "ce0201e9 done. 4 open.", GREEN),
    ("out", "Stop here and end your turn. This context is about to be cleared", AMBER),
    ("out", "and the next task arrives by itself.", AMBER),
    ("wait", "18", None),
    ("out", "", None),
    ("out", "  /clear sent      context -> 0 tokens", DIM),
    ("out", "  session f48c79fe  next brief delivered", DIM),
    ("wait", "20", None),
    ("cmd", "pitstop status", None),
    ("out", "run 126b32c9   phase running   laps 3", WHITE),
    ("bar", "3", None),
    ("out", "", None),
    ("out", "current  a394fc2e  src/oauth.py", FG),
    ("wait", "40", None),
]
TOTAL_TASKS = 5


def bar_line(done: int) -> list[tuple[str, tuple[int, int, int]]]:
    """The progress bar as coloured runs, matching what `pitstop status` draws."""
    width = 24
    per = width // TOTAL_TASKS
    cells: list[tuple[str, tuple[int, int, int]]] = []
    for index in range(TOTAL_TASKS):
        if index < done:
            cells.append(("\u2588" * per, GREEN))
        elif index == done:
            cells.append(("\u259a" * per, WHITE))
        else:
            cells.append(("\u2591" * per, (48, 54, 61)))
    cells.append(("\u2591" * (width - per * TOTAL_TASKS), (48, 54, 61)))
    pending = TOTAL_TASKS - done - 1
    cells.append((f"  {done} done · 1 active · {pending} pending · 0 deferred · 0 failed", DIM))
    return cells


def render(lines: list[list[tuple[str, tuple[int, int, int]]]], cursor: bool) -> Image.Image:
    img = Image.new("RGB", (COLS * CHAR + PAD * 2, ROWS * LINE + PAD * 2), BG)
    d = ImageDraw.Draw(img)
    regular = ImageFont.truetype(MONO, 16)
    bold = ImageFont.truetype(MONOB, 16)
    for row, runs in enumerate(lines[-ROWS:]):
        x = PAD
        for text, colour in runs:
            font = bold if colour == WHITE else regular
            d.text((x, PAD + row * LINE), text, font=font, fill=colour)
            x += len(text) * CHAR
    if cursor and lines:
        row = min(len(lines), ROWS) - 1
        x = PAD + sum(len(t) for t, _ in lines[-1]) * CHAR
        d.rectangle([x, PAD + row * LINE + 2, x + CHAR - 2, PAD + row * LINE + 17], fill=FG)
    return img


def build(out: Path) -> None:
    frames: list[Image.Image] = []
    delays: list[int] = []
    lines: list[list[tuple[str, tuple[int, int, int]]]] = []

    def snap(hold: int, cursor: bool = True) -> None:
        frames.append(render(lines, cursor))
        delays.append(hold)

    for kind, text, colour in SCRIPT:
        if kind in {"cmd", "cmd2"}:
            prefix = [("$ ", GREEN)] if kind == "cmd" else [("  ", BG)]
            lines.append(list(prefix))
            for start in range(0, len(text), TYPE_CHUNK):
                lines[-1].append((text[start : start + TYPE_CHUNK], FG))
                snap(TYPE_HOLD)
            snap(14)
        elif kind == "out":
            lines.append([(text, colour or FG)])
            snap(4, cursor=False)
        elif kind == "bar":
            lines.append(bar_line(int(text)))
            snap(6, cursor=False)
        elif kind == "wait":
            snap(int(text), cursor=False)

    out.parent.mkdir(parents=True, exist_ok=True)
    # The render uses nine colours. Quantising to a shared 16-colour palette
    # keeps the text crisp and drops the file by roughly two thirds.
    palette = frames[-1].quantize(colors=16, method=Image.Quantize.MAXCOVERAGE)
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
    size = args.out.stat().st_size
    print(f"wrote {args.out} ({size / 1024:.0f} kB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

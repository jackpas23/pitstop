#!/usr/bin/env python3
"""Draw assets/social-preview.png.

Generated rather than drawn so the claims on it stay honest: the test count and
the platform list are arguments here, and regenerating is the cheapest way to
stop a card advertising a number that stopped being true three releases ago.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 640
BG, PANEL, EDGE = (13, 17, 23), (22, 27, 34), (48, 54, 61)
WHITE, MUTED, GREEN, AMBER = (230, 237, 243), (125, 133, 144), (63, 185, 80), (210, 153, 34)
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONOB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def draw(tests: int, out: Path) -> None:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 8, H], fill=GREEN)

    x, right = 76, W - 76
    d.text((x, 58), "pitstop", font=font(MONOB, 80), fill=WHITE)
    d.text((x, 162), "Run a coding agent through a queue of tasks,", font=font(MONO, 30), fill=WHITE)
    d.text((x, 202), "clearing context between each one instead of compacting.", font=font(MONO, 30), fill=WHITE)
    d.text((x, 266), "Compaction is a summariser guessing what mattered.", font=font(MONO, 24), fill=MUTED)
    d.text((x, 300), "A pitstop is you deciding.", font=font(MONO, 24), fill=MUTED)

    py0, py1 = 368, 516
    d.rounded_rectangle([x, py0, right, py1], radius=10, fill=PANEL, outline=EDGE, width=1)
    d.text((x + 26, py0 + 20), "$ pitstop status", font=font(MONO, 22), fill=MUTED)
    d.text((x + 26, py0 + 56), "run 8f3c1a2e   phase running   laps 23", font=font(MONO, 22), fill=WHITE)

    bar_y, cx, cell = py0 + 96, x + 26, 15
    for colour, count in ((GREEN, 20), (AMBER, 1), (EDGE, 15)):
        for _ in range(count):
            d.rounded_rectangle([cx, bar_y, cx + cell - 4, bar_y + 19], radius=2, fill=colour)
            cx += cell
    d.text((cx + 16, bar_y - 1), "23 done  1 deferred  16 pending", font=font(MONO, 20), fill=MUTED)

    foot = font(MONO, 21)
    for label, fx in (("zero dependencies", x), (f"{tests} tests", x + 290), ("Linux and macOS", x + 470)):
        d.text((fx, 562), label, font=foot, fill=MUTED)
    d.text((right - d.textlength("MIT", font=foot), 562), "MIT", font=foot, fill=MUTED)

    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tests", type=int, default=172, help="test count shown on the card")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "social-preview.png")
    args = parser.parse_args()
    draw(args.tests, args.out)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

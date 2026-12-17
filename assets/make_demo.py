#!/usr/bin/env python3
"""Record the interactive example as a looping GIF with Playwright and ImageMagick."""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ASSETS = Path(__file__).resolve().parent
CAPTIONS = [
    "Six jobs. Fresh context for each one.",
    "Start the next task without retyping the brief.",
    "Keep the result of each task on disk.",
    "Give standing instructions once.",
    "Follow every handoff in one tmux pane.",
    "Check progress any time with pitstop status.",
]


def build(out: Path) -> None:
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as browser_api:
        browser = browser_api.chromium.launch()
        page = browser.new_page(viewport={"width": 1040, "height": 464})
        page.goto((ASSETS.parent / "site/index.html").as_uri())
        page.add_style_tag(path=str(ASSETS / "recording.css"))
        page.locator(".demo").evaluate("el => el.classList.add('recording')")
        page.locator(".toolbar span").first.evaluate("el => el.textContent = 'Pitstop  /  Claude Code queue'")
        advance = page.locator("#advance")
        count = page.locator(".demo li").count()
        if count != len(CAPTIONS):
            raise ValueError("Give each example a caption before recording.")

        frames = []

        def capture(command: str, caption: str, delay: int) -> None:
            advance.evaluate(
                "(el, [cmd, text]) => { el.dataset.command = cmd; el.firstChild.textContent = text; }",
                [command, caption],
            )
            if page.evaluate("document.body.scrollHeight > innerHeight || document.body.scrollWidth > innerWidth"):
                raise ValueError("The recording no longer fits in the GIF.")
            frame = Path(directory) / f"{len(frames)}.png"
            page.screenshot(path=frame)
            frames.extend(["-delay", str(delay), str(frame)])

        for i, caption in enumerate(CAPTIONS):
            capture("pitstop start" if i == 0 else "pitstop brief", caption, 240 if i == 0 else 210)
            advance.press("Enter")
            capture("pitstop done", caption, 215)
            if i + 1 < count:
                page.locator(".demo").evaluate("el => el.classList.add('clearing')")
                page.locator("#file").evaluate("el => el.textContent = '/clear'")
                page.locator("#event").evaluate("el => el.textContent = 'Fresh context for the next task.'")
                capture("✓ Note saved", "Pitstop clears the conversation automatically.", 125)
                page.locator(".demo").evaluate("el => el.classList.remove('clearing')")
                advance.press("Enter")
        advance.press("Enter")
        capture("pitstop list", "Six example notes, saved across five clears.", 400)
        browser.close()

        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["magick", *frames, "-loop", "0", "-layers", "Optimize", str(out)], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ASSETS / "demo.gif")
    args = parser.parse_args()
    build(args.out)
    print(f"wrote {args.out} ({args.out.stat().st_size / 1024:.0f} kB)")

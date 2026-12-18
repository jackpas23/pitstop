#!/usr/bin/env python3
"""Record the project walkthrough in Chromium. Encode a GIF and optionally an MP4."""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright

ASSETS = Path(__file__).resolve().parent
STORY = ASSETS.parent / "site" / "claude-code-long-tasks.html"
# Reading time in hundredths of a second, excluding the drive to the next stop.
HOLDS = (260, 285, 300, 370, 330, 285, 270)


@contextmanager
def stage(width: int):
    with sync_playwright() as api:
        browser = api.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": width // 2}, reduced_motion="reduce")
        page.goto(STORY.as_uri())
        page.add_style_tag(path=str(ASSETS / "recording.css"))
        if page.locator(".film").bounding_box() != {"x": 0, "y": 0, "width": width, "height": width // 2}:
            raise ValueError("The walkthrough must fill the entire recording viewport.")
        if page.locator(".scene").count() != len(HOLDS):
            raise ValueError("Set a reading time for each scene.")
        if not page.locator(".car").evaluate("car => car.complete && car.naturalWidth > 0"):
            raise ValueError("The car did not load.")
        yield page
        browser.close()


def record(folder: Path) -> list[tuple[Path, int]]:
    frames = []
    with stage(1080) as page:
        for width in (320, 390, 1080):
            page.set_viewport_size({"width": width, "height": width // 2})
            for _ in HOLDS:
                clipped = page.locator(".scene:not([hidden]) .slip").evaluate_all(
                    """slips => slips.some(slip => slip.lastElementChild.getBoundingClientRect().bottom
                       >= slip.getBoundingClientRect().bottom - 3)"""
                )
                if clipped:
                    raise ValueError(f"Receipt contents clipped at {width}px.")
                page.locator("#next").evaluate("button => button.click()")

        def capture(delay: int) -> None:
            path = folder / f"{len(frames)}.png"
            page.screenshot(path=path)
            frames.append((path, delay))

        for i, hold in enumerate(HOLDS):
            if i:
                page.locator("#next").evaluate("button => button.click()")
            scene = page.locator(".scene:not([hidden])")
            if scene.locator(".message").evaluate("el => el.getBoundingClientRect().bottom > innerHeight * 0.75"):
                raise ValueError(f"Text overflow in scene {i + 1}.")
            jobs = scene.locator(".jobs div")
            if jobs.count():
                for n in range(jobs.count()):
                    jobs.evaluate_all("(rows, n) => rows.forEach((r,i) => r.classList.toggle('pending', i > n))", n)
                    capture(40)
                    hold -= 40
            elif scene.locator(".stamp").count():
                scene.evaluate("el => el.classList.add('pending-stamp')")
                capture(55)
                hold -= 55
                scene.evaluate("el => el.classList.remove('pending-stamp')")
            capture(hold)
            if i < len(HOLDS) - 1:
                for step in range(1, 10):
                    t = step / 10
                    position = (i + t * t * (3 - 2 * t)) / (len(HOLDS) - 1)
                    page.locator(".story").evaluate("(el,p) => el.style.setProperty('--position',p)", position)
                    capture(5)
    return frames


def build(out: Path, video: Path | None = None) -> None:
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        frames = record(folder)
        out.parent.mkdir(parents=True, exist_ok=True)
        args = [arg for path, delay in frames for arg in ("-delay", str(delay), str(path))]
        subprocess.run(["magick", *args, "+dither", "-loop", "0", "-layers", "Optimize", str(out)], check=True)
        if video:
            video.parent.mkdir(parents=True, exist_ok=True)
            manifest = folder / "frames.txt"
            manifest.write_text(
                "".join(f"file {p.name}\noption framerate 100\nduration {delay / 100}\n" for p, delay in frames)
                + f"file {frames[-1][0].name}\noption framerate 100\n"
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(manifest),
                    "-vf",
                    "fps=20",
                    "-t",
                    str(sum(delay for _, delay in frames) / 100),
                    "-c:v",
                    "libx264",
                    "-threads",
                    "4",
                    "-crf",
                    "16",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(video),
                ],
                check=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ASSETS / "demo.gif")
    parser.add_argument("--video", type=Path)
    args = parser.parse_args()
    build(args.out, args.video)
    print(f"wrote {args.out} ({args.out.stat().st_size / 1024:.0f} kB)")

#!/usr/bin/env python3
"""Capture the opening scene at GitHub's recommended preview size."""

import argparse
from pathlib import Path

from make_demo import ASSETS, stage


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ASSETS / "social-preview.png")
    # Older release scripts pass a count. The page no longer displays one.
    parser.add_argument("--tests", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with stage(1280) as page:
        page.locator(".story").evaluate("el => el.classList.add('preview')")
        page.screenshot(path=args.out)


if __name__ == "__main__":
    main()

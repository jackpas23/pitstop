#!/usr/bin/env python3
"""Capture the actual project home page at GitHub's recommended preview size."""

import argparse
import subprocess
from pathlib import Path

ASSETS = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ASSETS / "social-preview.png")
    # Older release scripts pass a count. The page no longer displays one.
    parser.add_argument("--tests", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    page = (ASSETS.parent / "site" / "index.html").as_uri()
    subprocess.run(["playwright", "screenshot", "--viewport-size=1280,640", page, str(args.out)], check=True)


if __name__ == "__main__":
    main()

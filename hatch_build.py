"""Keep README paths relative on GitHub and resolve them for the PyPI page."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

REPO = "https://github.com/jackpas23/pitstop"
RAW = "https://raw.githubusercontent.com/jackpas23/pitstop/main"
ASSET = re.compile(r'(<img[^>]*\ssrc=")(?!https?://)([^"]+)(")')
# The README uses inline links and nested badges. Match only repository paths,
# leaving anchors, URLs and other schemes alone.
LINK = re.compile(r"(!\[[^\]\n]*\]|\])\((?:\./)?(\w[\w./-]*(?:#[\w-]+)?)\)")


def absolutise(markdown: str, base: str = RAW) -> str:
    """Use raw files for images and browsable GitHub URLs for readers."""

    def link(match: re.Match[str]) -> str:
        label, target = match.groups()
        kind = "tree" if target.partition("#")[0].endswith("/") else "blob"
        prefix = base if label.startswith("!") else f"{REPO}/{kind}/main"
        return f"{label}({prefix}/{target})"

    markdown = ASSET.sub(lambda m: f"{m[1]}{base}/{m[2].removeprefix('./')}{m[3]}", markdown)
    return LINK.sub(link, markdown)


# The rewrite above is a pure function of a string and is tested as one. The
# build backend is imported only below it, so the tests do not need hatchling
# installed to check the part that can actually be wrong.
try:
    from hatchling.metadata.plugin.interface import MetadataHookInterface
except ImportError:  # pragma: no cover - only absent outside a build
    MetadataHookInterface = object  # type: ignore[assignment, misc]


class PyPIReadmeHook(MetadataHookInterface):  # type: ignore[misc, valid-type]
    # hatchling loads a repository-local hook under the reserved name
    # "custom", from hatch_build.py. Any other name is an unknown plugin.
    PLUGIN_NAME = "custom"

    def update(self, metadata: dict[str, Any]) -> None:
        readme = Path(self.root) / "README.md"
        metadata["readme"] = {
            "content-type": "text/markdown",
            "text": absolutise(readme.read_text(encoding="utf-8")),
        }

"""Rewrite relative asset URLs to absolute ones for the PyPI long description.

The README is read by two renderers that disagree. GitHub resolves a relative
path against the repository, and serves it on a private repository too.
PyPI resolves the same path against pypi.org, where nothing is, so the image
is broken on every project page.

Picking one of them to break is the obvious move and the wrong one, because
the two surfaces are the two places anyone finds this project. So the file on
disk stays relative, which is correct for GitHub at every stage of its life,
and this hook rewrites the URLs while building the distribution, which is the
only moment PyPI's answer matters.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

RAW = "https://raw.githubusercontent.com/jackpas23/pitstop/main"
#: Only these resolve differently. A relative link to a markdown file is left
#: alone, because GitHub renders it and PyPI simply shows it as text.
ASSET = re.compile(r'(<img[^>]*\ssrc=")(?!https?://)([^"]+)(")')


def absolutise(markdown: str, base: str = RAW) -> str:
    """Point every relative image at the repository it actually lives in."""
    return ASSET.sub(lambda m: f"{m.group(1)}{base}/{m.group(2).lstrip('./')}{m.group(3)}", markdown)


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

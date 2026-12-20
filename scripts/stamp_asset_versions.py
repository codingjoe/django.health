#!/usr/bin/env python3
"""Stamp static asset URLs in the dashboard HTML with the short commit hash."""

import shutil
import subprocess
from pathlib import Path


class AssetVersionStamper:
    """Replace the asset version placeholder in the dashboard HTML."""

    REPOSITORY_PATH = Path(__file__).resolve().parent.parent
    INDEX_PATH = REPOSITORY_PATH / "site" / "index.html"
    COMMIT_PLACEHOLDER = "__COMMIT__"

    @classmethod
    def stamp(cls) -> None:
        """Replace the asset version placeholder with the short commit hash."""
        short_hash = subprocess.run(  # noqa: S603
            [
                shutil.which("git"),
                "-C",
                str(cls.REPOSITORY_PATH),
                "rev-parse",
                "--short",
                "HEAD",
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        html = cls.INDEX_PATH.read_text()
        cls.INDEX_PATH.write_text(html.replace(cls.COMMIT_PLACEHOLDER, short_hash))


if __name__ == "__main__":
    AssetVersionStamper.stamp()

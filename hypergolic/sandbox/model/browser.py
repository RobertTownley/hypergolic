"""Dockerfile steps baking Playwright + headless Chromium into a sandbox image.

Gives every session a ready-to-run headless browser and ``hg-browser`` CLI for
driving and screenshotting web UIs with zero install time or network fetches at
session time.

Requires a Debian-based image with ``python3`` installed. Mounts ``UV_IMAGE``
as a fallback when ``uv`` is not yet on ``PATH`` so ``*BROWSER_STEPS`` builds
both before and after custom ``uv`` setup. Scripts must pin
``playwright==PLAYWRIGHT_VERSION``: the baked browser build only matches that
library version.
"""

from __future__ import annotations

from hypergolic.sandbox.model.constants import PACKAGE_MOUNT
from hypergolic.sandbox.model.sandbox import UV_IMAGE

PLAYWRIGHT_VERSION = "1.61.0"
PLAYWRIGHT_BROWSERS_PATH = "/opt/playwright"


def browser_steps(
    *,
    version: str = PLAYWRIGHT_VERSION,
    browsers_path: str = PLAYWRIGHT_BROWSERS_PATH,
    browser: str = "chromium-headless-shell",
    install_cli: bool = True,
) -> list[str]:
    steps = [
        f"ENV PLAYWRIGHT_BROWSERS_PATH={browsers_path}",
        (
            f"RUN --mount=from={UV_IMAGE},source=/,target=/hg-uv "
            'UV="$(command -v uv || echo /hg-uv/uv)" \\\n'
            f'    && "$UV" pip install --system --break-system-packages playwright=={version} \\\n'
            f"    && playwright install --with-deps {browser} \\\n"
            "    && rm -rf /var/lib/apt/lists/*"
        ),
    ]
    if install_cli:
        steps.append(
            "RUN { echo '#!/bin/sh'; "
            f"echo 'PYTHONPATH={PACKAGE_MOUNT}/sandbox exec python3 -m browser \"$@\"'; "
            "} > /usr/local/bin/hg-browser && chmod +x /usr/local/bin/hg-browser"
        )
    return steps


BROWSER_STEPS = browser_steps()

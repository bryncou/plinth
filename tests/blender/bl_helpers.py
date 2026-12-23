# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Helpers shared by the headless Blender tests (imported inside Blender)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(os.environ["PLINTH_REPO_ROOT"]).resolve()
ADDON_TEMPLATE = REPO_ROOT / "addon" / "plinth" / "app_template" / "plinth_studio"
MIRROR_TEMPLATE = REPO_ROOT / "app_template" / "plinth_studio"


def repo_root() -> Path:
    return Path(os.environ["PLINTH_REPO_ROOT"]).resolve()


def extension_module() -> str:
    return os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")


def blender_binary() -> str:
    import bpy

    return str(bpy.app.binary_path)


def scripts_dir() -> Path:
    return Path(__file__).resolve().parent / "scripts"


def run_blender_script(
    script: Path, *args: str, timeout: float = 120.0
) -> subprocess.CompletedProcess[str]:
    """Run another headless Blender process, inheriting the temporary user resources."""
    command = [
        blender_binary(),
        "-b",
        "--factory-startup",
        "--python-exit-code",
        "1",
        "--python",
        str(script),
        "--",
        *args,
    ]
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        # The output is bytes here, also with text=True.
        output = b"\n".join(part for part in (error.stdout, error.stderr) if part)  # type: ignore[misc]
        text = output.decode("utf-8", "replace")
        raise AssertionError(f"{script.name} took over {timeout:.0f} s\n{text}") from error

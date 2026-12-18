#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Write Blender's factory ``Layout`` workspace as a small reusable .blend asset.

Run inside headless Blender with factory settings::

    blender -b --factory-startup --python tools/make_layout.py

The generated ``addon/plinth/assets/factory_layout.blend`` contains only the standard factory
``Layout`` workspace (and its screen). The startup generator and the save hook append it so every
Plinth-saved file has a stock-friendly fallback workspace even when the file was created from a
minimal seed screen.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = REPO_ROOT / "addon" / "plinth" / "assets" / "factory_layout.blend"


def script_args(argv: list[str] | None = None) -> list[str]:
    if argv is not None:
        return argv
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(script_args(argv))

    import bpy

    workspace = bpy.data.workspaces.get("Layout")
    if workspace is None:
        raise RuntimeError("factory startup has no Layout workspace")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.data.libraries.write(str(output), {workspace})
    print(f"Wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

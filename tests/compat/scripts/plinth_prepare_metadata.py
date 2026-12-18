# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Add both raw and registered ``plinth`` metadata to a copy of a fixture file."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, metadata_snapshot


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: plinth_prepare_metadata.py -- <in.blend> <out.blend>")
    source, target = args[0], args[1]

    import bpy

    module = enable_plinth_from_env()
    result = bpy.ops.wm.open_mainfile(filepath=source, load_ui=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}: {result}")
    scene = bpy.context.scene
    scene["plinth_test_metadata"] = {
        "project": "speaker",
        "revision": 2,
        "tags": ["cmf", "review"],
    }
    target_obj = None
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if obj.type == "MESH":
            target_obj = obj
            break
    if target_obj is None and bpy.data.objects:
        target_obj = sorted(bpy.data.objects, key=lambda item: item.name)[0]
    if target_obj is not None:
        target_obj.plinth.part_key = "part-speaker-body"
        target_obj.plinth.fingerprint = "fp-test-0001"
    result = bpy.ops.wm.save_as_mainfile(filepath=target, copy=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}: {result}")
    emit(
        {
            "source": source,
            "target": target,
            "module": module,
            "metadata": metadata_snapshot(),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

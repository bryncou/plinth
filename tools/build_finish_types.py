# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Author ``addon/plinth/assets/finish_types.blend`` from the finish-type specs.

Run inside the pinned Blender::

    blender -b --factory-startup --python tools/build_finish_types.py [-- --output PATH]

Never hand-edit the generated ``.blend``. The script starts from a file with no
objects, materials or images and writes only the twelve ``PL_Type_<Name>`` shader
node groups plus a summary JSON blob in the file's text block.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "addon") not in sys.path:
    sys.path.insert(0, str(ROOT / "addon"))


def _cli_args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _option(args: list[str], name: str, default: str) -> str:
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return default


def clear_file(bpy) -> None:
    """Remove every datablock from a factory-startup file so only our data is saved."""
    for collection in (
        bpy.data.objects,
        bpy.data.meshes,
        bpy.data.cameras,
        bpy.data.lights,
        bpy.data.materials,
        bpy.data.node_groups,
        bpy.data.worlds,
        bpy.data.collections,
        bpy.data.curves,
        bpy.data.textures,
    ):
        for block in list(collection):
            try:
                collection.remove(block)
            except Exception:  # noqa: BLE001
                pass
    for image in list(bpy.data.images):
        try:
            bpy.data.images.remove(image)
        except Exception:  # noqa: BLE001
            pass


def save_clean(bpy, path: Path) -> None:
    bpy.context.preferences.filepaths.save_version = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {path}: {result}")


def group_summary(tree) -> dict:
    """Return a compact, diffable description of one finish-type node group."""
    inputs = []
    for item in tree.interface.items_tree:
        if item.item_type != "SOCKET":
            continue
        parent = getattr(item, "parent", None)
        default = getattr(item, "default_value", None)
        if hasattr(default, "__len__"):
            default = list(default)
        inputs.append(
            {
                "name": item.name,
                "in_out": item.in_out,
                "socket_type": item.socket_type,
                "panel": getattr(parent, "name", "") if parent is not None else "",
                "default": default,
            }
        )
    return {
        "name": tree.name,
        "plinth_type": str(tree.get("plinth_type", "")),
        "plinth_type_version": int(tree.get("plinth_type_version", 0)),
        "interface": inputs,
        "nodes": sorted(f"{node.bl_idname}" for node in tree.nodes),
        "links": sorted(
            f"{link.from_node.bl_idname}.{link.from_socket.name}"
            f"->{link.to_node.bl_idname}.{link.to_socket.name}"
            for link in tree.links
        ),
    }


def main() -> int:
    import bpy

    args = _cli_args()
    output = Path(
        _option(
            args,
            "--output",
            str(ROOT / "addon" / "plinth" / "assets" / "finish_types.blend"),
        )
    )
    from plinth.core import finishes as core
    from plinth.ui import finish_builder

    clear_file(bpy)
    groups = finish_builder.build_all_finish_type_node_groups(replace=True)
    # Node groups with no users are not written to a .blend; the type library file keeps
    # them with a fake user so each PL_Type_<Name> group is saved and can be appended.
    for group in groups.values():
        group.use_fake_user = True
    summary = {
        "type_count": len(groups),
        "types": [core.finish_type(name).name for name in core.finish_type_names()],
        "groups": [group_summary(groups[name]) for name in core.finish_type_names()],
    }
    text = bpy.data.texts.get("plinth_finish_types.json") or bpy.data.texts.new(
        "plinth_finish_types.json"
    )
    text.clear()
    text.write(json.dumps(summary, indent=1, sort_keys=True))
    save_clean(bpy, output)
    print(
        f"[build_finish_types] wrote {output} with {len(groups)} node groups "
        f"({sum(len(g['nodes']) for g in summary['groups'])} nodes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Author the Studio lighting asset library ``addon/plinth/assets/lighting.blend``.

Run inside the pinned Blender::

    blender -b --factory-startup --python tools/build_lighting.py [-- --output-dir DIR]

The output directory receives ``lighting.blend``: the six studio presets as collection
assets (Softbox area lights + a Ground plane each, with catalogs, metadata and tags), the
shared ``blender_assets.cats.txt`` catalog definition (Finishes + Lighting), and a
``plinth_lighting.json`` summary text. Asset previews are rendered and stored by
``tools/render_lighting.py``. Never hand-edit the generated ``.blend``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "addon") not in sys.path:
    sys.path.insert(0, str(ROOT / "addon"))

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)


def _cli_args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _option(args: list[str], name: str, default: str) -> str:
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return default


def mark_preset_asset(collection, preset) -> None:
    """Mark a preset collection as an asset in the Lighting catalogue."""
    from plinth.core import lighting as core

    collection.asset_mark()
    data = collection.asset_data
    data.description = preset.description
    data.author = "Plinth contributors"
    data.catalog_id = core.catalog_uuid(preset.category)
    for tag in ("plinth", "lighting", preset.category.lower()):
        try:
            data.tags.new(tag, skip_if_exists=True)
        except Exception:  # noqa: BLE001
            pass


def build_library(bpy, output_dir: Path) -> dict:
    """Build every studio preset collection into the current file; returns the summary."""
    from build_finish_types import clear_file, save_clean
    from plinth.core import finishes as finishes_core
    from plinth.core import lighting as core
    from plinth.ui import lighting_builder as builder

    output_dir.mkdir(parents=True, exist_ok=True)
    blend_path = output_dir / "lighting.blend"
    clear_file(bpy)
    scene = bpy.context.scene
    collections = []
    for preset in core.PRESETS:
        collection = bpy.data.collections.new(preset.collection_name)
        scene.collection.children.link(collection)
        collection[core.KEY_PRESET_ID] = preset.id
        collection[core.KEY_ASSSET_KIND] = core.ASSET_KIND
        collection["plinth_rig_collection"] = True
        for spec in preset.softboxes:
            builder.create_softbox_object(
                spec,
                preset,
                scale=1.0,
                centre=(0.0, 0.0, 0.0),
                collection=collection,
                name=f"Softbox {spec.label}",
            )
        ground = builder.ensure_ground_object(scene, preset)
        ground.data = ground.data.copy()
        ground.data.name = f"{ground.data.name.split(' – ')[0]} – {preset.name}"
        ground.name = f"Ground – {preset.name}"
        ground[core.KEY_PRESET_ID] = preset.id
        ground[core.KEY_GROUND] = True
        ground[core.KEY_GROUND_TRANSPARENT] = bool(preset.ground.transparent)
        ground[core.KEY_GROUND_COLOUR] = [float(c) for c in preset.ground.colour[:3]]
        ground[core.KEY_GROUND_ROUGHNESS] = float(preset.ground.roughness)
        ground[core.KEY_GROUND_REFLECTIONS] = float(preset.ground.reflections)
        ground[core.KEY_GROUND_SHADOWS] = bool(preset.ground.shadows)
        ground[core.KEY_GROUND_SHADOW_STRENGTH] = float(preset.ground.shadow_strength)
        ground[core.KEY_GROUND_CYCLORAMA] = bool(preset.ground.cyclorama)
        ground[core.KEY_GROUND_GRADIENT] = (
            [float(c) for pair in preset.ground.gradient_colours for c in pair]
            if preset.ground.gradient_colours is not None
            else []
        )
        ground.data.materials.clear()
        ground.data.materials.append(
            builder._ground_material(preset.ground, name=f"Ground – {preset.name}")
        )
        mark_preset_asset(collection, preset)
        collections.append(collection)
    # Remove ground objects from the scene master collection: they belong to the presets.
    for obj in list(scene.collection.objects):
        if obj.get(core.KEY_GROUND) or obj.get(core.KEY_SOFTBOX):
            scene.collection.objects.unlink(obj)
    catalog_file = output_dir / core.CATALOG_FILE
    catalog_file.write_text(finishes_core.catalog_file_text(), encoding="utf-8")
    summary = {
        "preset_count": len(core.PRESETS),
        "presets": core.preset_summary(),
        "collections": [preset.collection_name for preset in core.PRESETS],
        "catalogs": [
            {
                "uuid": core.catalog_uuid(category),
                "path": core.catalog_path(category),
                "name": category,
            }
            for category in core.CATEGORIES
        ],
    }
    text = bpy.data.texts.get("plinth_lighting.json") or bpy.data.texts.new(
        "plinth_lighting.json"
    )
    text.clear()
    text.write(json.dumps(summary, indent=1, sort_keys=True))
    save_clean(bpy, blend_path)
    print(
        f"[build_lighting] wrote {blend_path} with {len(collections)} studio preset collections; "
        f"catalogs in {catalog_file}"
    )
    return summary


def main() -> int:
    import bpy

    args = _cli_args()
    output_dir = Path(
        _option(args, "--output-dir", str(ROOT / "addon" / "plinth" / "assets"))
    )
    build_library(bpy, output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

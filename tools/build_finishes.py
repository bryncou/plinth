# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Author the starter Finishes asset library ``addon/plinth/assets/finishes.blend``.

Run inside the pinned Blender::

    blender -b --factory-startup --python tools/build_finishes.py [-- --output-dir DIR]

The output directory receives ``finishes.blend`` (sixty-odd asset materials built on the
``PL_Type_<Name>`` node groups, with catalogs, metadata and packed CC0 textures) and the
``blender_assets.cats.txt`` catalog definition next to it. Asset previews are rendered and
stored by ``tools/render_thumbnails.py``. Never hand-edit the generated ``.blend``.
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


def main() -> int:
    import bpy
    from build_finish_types import clear_file, save_clean
    from plinth.core import finishes as core
    from plinth.ui import finish_builder

    args = _cli_args()
    output_dir = Path(
        _option(args, "--output-dir", str(ROOT / "addon" / "plinth" / "assets"))
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    blend_path = output_dir / "finishes.blend"

    clear_file(bpy)
    groups = finish_builder.build_all_finish_type_node_groups(replace=True)
    for spec in core.FINISH_LIBRARY:
        finish_builder.create_finish_material(
            spec, node_group=groups[spec.type], asset=True
        )
    catalog_file = output_dir / core.CATALOG_FILE
    catalog_file.write_text(core.catalog_file_text(), encoding="utf-8")
    summary = {
        "finish_count": len(core.FINISH_LIBRARY),
        "counts": core.library_counts(),
        "catalogs": [
            {
                "uuid": core.catalog_uuid(category),
                "path": core.catalog_path(category),
                "name": category,
            }
            for category in core.CATEGORIES
        ],
        "finishes": [
            {
                "id": spec.id,
                "name": spec.name,
                "category": spec.category,
                "type": spec.type,
                "texture": spec.texture,
            }
            for spec in core.FINISH_LIBRARY
        ],
    }
    text = bpy.data.texts.get("plinth_finishes.json") or bpy.data.texts.new(
        "plinth_finishes.json"
    )
    text.clear()
    text.write(json.dumps(summary, indent=1, sort_keys=True))
    save_clean(bpy, blend_path)
    print(
        f"[build_finishes] wrote {blend_path} with {len(core.FINISH_LIBRARY)} finishes "
        f"and {len(groups)} node groups; catalogs in {catalog_file}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

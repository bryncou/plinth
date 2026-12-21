# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a CAD .blend in stock Blender and report native mesh data survival."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: stock_cad_attributes.py -- <file.blend>")
    source = args[0]
    import bpy

    result = bpy.ops.wm.open_mainfile(filepath=source, load_ui=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}: {result}")
    meshes = []
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if obj.type != "MESH" or obj.data is None:
            continue
        mesh = obj.data
        attribute = mesh.attributes.get("plinth_brep_face")
        material_indices = [int(polygon.material_index) for polygon in mesh.polygons]
        meshes.append(
            {
                "object": obj.name,
                "has_custom_normals": bool(getattr(mesh, "has_custom_normals", False)),
                "corner_normal_count": len(getattr(mesh, "corner_normals", [])),
                "uv_layer_count": len(mesh.uv_layers),
                "material_slots": [str(item.name) for item in mesh.materials if item is not None],
                "polygon_count": len(mesh.polygons),
                "material_index_count": len(material_indices),
                "material_indices": material_indices,
                "brep_face_attribute": attribute is not None,
                "brep_face_count": len(attribute.data) if attribute is not None else 0,
                "brep_face_values": (
                    [int(item.value) for item in attribute.data] if attribute is not None else []
                ),
                "plinth_props": {
                    str(key): value
                    for key, value in obj.items()
                    if str(key).startswith("plinth")
                },
            }
        )
    emit({"file": source, "mesh_count": len(meshes), "meshes": meshes})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

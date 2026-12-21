# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender glTF importer user extension for Plinth CAD imports (Stage 02).

Blender's bundled glTF importer calls hooks on ``glTF2ImportUserExtension``
instances found on enabled add-on modules.  We use them to:

* decode ``TM_brep_faces`` primitive extensions into a per-polygon
  ``plinth_brep_face`` integer attribute on each mesh (B-rep face IDs);
* copy part keys / fingerprints / B-rep cache paths from glTF node extras into
  ``object.plinth`` metadata;
* share one Blender mesh datablock between occurrences of the same part
  definition (instancing).
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any


def _decode_accessor(gltf: Any, accessor_index: Any) -> list[int]:
    try:
        module_name = gltf.__class__.__module__
        root = module_name.split(".io.", 1)[0]
        binary = importlib.import_module(f"{root}.io.imp.gltf2_io_binary")
        values = binary.BinaryData.decode_accessor(gltf, int(accessor_index))
        try:
            values = values.reshape(-1)
        except Exception:  # noqa: BLE001
            pass
        return [int(value) for value in list(values)]
    except Exception:  # noqa: BLE001
        return []


def _primitive_triangle_count(gltf: Any, primitive: Any) -> int:
    try:
        if primitive.indices is not None:
            return int(gltf.data.accessors[primitive.indices].count) // 3
        if primitive.attributes and "POSITION" in primitive.attributes:
            return int(gltf.data.accessors[primitive.attributes["POSITION"]].count) // 3
    except Exception:  # noqa: BLE001
        pass
    return 0


def _extra(extras: Any, name: str) -> Any:
    if not isinstance(extras, dict):
        return None
    value = extras.get(f"plinth_{name}")
    if value is None:
        value = extras.get(name)
    return value


class glTF2ImportUserExtension:
    """Hooks consumed by Blender's bundled glTF importer."""

    extensions: list[Any] = []

    def gather_import_mesh_after_hook(self, pymesh: Any, mesh: Any, gltf: Any) -> None:
        face_ids: list[int] = []
        for primitive in getattr(pymesh, "primitives", None) or []:
            extension: Any = None
            extensions = getattr(primitive, "extensions", None)
            if isinstance(extensions, dict):
                extension = extensions.get("TM_brep_faces")
            if isinstance(extension, dict) and extension.get("faceIndices") is not None:
                ids = _decode_accessor(gltf, extension["faceIndices"])
            else:
                ids = []
            expected = _primitive_triangle_count(gltf, primitive)
            if len(ids) < expected:
                ids = ids + [-1] * (expected - len(ids))
            elif len(ids) > expected > 0:
                ids = ids[:expected]
            face_ids.extend(ids)
        if not face_ids:
            return
        try:
            polygons = len(mesh.polygons)
            if len(face_ids) != polygons:
                if len(face_ids) > polygons:
                    face_ids = face_ids[:polygons]
                else:
                    face_ids = face_ids + [-1] * (polygons - len(face_ids))
            attribute = mesh.attributes.get("plinth_brep_face")
            if attribute is None:
                attribute = mesh.attributes.new("plinth_brep_face", "INT", "FACE")
            attribute.data.foreach_set("value", face_ids)
            mesh.update()
        except Exception:  # noqa: BLE001
            pass

    def gather_import_node_after_hook(
        self, vnode: Any, gltf_node: Any, obj: Any, gltf: Any
    ) -> None:
        if obj is None:
            return
        extras = getattr(gltf_node, "extras", None)
        if not isinstance(extras, dict):
            return
        kind = _extra(extras, "kind")
        part_key = _extra(extras, "part_key")
        if kind == "part" and part_key:
            try:
                group = obj.plinth
                group.part_key = str(part_key)
                group.fingerprint = str(_extra(extras, "fingerprint") or "")
                brep = str(_extra(extras, "brep_cache") or "")
                filename = str(getattr(gltf, "filename", "") or "")
                if brep and filename and not Path(brep).is_absolute():
                    candidate = Path(filename).resolve().parent / brep
                    if candidate.is_file():
                        brep = str(candidate)
                group.brep_cache = brep
            except Exception:  # noqa: BLE001
                pass
            for attr, key in (
                ("plinth_definition_id", "definition_id"),
                ("plinth_cad_path", "cad_path"),
                ("plinth_product_name", "product_name"),
                ("plinth_instance_name", "instance_name"),
                ("plinth_fp", "fp"),
                ("plinth_brep_sha", "brep_sha"),
            ):
                value = _extra(extras, key)
                if value is not None:
                    try:
                        obj[attr] = str(value) if not isinstance(value, str) else value
                    except Exception:  # noqa: BLE001
                        pass

    def gather_import_scene_after_nodes_hook(
        self, gltf_scene: Any, scene: Any, gltf: Any
    ) -> None:
        try:
            import bpy

            groups: dict[str, list[Any]] = {}
            for obj in list(scene.objects):
                if getattr(obj, "type", "") != "MESH":
                    continue
                definition_id = obj.get("plinth_definition_id")
                if not definition_id:
                    continue
                groups.setdefault(str(definition_id), []).append(obj)
            for objects in groups.values():
                if len(objects) <= 1:
                    continue
                shared = objects[0].data
                for other in objects[1:]:
                    old = other.data
                    if old != shared:
                        other.data = shared
                        if old is not None and old.users == 0:
                            try:
                                bpy.data.meshes.remove(old)
                            except Exception:  # noqa: BLE001
                                pass
        except Exception:  # noqa: BLE001
            pass

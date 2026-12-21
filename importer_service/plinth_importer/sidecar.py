# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""JSON sidecar metadata for an imported CAD document (Stage 02)."""

from __future__ import annotations

import json
from typing import Any

from .keys import cad_color_name
from .mesh import MeshedDefinition
from .xcaf import CadDocument, matrix_apply, matrix_translation

RGB = tuple[int, int, int]


def _hex(rgb: RGB) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(int(max(0, min(255, value))) for value in rgb))


def _rgb_list(rgb: RGB) -> list[int]:
    return [int(value) for value in rgb]


def world_bbox_mm(document: CadDocument, meshed: dict[str, MeshedDefinition]) -> list[float]:
    lo = [1e30, 1e30, 1e30]
    hi = [-1e30, -1e30, -1e30]
    found = False
    for node in document.nodes:
        if node.kind != "part":
            continue
        item = meshed.get(node.definition_id)
        if item is None:
            continue
        corners = [
            (x, y, z)
            for x in (item.bbox_min[0], item.bbox_max[0])
            for y in (item.bbox_min[1], item.bbox_max[1])
            for z in (item.bbox_min[2], item.bbox_max[2])
        ]
        for corner in corners:
            point = matrix_apply(node.global_matrix, corner)
            for axis in range(3):
                lo[axis] = min(lo[axis], point[axis])
                hi[axis] = max(hi[axis], point[axis])
            found = True
    if not found:
        return [0.0, 0.0, 0.0]
    return [round((hi[axis] - lo[axis]) * 1000.0, 4) for axis in range(3)]


def _node_depth(document: CadDocument, node_index: int) -> tuple[int, int]:
    """Return ``(node_depth, empty_depth)`` counting root as depth 1."""
    depth = 0
    empties = 0
    current: int | None = node_index
    guard = 0
    while current is not None and guard < 10000:
        guard += 1
        item = document.nodes[current]
        depth += 1
        if item.kind == "empty":
            empties += 1
        current = item.parent
    return depth, empties


def build_sidecar(
    document: CadDocument,
    meshed_definitions: list[MeshedDefinition],
    *,
    quality: str,
    linear_mm: float | None = None,
    angular_deg: float | None = None,
) -> dict[str, Any]:
    meshed_by_id = {item.definition.definition_id: item for item in meshed_definitions}
    definitions: dict[str, Any] = {}
    color_order: list[RGB] = []
    seen_colors: set[RGB] = set()
    part_nodes = [node for node in document.nodes if node.kind == "part"]
    empty_nodes = [node for node in document.nodes if node.kind == "empty"]
    for definition in document.definitions.values():
        item = meshed_by_id.get(definition.definition_id)
        definition_colors: list[RGB] = []
        for rgb in definition.face_rgbs:
            if rgb not in definition_colors:
                definition_colors.append(rgb)
            if rgb not in seen_colors:
                seen_colors.add(rgb)
                color_order.append(rgb)
        face_entries: list[dict[str, Any]] = []
        if item is not None:
            for face in item.faces:
                face_entries.append(
                    {
                        "face_index": int(face.face_index),
                        "rgb": _rgb_list(face.rgb),
                        "hex": _hex(face.rgb),
                        "triangle_count": int(face.triangle_count),
                        "origin": [float(value) for value in face.origin],
                        "normal": [float(value) for value in face.normal],
                    }
                )
        bbox_size_m = item.bbox_size if item is not None else (0.0, 0.0, 0.0)
        entry: dict[str, Any] = {
            "definition_id": definition.definition_id,
            "label_key": definition.label_key,
            "part_key": definition.part_key,
            "product_name": definition.product_name,
            "product_path": definition.product_path,
            "brep_cache": definition.brep_file,
            "fingerprint": str(definition.fp.get("fingerprint", "")),
            "geometric_fingerprint": definition.fp.get("geometric", {}),
            "plinth_fp": json.dumps(
                definition.fp.get("geometric", {}), sort_keys=True, separators=(",", ":")
            ),
            "node_count": int(definition.node_count),
            "occurrence_indices": [int(value) for value in definition.occurrence_indices],
            "face_count": int(definition.face_count),
            "part_rgb": _rgb_list(definition.part_rgb),
            "part_hex": _hex(definition.part_rgb),
            "part_color_name": cad_color_name(definition.part_rgb),
            "face_rgbs": [_rgb_list(rgb) for rgb in definition.face_rgbs],
            "face_colors": [_hex(rgb) for rgb in definition.face_rgbs],
            "material_slots": [
                {"rgb": _rgb_list(rgb), "hex": _hex(rgb), "name": cad_color_name(rgb)}
                for rgb in definition_colors
            ],
            "material_slot_count": len(definition_colors),
            "bbox_size_m": [round(float(value), 9) for value in bbox_size_m],
            "bbox_size_mm": [round(float(value) * 1000.0, 4) for value in bbox_size_m],
            "bbox_min_m": [
                round(float(value), 9) for value in (item.bbox_min if item else (0, 0, 0))
            ],
            "bbox_max_m": [
                round(float(value), 9) for value in (item.bbox_max if item else (0, 0, 0))
            ],
            "vertex_count": int(item.vertex_count if item else 0),
            "triangle_count": int(item.triangle_count if item else 0),
            "linear_deflection_m": float(item.linear_deflection_m if item else 0.0),
            "angular_deflection_rad": float(item.angular_deflection_rad if item else 0.0),
            "faces": face_entries,
        }
        definitions[definition.definition_id] = entry
    definition_list = list(definitions.values())
    instanced_entry = max(
        definition_list, key=lambda entry: entry["node_count"], default=None
    )
    if instanced_entry is not None and instanced_entry["node_count"] <= 1:
        instanced_entry = None
    face_color_entry = next(
        (entry for entry in definition_list if entry["material_slot_count"] > 1), None
    )
    max_empty_depth = 0
    max_hierarchy_depth = 0
    for index in range(len(document.nodes)):
        depth, empties = _node_depth(document, index)
        max_empty_depth = max(max_empty_depth, empties)
        max_hierarchy_depth = max(max_hierarchy_depth, depth)
    nodes: list[dict[str, Any]] = []
    for node in document.nodes:
        node_definition = document.definitions.get(node.definition_id)
        node_brep = node_definition.brep_file if node_definition is not None else ""
        node_entry: dict[str, Any] = {
            "node_id": int(node.node_id),
            "kind": node.kind,
            "name": node.name,
            "product_name": node.product_name,
            "instance_name": node.instance_name,
            "parent": node.parent,
            "children": [int(child) for child in node.children],
            "local_matrix": [float(value) for value in node.local_matrix],
            "global_matrix": [float(value) for value in node.global_matrix],
            "translation": [
                round(float(value), 9)
                for value in matrix_translation(node.global_matrix)
            ],
            "cad_path": node.cad_path,
            "product_path": node.product_path,
            "occurrence_index": node.occurrence_index,
            "part_key": node.part_key,
            "definition_id": node.definition_id,
            "source_name": node.source_name,
            "brep_cache": node_brep,
            "brep_sha": document.file_sha1,
        }
        if node_definition is not None:
            node_entry["fingerprint"] = str(node_definition.fp.get("fingerprint", ""))
            node_entry["face_count"] = int(node_definition.face_count)
        nodes.append(node_entry)
    counts = {
        "object_count": len(document.nodes),
        "mesh_count": len(part_nodes),
        "empty_count": len(empty_nodes),
        "part_count": len(part_nodes),
        "part_definition_count": len(definitions),
        "max_empty_depth": max_empty_depth,
        "max_hierarchy_depth": max_hierarchy_depth,
    }
    sidecar: dict[str, Any] = {
        "schema": "plinth.importer.sidecar",
        "version": 1,
        "source": {
            "name": document.source_name,
            "path": document.source_path,
            "hash": document.file_hash,
            "sha1": document.file_sha1,
            "units": document.units,
        },
        "units": document.units,
        "quality": {
            "preset": quality,
            "linear_mm": linear_mm,
            "angular_deg": angular_deg,
        },
        "heal_changes": int(document.heal_changes),
        "counts": counts,
        **counts,
        "names": [node.name for node in document.nodes],
        "unique_colors": len(color_order),
        "color_hexes": [_hex(rgb) for rgb in color_order],
        "colors": [
            {"rgb": _rgb_list(rgb), "hex": _hex(rgb), "name": cad_color_name(rgb)}
            for rgb in color_order
        ],
        "bbox_size_mm": world_bbox_mm(document, meshed_by_id),
        "instanced_part": (
            {
                "name": instanced_entry["product_name"],
                "object_count": int(instanced_entry["node_count"]),
                "mesh_count": 1,
                "definition_id": instanced_entry["definition_id"],
                "part_key": instanced_entry["part_key"],
            }
            if instanced_entry is not None
            else None
        ),
        "face_color_part": (
            {
                "name": face_color_entry["product_name"],
                "material_slots": int(face_color_entry["material_slot_count"]),
                "min_polygons_per_slot": 1,
                "definition_id": face_color_entry["definition_id"],
            }
            if face_color_entry is not None
            else None
        ),
        "nodes": nodes,
        "definitions": definitions,
        "definitions_by_part_key": {
            entry["part_key"]: entry["definition_id"]
            for entry in definition_list
            if entry["part_key"]
        },
        "parts": [
            {
                "node_id": node["node_id"],
                "name": node["name"],
                "part_key": node["part_key"],
                "definition_id": node["definition_id"],
                "brep_cache": node["brep_cache"],
                "fingerprint": node.get("fingerprint", ""),
                "translation": node["translation"],
            }
            for node in nodes
            if node["kind"] == "part"
        ],
    }
    return sidecar


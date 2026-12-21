# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal binary glTF 2.0 writer with Plinth B-rep face metadata (Stage 02).

We write the GLB directly from our OCCT tessellation rather than going through
cascadio's merged output, because we need one reusable mesh per part definition,
per-face CAD colours/materials, and an exact per-triangle B-rep face ID map.
Coordinates are converted from CAD Z-up to glTF Y-up so Blender's bundled glTF
importer brings parts back in their original CAD orientation.
"""

from __future__ import annotations

import json
import struct
from collections.abc import Sequence
from typing import Any

from .keys import cad_color_name
from .mesh import MeshedDefinition
from .xcaf import CadDocument, Matrix4

RGB = tuple[int, int, int]
Vec = tuple[float, float, float]


def _cad_to_gltf_point(point: Vec) -> Vec:
    x, y, z = point
    return (x, z, -y)


def _cad_to_gltf_normal(normal: Vec) -> Vec:
    x, y, z = normal
    return (x, z, -y)


def _rotate_cad_to_gltf(matrix: Matrix4) -> Matrix4:
    """Return C * M * C^-1 where C maps CAD Z-up vectors to glTF Y-up."""
    c = (1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)
    ct = (1.0, 0.0, 0.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)

    def mul(a: Sequence[float], b: Sequence[float]) -> list[float]:
        out = [0.0] * 16
        for row in range(4):
            for col in range(4):
                out[row * 4 + col] = sum(a[row * 4 + k] * b[k * 4 + col] for k in range(4))
        return out

    result = mul(mul(c, matrix), ct)
    return result


def matrix_to_gltf(matrix: Matrix4) -> list[float]:
    """Convert a row-major CAD 4x4 matrix to glTF column-major Y-up floats."""
    m = _rotate_cad_to_gltf(matrix)
    return [
        m[0], m[4], m[8], m[12],
        m[1], m[5], m[9], m[13],
        m[2], m[6], m[10], m[14],
        m[3], m[7], m[11], m[15],
    ]


def matrix_is_identity(matrix: Matrix4) -> bool:
    identity = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
    return all(abs(float(a) - b) <= 1e-12 for a, b in zip(matrix, identity, strict=True))


class GLBBuilder:
    """Accumulates glTF JSON and binary buffer data, then writes a GLB."""

    def __init__(self) -> None:
        self.binary = bytearray()
        self.buffer_views: list[dict[str, Any]] = []
        self.accessors: list[dict[str, Any]] = []
        self.materials: list[dict[str, Any]] = []
        self.material_by_rgb: dict[RGB, int] = {}
        self.meshes: list[dict[str, Any]] = []
        self.nodes: list[dict[str, Any]] = []
        self.mesh_by_definition: dict[str, int] = {}

    def add_buffer_view(
        self, data: bytes, *, target: int | None = None, stride: int | None = None
    ) -> int:
        while len(self.binary) % 4:
            self.binary.append(0)
        offset = len(self.binary)
        self.binary.extend(data)
        view: dict[str, Any] = {
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(data),
        }
        if target is not None:
            view["target"] = target
        if stride is not None:
            view["byteStride"] = stride
        self.buffer_views.append(view)
        return len(self.buffer_views) - 1

    def add_accessor(
        self,
        data: bytes,
        *,
        component_type: int,
        count: int,
        type_name: str,
        target: int | None = None,
        stride: int | None = None,
        minimum: list[float] | None = None,
        maximum: list[float] | None = None,
    ) -> int:
        view = self.add_buffer_view(data, target=target, stride=stride)
        accessor: dict[str, Any] = {
            "bufferView": view,
            "byteOffset": 0,
            "componentType": component_type,
            "count": int(count),
            "type": type_name,
        }
        if minimum is not None:
            accessor["min"] = [float(value) for value in minimum]
        if maximum is not None:
            accessor["max"] = [float(value) for value in maximum]
        self.accessors.append(accessor)
        return len(self.accessors) - 1

    def material_index(self, rgb: RGB) -> int:
        existing = self.material_by_rgb.get(rgb)
        if existing is not None:
            return existing
        r, g, b = (max(0, min(255, int(value))) for value in rgb)
        color = [r / 255.0, g / 255.0, b / 255.0, 1.0]
        material: dict[str, Any] = {
            "name": cad_color_name((r, g, b)),
            "pbrMetallicRoughness": {
                "baseColorFactor": color,
                "metallicFactor": 0.0,
                "roughnessFactor": 0.65,
            },
            "doubleSided": True,
            "extras": {"plinth_rgb": [r, g, b], "plinth_hex": f"#{r:02X}{g:02X}{b:02X}"},
        }
        self.materials.append(material)
        index = len(self.materials) - 1
        self.material_by_rgb[rgb] = index
        return index


    def add_mesh(self, meshed: MeshedDefinition) -> int:
        definition = meshed.definition
        faces_payload: list[dict[str, Any]] = []
        for face in meshed.faces:
            faces_payload.append(
                {
                    "face_index": int(face.face_index),
                    "type": "brep_face",
                    "color": [int(value) for value in face.rgb],
                    "triangle_count": int(face.triangle_count),
                    "origin": [float(value) for value in face.origin],
                    "normal": [float(value) for value in face.normal],
                }
            )
        primitives: list[dict[str, Any]] = []
        for primitive in meshed.primitives:
            if not primitive.indices or not primitive.positions:
                continue
            positions = [_cad_to_gltf_point(point) for point in primitive.positions]
            normals = [
                _cad_to_gltf_normal(normal)
                for normal in (primitive.normals or [(0.0, 0.0, 1.0)] * len(positions))
            ]
            while len(normals) < len(positions):
                normals.append(_cad_to_gltf_normal((0.0, 0.0, 1.0)))
            uvs = list(primitive.uvs)
            while len(uvs) < len(positions):
                uvs.append((0.0, 0.0))
            xs = [point[0] for point in positions]
            ys = [point[1] for point in positions]
            zs = [point[2] for point in positions]
            position_bytes = b"".join(struct.pack("<fff", *point) for point in positions)
            normal_bytes = b"".join(
                struct.pack("<fff", *normal) for normal in normals[: len(positions)]
            )
            uv_bytes = b"".join(struct.pack("<ff", u, v) for u, v in uvs[: len(positions)])
            pos_accessor = self.add_accessor(
                position_bytes,
                component_type=5126,
                count=len(positions),
                type_name="VEC3",
                target=34962,
                stride=12,
                minimum=[min(xs), min(ys), min(zs)],
                maximum=[max(xs), max(ys), max(zs)],
            )
            normal_accessor = self.add_accessor(
                normal_bytes,
                component_type=5126,
                count=len(positions),
                type_name="VEC3",
                target=34962,
                stride=12,
            )
            uv_accessor = self.add_accessor(
                uv_bytes,
                component_type=5126,
                count=len(positions),
                type_name="VEC2",
                target=34962,
                stride=8,
            )
            flat_indices = [index for triangle in primitive.indices for index in triangle]
            if len(positions) <= 65535:
                index_bytes = b"".join(struct.pack("<H", index) for index in flat_indices)
                index_component = 5123
            else:
                index_bytes = b"".join(struct.pack("<I", index) for index in flat_indices)
                index_component = 5125
            index_accessor = self.add_accessor(
                index_bytes,
                component_type=index_component,
                count=len(flat_indices),
                type_name="SCALAR",
                target=34963,
            )
            face_bytes = b"".join(
                struct.pack("<I", int(face_id)) for face_id in primitive.face_indices
            )
            face_accessor = self.add_accessor(
                face_bytes,
                component_type=5125,
                count=len(primitive.face_indices),
                type_name="SCALAR",
            )
            extension = {
                "faceIndices": face_accessor,
                "faces": faces_payload,
                "materials": [],
            }
            primitives.append(
                {
                    "attributes": {
                        "POSITION": pos_accessor,
                        "NORMAL": normal_accessor,
                        "TEXCOORD_0": uv_accessor,
                    },
                    "indices": index_accessor,
                    "material": self.material_index(primitive.rgb),
                    "mode": 4,
                    "extensions": {"TM_brep_faces": extension},
                }
            )
        mesh: dict[str, Any] = {
            "name": definition.product_name,
            "primitives": primitives,
            "extras": {
                "definition_id": definition.definition_id,
                "product_name": definition.product_name,
                "part_key": definition.part_key,
                "face_count": int(definition.face_count),
            },
        }
        self.meshes.append(mesh)
        index = len(self.meshes) - 1
        self.mesh_by_definition[definition.definition_id] = index
        return index

    def add_document_nodes(self, document: CadDocument) -> None:
        """Append glTF nodes mirroring the CadDocument hierarchy (node ids match)."""
        roots: list[int] = []
        for node in document.nodes:
            payload: dict[str, Any] = {"name": node.name}
            if node.children:
                payload["children"] = [int(child) for child in node.children]
            else:
                payload["children"] = []
            if node.kind == "part":
                mesh_index = self.mesh_by_definition.get(node.definition_id)
                if mesh_index is not None:
                    payload["mesh"] = mesh_index
            if not matrix_is_identity(node.local_matrix):
                payload["matrix"] = matrix_to_gltf(node.local_matrix)
            definition = document.definitions.get(node.definition_id)
            fingerprint = ""
            brep_file = ""
            if definition is not None:
                fingerprint = str(definition.fp.get("fingerprint", ""))
                brep_file = definition.brep_file
            extras: dict[str, Any] = {
                "plinth_kind": node.kind,
                "plinth_name": node.name,
                "plinth_product_name": node.product_name,
                "plinth_instance_name": node.instance_name,
                "plinth_cad_path": node.cad_path,
                "plinth_product_path": node.product_path,
            }
            if node.kind == "part":
                extras.update(
                    {
                        "plinth_part_key": node.part_key,
                        "plinth_definition_id": node.definition_id,
                        "plinth_fingerprint": fingerprint,
                        "plinth_brep_sha": document.file_sha1,
                        "plinth_fp": json.dumps(
                            (definition.fp.get("geometric", {}) if definition else {}),
                            sort_keys=True,
                            separators=(",", ":"),
                        ),
                        "plinth_brep_cache": brep_file,
                        "plinth_occurrence_index": int(node.occurrence_index or 0),
                        "plinth_face_count": int(definition.face_count) if definition else 0,
                        "plinth_cad_color": cad_color_name(
                            definition.part_rgb if definition is not None else (176, 176, 176)
                        ),
                    }
                )
            payload["extras"] = extras
            self.nodes.append(payload)
            if node.parent is None:
                roots.append(int(node.node_id))
        self.roots = roots

    def gltf_dict(self) -> dict[str, Any]:
        return {
            "asset": {
                "version": "2.0",
                "generator": "Plinth importer 1.0 (Open CASCADE Technology 8.0)",
            },
            "scene": 0,
            "scenes": [{"name": "Plinth CAD", "nodes": getattr(self, "roots", [])}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "materials": self.materials,
            "accessors": self.accessors,
            "bufferViews": self.buffer_views,
            "buffers": [{"byteLength": len(self.binary)}],
            "extensionsUsed": ["TM_brep_faces"],
        }

    def write_glb(self, path: Any) -> None:
        json_bytes = json.dumps(self.gltf_dict(), separators=(",", ":")).encode("utf-8")
        while len(json_bytes) % 4:
            json_bytes += b" "
        binary_bytes = bytes(self.binary)
        while len(binary_bytes) % 4:
            binary_bytes += b"\x00"
        total = 12 + 8 + len(json_bytes) + 8 + len(binary_bytes)
        with open(path, "wb") as handle:
            handle.write(struct.pack("<4sII", b"glTF", 2, total))
            handle.write(struct.pack("<I4s", len(json_bytes), b"JSON"))
            handle.write(json_bytes)
            handle.write(struct.pack("<I4s", len(binary_bytes), b"BIN\x00"))
            handle.write(binary_bytes)


def build_glb(
    document: CadDocument, meshed_definitions: list[MeshedDefinition], path: Any
) -> dict[str, Any]:
    """Write the document's GLB and return a small summary for the sidecar."""
    builder = GLBBuilder()
    for meshed in meshed_definitions:
        builder.add_mesh(meshed)
    builder.add_document_nodes(document)
    builder.write_glb(path)
    return {
        "mesh_count": len(builder.meshes),
        "material_count": len(builder.materials),
        "node_count": len(builder.nodes),
        "gltf": builder.gltf_dict(),
    }


#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Print smoothness metrics for a worker GLB against its source STEP (OCP)."""

from __future__ import annotations

import json
import math
import struct
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "importer_service") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "importer_service"))


def _parse_glb(path: Path) -> tuple[dict[str, Any], bytes]:
    raw = path.read_bytes()
    offset = 12
    document: dict[str, Any] | None = None
    binary = b""
    while offset < len(raw):
        length, kind = struct.unpack("<I4s", raw[offset : offset + 8])
        offset += 8
        chunk = raw[offset : offset + length]
        offset += length
        if kind == b"JSON":
            document = json.loads(chunk)
        elif kind == b"BIN\x00":
            binary = chunk
    assert document is not None
    return document, binary


def _read_accessor(document: dict[str, Any], binary: bytes, index: int) -> list[Any]:
    accessor = document["accessors"][index]
    view = document["bufferViews"][accessor["bufferView"]]
    start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    count = accessor["count"]
    component = accessor["componentType"]
    formats = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}
    sizes = {5121: 1, 5123: 2, 5125: 4, 5126: 4}
    components = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[accessor["type"]]
    code = formats[component]
    stride = view.get("byteStride", sizes[component] * components)
    values: list[Any] = []
    for item in range(count):
        base = start + item * stride
        unpacked = struct.unpack_from("<" + code * components, binary, base)
        values.append(unpacked[0] if components == 1 else unpacked)
    return values


def _corners(
    glb_path: Path,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], int]]:
    gltf, binary = _parse_glb(glb_path)
    corners: list[tuple[tuple[float, float, float], tuple[float, float, float], int]] = []
    for mesh in gltf["meshes"]:
        for primitive in mesh["primitives"]:
            positions = _read_accessor(gltf, binary, primitive["attributes"]["POSITION"])
            normals = _read_accessor(gltf, binary, primitive["attributes"]["NORMAL"])
            indices = _read_accessor(gltf, binary, primitive["indices"])
            face_ids = _read_accessor(
                gltf, binary, primitive["extensions"]["TM_brep_faces"]["faceIndices"]
            )
            for tri in range(len(indices) // 3):
                ids = indices[tri * 3 : tri * 3 + 3]
                for vertex_index in ids:
                    corners.append(
                        (
                            tuple(float(v) for v in positions[vertex_index]),
                            tuple(float(v) for v in normals[vertex_index]),
                            int(face_ids[tri]),
                        )
                    )
    return corners


def metrics(glb_path: Path, step_path: Path) -> dict[str, float]:
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_REVERSED
    from plinth_importer.xcaf import face_shapes, read_cad

    document = read_cad(step_path)
    definition = next(iter(document.definitions.values()))
    faces = face_shapes(definition.shape)
    corners = _corners(glb_path)
    worst_polygon = 0.0
    for index in range(0, len(corners), 3):
        tri = corners[index : index + 3]
        if len(tri) < 3:
            break
        p0, p1, p2 = tri[0][0], tri[1][0], tri[2][0]
        e1 = [p1[k] - p0[k] for k in range(3)]
        e2 = [p2[k] - p0[k] for k in range(3)]
        geometric = [
            e1[1] * e2[2] - e1[2] * e2[1],
            e1[2] * e2[0] - e1[0] * e2[2],
            e1[0] * e2[1] - e1[1] * e2[0],
        ]
        glen = math.sqrt(sum(v * v for v in geometric))
        if glen <= 1e-18:
            continue
        geometric = [v / glen for v in geometric]
        for _p, normal, _face_id in tri:
            nlen = math.sqrt(sum(v * v for v in normal))
            dot = max(-1.0, min(1.0, sum(geometric[k] * normal[k] / nlen for k in range(3))))
            worst_polygon = max(worst_polygon, math.degrees(math.acos(dot)))
    groups: dict[tuple[float, float, float], list[tuple[float, float, float]]] = defaultdict(list)
    for position, normal, _face_id in corners:
        length = math.sqrt(sum(value * value for value in normal))
        unit = (normal[0] / length, normal[1] / length, normal[2] / length)
        groups[tuple(round(value, 6) for value in position)].append(unit)
    worst_join = 0.0
    for normals in groups.values():
        unique: list[tuple[float, float, float]] = []
        for normal in normals:
            same = any(
                sum(normal[k] * other[k] for k in range(3)) > 1.0 - 1e-12
                for other in unique
            )
            if not same:
                unique.append(normal)
        for i in range(len(unique)):
            for j in range(i + 1, len(unique)):
                dot = max(-1.0, min(1.0, sum(unique[i][k] * unique[j][k] for k in range(3))))
                worst_join = max(worst_join, math.degrees(math.acos(dot)))
    step = max(1, len(corners) // 200)
    worst_analytic = 0.0
    for position, normal, face_id in corners[::step][:200]:
        cad_point = (position[0], -position[2], position[1])
        cad_normal = (normal[0], -normal[2], normal[1])
        face = faces[face_id]
        surface = BRep_Tool.Surface_s(face)
        projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*cad_point), surface)
        if not projection.IsDone():
            continue
        u, v = projection.LowerDistanceParameters()
        props = BRepLProp_SLProps(BRepAdaptor_Surface(face), 2, 1e-7)
        props.SetParameters(u, v)
        if not props.IsNormalDefined():
            props.SetParameters(u + 1e-6, v)
        if not props.IsNormalDefined():
            continue
        nv = props.Normal()
        sign = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
        analytic = (nv.X() * sign, nv.Y() * sign, nv.Z() * sign)
        alen = math.sqrt(sum(value * value for value in analytic))
        nlen = math.sqrt(sum(value * value for value in cad_normal))
        dot = max(
            -1.0,
            min(1.0, sum(analytic[k] * cad_normal[k] for k in range(3)) / (alen * nlen)),
        )
        worst_analytic = max(worst_analytic, math.degrees(math.acos(dot)))
    return {
        "max_polygon_angle": worst_polygon,
        "max_join_angle": worst_join,
        "max_analytic_deviation": worst_analytic,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        raise SystemExit("usage: normal_metrics.py <model.glb> <model.step>")
    print(json.dumps(metrics(Path(argv[0]), Path(argv[1])), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))


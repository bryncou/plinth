# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""OCCT tessellation for Plinth part definitions (Stage 02).

Each face is meshed with per-face duplicated vertices so per-face colours,
smooth normals, UVs and B-rep face IDs stay aligned without relying on vertex
sharing between faces.  Geometry is in metres in CAD coordinates (Z up); the
GLB writer converts to glTF's Y-up convention.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.IMeshTools import IMeshTools_Parameters
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location

from .quality import deflection_for_part
from .xcaf import PartDefinition

Vec = tuple[float, float, float]
RGB = tuple[int, int, int]


@dataclass
class PrimitiveData:
    rgb: RGB
    positions: list[Vec] = field(default_factory=list)
    normals: list[Vec] = field(default_factory=list)
    uvs: list[tuple[float, float]] = field(default_factory=list)
    indices: list[tuple[int, int, int]] = field(default_factory=list)
    face_indices: list[int] = field(default_factory=list)


@dataclass
class FaceInfo:
    face_index: int
    rgb: RGB
    triangle_count: int = 0
    normal: Vec = (0.0, 0.0, 0.0)
    origin: Vec = (0.0, 0.0, 0.0)


@dataclass
class MeshedDefinition:
    definition: PartDefinition
    primitives: list[PrimitiveData]
    faces: list[FaceInfo]
    bbox_min: Vec
    bbox_max: Vec
    vertex_count: int
    triangle_count: int
    linear_deflection_m: float
    angular_deflection_rad: float
    finger_print: str = ""

    @property
    def bbox_size(self) -> Vec:
        return (
            self.bbox_max[0] - self.bbox_min[0],
            self.bbox_max[1] - self.bbox_min[1],
            self.bbox_max[2] - self.bbox_min[2],
        )


def _normalize(vector: Vec) -> Vec:
    length = math.sqrt(vector[0] ** 2 + vector[1] ** 2 + vector[2] ** 2)
    if length <= 1e-18:
        return (0.0, 0.0, 1.0)
    return (vector[0] / length, vector[1] / length, vector[2] / length)


def _cross(a: Vec, b: Vec) -> Vec:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def shape_bbox(shape: Any) -> tuple[Vec, Vec]:
    """Return the inclusive CAD bounding box of a shape in metres."""
    box = Bnd_Box()
    try:
        BRepBndLib.AddOptimal_s(shape, box, False, False)
    except Exception:  # noqa: BLE001
        BRepBndLib.Add_s(shape, box)
    lo = box.CornerMin()
    hi = box.CornerMax()
    return ((lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z()))


def _transform_point(point: Any, location: TopLoc_Location) -> Vec:
    if location is not None and not location.IsIdentity():
        transformed = point.Transformed(location.Transformation())
        return (transformed.X(), transformed.Y(), transformed.Z())
    return (point.X(), point.Y(), point.Z())


def _transform_normal(normal: Vec, location: TopLoc_Location) -> Vec:
    if location is None or location.IsIdentity():
        return _normalize(normal)
    from OCP.gp import gp_Vec

    vector = gp_Vec(normal[0], normal[1], normal[2]).Transformed(location.Transformation())
    return _normalize((vector.X(), vector.Y(), vector.Z()))


def _surface_props(face: Any) -> BRepLProp_SLProps | None:
    try:
        surface = BRepAdaptor_Surface(face)
        return BRepLProp_SLProps(surface, 2, 1e-7)
    except Exception:  # noqa: BLE001
        return None


def _surface_normal(
    props: BRepLProp_SLProps | None,
    u: float,
    v: float,
    sign: float,
    location: TopLoc_Location,
) -> Vec | None:
    if props is None:
        return None
    try:
        props.SetParameters(u, v)
        if not props.IsNormalDefined():
            return None
        normal = props.Normal()
        return _transform_normal(
            (normal.X() * sign, normal.Y() * sign, normal.Z() * sign), location
        )
    except Exception:  # noqa: BLE001
        return None


def _sum_vectors(vectors: list[Vec]) -> Vec:
    return (
        sum(item[0] for item in vectors),
        sum(item[1] for item in vectors),
        sum(item[2] for item in vectors),
    )


def _face_mesh(face: Any, face_index: int, rgb: RGB) -> tuple[PrimitiveData | None, FaceInfo]:
    location = TopLoc_Location()
    triangulation = BRep_Tool.Triangulation_s(face, location)
    info = FaceInfo(face_index=face_index, rgb=rgb)
    if triangulation is None or triangulation.NbNodes() == 0 or triangulation.NbTriangles() == 0:
        return None, info
    try:
        sign = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
    except Exception:  # noqa: BLE001
        sign = 1.0
    props = _surface_props(face)
    count = triangulation.NbNodes()
    positions: list[Vec] = []
    normals: list[Vec | None] = []
    uvs: list[tuple[float, float]] = []
    for node in range(1, count + 1):
        positions.append(_transform_point(triangulation.Node(node), location))
        try:
            uv = triangulation.UVNode(node)
            u, v = float(uv.X()), float(uv.Y())
        except Exception:  # noqa: BLE001
            u, v = 0.0, 0.0
        uvs.append((u, v))
        normals.append(_surface_normal(props, u, v, sign, location))
    primitive = PrimitiveData(rgb=rgb, positions=positions, uvs=uvs)
    # (i1, i2, i3, geometric, centroid, area_vector, uv_centroid)
    triangles: list[tuple[int, int, int, Vec, Vec, Vec, tuple[float, float]]] = []
    for tri_index in range(1, triangulation.NbTriangles() + 1):
        try:
            n1, n2, n3 = triangulation.Triangle(tri_index).Get()
        except Exception:  # noqa: BLE001
            continue
        i1, i2, i3 = int(n1) - 1, int(n2) - 1, int(n3) - 1
        if min(i1, i2, i3) < 0 or max(i1, i2, i3) >= count:
            continue
        p1, p2, p3 = positions[i1], positions[i2], positions[i3]
        cross = _cross(_sub(p2, p1), _sub(p3, p1))
        if _dot(cross, cross) <= 1e-40:
            continue
        known: list[Vec] = []
        for index in (i1, i2, i3):
            node_normal = normals[index]
            if node_normal is not None:
                known.append(node_normal)
        cu = (uvs[i1][0] + uvs[i2][0] + uvs[i3][0]) / 3.0
        cv = (uvs[i1][1] + uvs[i2][1] + uvs[i3][1]) / 3.0
        # Prefer the surface normal at the triangle centroid: a node normal at
        # a degenerate pole can be reported as defined yet point the wrong way.
        average = _surface_normal(props, cu, cv, sign, location)
        if average is None:
            average = _normalize(_sum_vectors(known)) if known else _normalize(cross)
        if _dot(cross, average) < 0.0:
            i2, i3 = i3, i2
            p2, p3 = p3, p2
            cross = _cross(_sub(p2, p1), _sub(p3, p1))
        centroid = (
            (p1[0] + p2[0] + p3[0]) / 3.0,
            (p1[1] + p2[1] + p3[1]) / 3.0,
            (p1[2] + p2[2] + p3[2]) / 3.0,
        )
        triangles.append((i1, i2, i3, _normalize(cross), centroid, cross, (cu, cv)))
    if not triangles:
        return None, info
    node_triangles: dict[int, list[int]] = {}
    for tri_index, (i1, i2, i3, *_rest) in enumerate(triangles):
        for node_index in (i1, i2, i3):
            node_triangles.setdefault(node_index, []).append(tri_index)
    resolved: list[Vec] = []
    for node_index in range(count):
        adjacent = node_triangles.get(node_index, [])
        if adjacent:
            geometric_hint = _normalize(
                _sum_vectors([triangles[index][5] for index in adjacent])
            )
        else:
            geometric_hint = _normalize(_sum_vectors([item[5] for item in triangles]))
        normal = normals[node_index]
        if normal is not None and _dot(normal, geometric_hint) > 0.0:
            resolved.append(normal)
            continue
        fallback: Vec | None = None
        if adjacent:
            uv_centroids = [triangles[index][6] for index in adjacent]
            centroid_u = sum(item[0] for item in uv_centroids) / len(uv_centroids)
            centroid_v = sum(item[1] for item in uv_centroids) / len(uv_centroids)
            u, v = uvs[node_index]
            for fraction in (0.005, 0.02, 0.05, 0.2, 0.5, 1.0):
                nu = u + (centroid_u - u) * fraction
                nv = v + (centroid_v - v) * fraction
                candidate = _surface_normal(props, nu, nv, sign, location)
                # At a pole the triangulation UV can be a placeholder (for
                # example (0, 0)); a tiny nudge from it may land on a valid but
                # unrelated/opposite part of the surface. Only accept a nudged
                # normal that agrees with the local oriented geometry.
                if candidate is not None and _dot(candidate, geometric_hint) > 0.0:
                    fallback = candidate
                    break
            if fallback is None:
                # Area-weighted average of the oriented geometric normals of
                # the triangles that actually use this node. Never an
                # unrelated triangle.
                fallback = geometric_hint
        else:
            fallback = geometric_hint
        resolved.append(fallback)
    primitive.normals = resolved
    normal_sum = (0.0, 0.0, 0.0)
    origin_sum = (0.0, 0.0, 0.0)
    for i1, i2, i3, normal_vec, centroid, _area, _uv in triangles:
        primitive.indices.append((i1, i2, i3))
        primitive.face_indices.append(face_index)
        normal_sum = (
            normal_sum[0] + normal_vec[0],
            normal_sum[1] + normal_vec[1],
            normal_sum[2] + normal_vec[2],
        )
        origin_sum = (
            origin_sum[0] + centroid[0],
            origin_sum[1] + centroid[1],
            origin_sum[2] + centroid[2],
        )
    count_tris = len(triangles)
    info.triangle_count = count_tris
    info.normal = _normalize(normal_sum)
    info.origin = (
        origin_sum[0] / count_tris,
        origin_sum[1] / count_tris,
        origin_sum[2] / count_tris,
    )
    return primitive, info



def tessellate_definition(
    definition: PartDefinition,
    preset: str = "standard",
    *,
    linear_mm: float | None = None,
    angular_deg: float | None = None,
) -> MeshedDefinition:
    """Tessellate one part definition using the requested quality preset."""
    shape = definition.shape
    bbox_min, bbox_max = shape_bbox(shape)
    bbox_size = (
        bbox_max[0] - bbox_min[0],
        bbox_max[1] - bbox_min[1],
        bbox_max[2] - bbox_min[2],
    )
    linear, angle = deflection_for_part(
        bbox_size, preset, linear_mm=linear_mm, angular_deg=angular_deg
    )
    params = IMeshTools_Parameters()
    params.Deflection = float(linear)
    params.Angle = float(angle)
    params.Relative = False
    params.InParallel = True
    try:
        mesh_tool = BRepMesh_IncrementalMesh(shape, params)
        mesh_tool.Perform()
    except Exception:  # noqa: BLE001
        pass
    primitives_by_rgb: dict[RGB, PrimitiveData] = {}
    primitives: list[PrimitiveData] = []
    faces_info: list[FaceInfo] = []
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    face_index = 0
    while explorer.More():
        face = TopoDS.Face(explorer.Current())
        rgb = (
            definition.face_rgbs[face_index]
            if face_index < len(definition.face_rgbs)
            else definition.part_rgb
        )
        primitive, info = _face_mesh(face, face_index, rgb)
        faces_info.append(info)
        if primitive is not None and primitive.indices:
            group = primitives_by_rgb.get(rgb)
            if group is None:
                group = PrimitiveData(rgb=rgb)
                primitives_by_rgb[rgb] = group
                primitives.append(group)
            offset = len(group.positions)
            group.positions.extend(primitive.positions)
            group.normals.extend(primitive.normals)
            group.uvs.extend(primitive.uvs)
            group.indices.extend(
                (a + offset, b + offset, c + offset) for a, b, c in primitive.indices
            )
            group.face_indices.extend(primitive.face_indices)
        face_index += 1
        explorer.Next()
    all_positions = [position for primitive in primitives for position in primitive.positions]
    if all_positions:
        bbox_min = (
            min(position[0] for position in all_positions),
            min(position[1] for position in all_positions),
            min(position[2] for position in all_positions),
        )
        bbox_max = (
            max(position[0] for position in all_positions),
            max(position[1] for position in all_positions),
            max(position[2] for position in all_positions),
        )
    vertex_count = sum(len(primitive.positions) for primitive in primitives)
    triangle_count = sum(len(primitive.indices) for primitive in primitives)
    return MeshedDefinition(
        definition=definition,
        primitives=primitives,
        faces=faces_info,
        bbox_min=bbox_min,
        bbox_max=bbox_max,
        vertex_count=vertex_count,
        triangle_count=triangle_count,
        linear_deflection_m=float(linear),
        angular_deflection_rad=float(angle),
    )

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read STEP/IGES assemblies through OCCT XCAF into a plain Python model.

The reading approach follows STEPper Reborn's XCAF reader (see
``vendor/stepper_reborn/VENDOR.toml``): colours and names come from XCAF,
assemblies become instance empties and parts reuse one prototype shape.  The
worker runs this in its own process so OCCT crashes cannot reach Blender.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from OCP.collections import Sequence_TDF_Label
from OCP.IFSelect import IFSelect_RetDone
from OCP.Quantity import Quantity_Color
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_AsciiString, TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_Tool
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.UnitsMethods import UnitsMethods_LengthUnit_Meter
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import (
    XCAFDoc_ColorCurv,
    XCAFDoc_ColorGen,
    XCAFDoc_ColorSurf,
    XCAFDoc_DocumentTool,
)

from .keys import DEFAULT_CAD_RGB, clean_name, part_key, rgb_from_quantity
from .units import read_step_units

Vec = tuple[float, float, float]
RGB = tuple[int, int, int]
Matrix4 = list[float]  # row-major 16 floats

class CadImportError(ValueError):
    """Raised when a CAD file cannot be read or contains no importable shapes."""


IDENTITY: Matrix4 = [
    1.0, 0.0, 0.0, 0.0,
    0.0, 1.0, 0.0, 0.0,
    0.0, 0.0, 1.0, 0.0,
    0.0, 0.0, 0.0, 1.0,
]


def matrix_identity() -> Matrix4:
    return list(IDENTITY)


def matrix_mul(a: Matrix4, b: Matrix4) -> Matrix4:
    out = [0.0] * 16
    for row in range(4):
        for col in range(4):
            out[row * 4 + col] = sum(a[row * 4 + k] * b[k * 4 + col] for k in range(4))
    return out


def matrix_translate(x: float, y: float, z: float) -> Matrix4:
    return [1.0, 0.0, 0.0, x, 0.0, 1.0, 0.0, y, 0.0, 0.0, 1.0, z, 0.0, 0.0, 0.0, 1.0]


def matrix_from_trsf(trsf: Any) -> Matrix4:
    """Return a row-major 4x4 matrix from an OCCT ``gp_Trsf``."""
    matrix = matrix_identity()
    try:
        if trsf.Form() == 0:  # gp_Identity
            return matrix
    except Exception:  # noqa: BLE001
        pass
    for row in range(1, 4):
        for col in range(1, 5):
            matrix[(row - 1) * 4 + (col - 1)] = float(trsf.Value(row, col))
    return matrix


def matrix_apply(matrix: Matrix4, point: Vec) -> Vec:
    x, y, z = point
    return (
        matrix[0] * x + matrix[1] * y + matrix[2] * z + matrix[3],
        matrix[4] * x + matrix[5] * y + matrix[6] * z + matrix[7],
        matrix[8] * x + matrix[9] * y + matrix[10] * z + matrix[11],
    )


def matrix_translation(matrix: Matrix4) -> Vec:
    return (matrix[3], matrix[7], matrix[11])


@dataclass
class PartDefinition:
    """One shared mesh prototype (a single XCAF simple-shape label)."""

    definition_id: str
    label_key: str
    product_name: str
    product_path: str
    shape: Any
    face_rgbs: list[RGB]
    part_rgb: RGB
    face_count: int
    occurrence_indices: list[int] = field(default_factory=list)
    part_key: str = ""
    brep_file: str = ""
    fp: dict[str, Any] = field(default_factory=dict)
    node_count: int = 0


@dataclass
class CadNode:
    """One instance in the hierarchy: an assembly Empty or a part mesh object."""

    node_id: int
    kind: str  # "empty" | "part"
    name: str
    product_name: str
    instance_name: str
    parent: int | None
    children: list[int]
    local_matrix: Matrix4
    global_matrix: Matrix4
    cad_path: str
    product_path: str
    occurrence_index: int | None = None
    part_key: str = ""
    definition_id: str = ""
    source_name: str = ""


@dataclass
class CadDocument:
    nodes: list[CadNode]
    definitions: dict[str, PartDefinition]
    units: dict[str, object]
    file_hash: str
    source_name: str
    source_path: str
    file_sha1: str = ""
    heal_changes: int = 0


def entry_of(label: TDF_Label) -> str:
    """Return the XCAF label entry path (e.g. ``0:1:1:1``)."""
    try:
        entry = TCollection_AsciiString()
        TDF_Tool.Entry_s(label, entry)
        text = str(entry.ToCString())
        if text:
            return text
    except Exception:  # noqa: BLE001
        pass
    return ""


def name_of(label: TDF_Label) -> str:
    """Read a TDataStd_Name from a shape/assembly/component label.

    Only call this for product, assembly and component labels.  OCCT 8.0 can
    crash when querying this attribute on an anonymous XCAF sub-shape label, so
    face/edge sub-labels never pass through here.
    """
    try:
        attr = TDataStd_Name()
        if label.FindAttribute(TDataStd_Name.GetID_s(), attr):
            return str(attr.Get().ToExtString())
    except Exception:  # noqa: BLE001
        pass
    return ""


def label_key(label: TDF_Label) -> str:
    """Return a stable key for an XCAF label from its ancestor tags."""
    parts: list[str] = []
    current = label
    for _ in range(64):
        try:
            if current.IsNull():
                break
            parts.append(str(current.Tag()))
            current = current.Father()
        except Exception:  # noqa: BLE001
            break
    return "/".join(reversed(parts))


def query_rgb(color_tool: Any, shape: Any) -> RGB | None:
    """Return the XCAF surface/generic/curve colour for a shape as 8-bit RGB."""
    for color_type in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen, XCAFDoc_ColorCurv):
        try:
            color = Quantity_Color()
            if color_tool.GetColor(shape, color_type, color):
                return rgb_from_quantity(color)
        except Exception:  # noqa: BLE001
            continue
    return None


def face_shapes(shape: Any) -> list[Any]:
    faces = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        faces.append(TopoDS.Face(explorer.Current()))
        explorer.Next()
    return faces


def face_color_map(
    shape_tool: Any, color_tool: Any, label: TDF_Label, shape: Any
) -> list[RGB | None]:
    """Return per-face RGB (in the face order of ``shape``) from XCAF sub-shape colours."""
    faces = face_shapes(shape)
    result: list[RGB | None] = [None] * len(faces)
    sub_labels = Sequence_TDF_Label()
    try:
        shape_tool.GetSubShapes_s(label, sub_labels)
    except Exception:  # noqa: BLE001
        return result
    sub_colors: list[tuple[Any, RGB]] = []
    for index in range(1, sub_labels.Length() + 1):
        sub_label = sub_labels.Value(index)
        try:
            sub_shape = shape_tool.GetShape_s(sub_label)
            if sub_shape is None or sub_shape.IsNull():
                continue
            if sub_shape.ShapeType() != TopAbs_FACE:
                continue
            rgb = query_rgb(color_tool, sub_shape)
            if rgb is not None:
                sub_colors.append((sub_shape, rgb))
        except Exception:  # noqa: BLE001
            continue
    if not sub_colors:
        return result
    for face_index, face in enumerate(faces):
        for sub_shape, rgb in sub_colors:
            try:
                if face.IsSame(sub_shape):
                    result[face_index] = rgb
                    break
            except Exception:  # noqa: BLE001
                continue
    return result


def heal_shape(shape: Any) -> tuple[Any, bool]:
    """Run OCCT ``ShapeFix_Shape`` healing; return ``(shape_to_use, changed)``."""
    try:
        from OCP.ShapeFix import ShapeFix_Shape

        fixer = ShapeFix_Shape(shape)
        fixer.SetPrecision(1e-7)
        fixer.SetMaxTolerance(1e-4)
        fixer.Perform()
        healed = fixer.Shape()
        if healed is None or healed.IsNull():
            return shape, False
        if not face_shapes(healed):
            return shape, False
        changed = not bool(healed.IsSame(shape))
        return healed, changed
    except Exception:  # noqa: BLE001
        return shape, False


def transform_for_label(shape_tool: Any, label: TDF_Label) -> Matrix4:
    try:
        location = shape_tool.GetLocation_s(label)
        return matrix_from_trsf(location.Transformation())
    except Exception:  # noqa: BLE001
        return matrix_identity()



class _Reader:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.nodes: list[CadNode] = []
        self.definitions: dict[str, PartDefinition] = {}
        self.counter_by_path: dict[str, int] = {}
        self.heal_changes = 0
        self.shape_tool: Any = None
        self.color_tool: Any = None

    def _add_node(
        self,
        *,
        kind: str,
        name: str,
        product_name: str,
        instance_name: str,
        parent: int | None,
        local_matrix: Matrix4,
        global_matrix: Matrix4,
        cad_path: str,
        product_path: str,
        occurrence_index: int | None = None,
        part_key_value: str = "",
        definition_id: str = "",
        source_name: str = "",
    ) -> CadNode:
        node = CadNode(
            node_id=len(self.nodes),
            kind=kind,
            name=name,
            product_name=product_name,
            instance_name=instance_name,
            parent=parent,
            children=[],
            local_matrix=local_matrix,
            global_matrix=global_matrix,
            cad_path=cad_path,
            product_path=product_path,
            occurrence_index=occurrence_index,
            part_key=part_key_value,
            definition_id=definition_id,
            source_name=source_name,
        )
        self.nodes.append(node)
        if parent is not None:
            self.nodes[parent].children.append(node.node_id)
        return node

    def _make_definition(
        self, ref_label: TDF_Label, product_name: str, product_path: str
    ) -> PartDefinition:
        key = label_key(ref_label)
        definition_id = hashlib.sha1(key.encode()).hexdigest()[:16]
        existing = self.definitions.get(definition_id)
        if existing is not None:
            return existing
        original = self.shape_tool.GetShape_s(ref_label)
        if original is None or original.IsNull():
            raise CadImportError(f"XCAF shape label {product_name!r} has no shape")
        shape_for_mesh = original
        if not original.Location().IsIdentity():
            shape_for_mesh = original.Located(TopLoc_Location())
        original_faces = face_shapes(shape_for_mesh)
        per_face = face_color_map(
            self.shape_tool, self.color_tool, ref_label, shape_for_mesh
        )
        part_rgb = query_rgb(self.color_tool, original) or DEFAULT_CAD_RGB
        healed, changed = heal_shape(shape_for_mesh)
        if changed:
            self.heal_changes += 1
            healed_faces = face_shapes(healed)
            if len(healed_faces) == len(original_faces):
                shape_for_mesh = healed
            elif healed_faces:
                # Topology changed: keep face colours aligned by index where possible.
                shape_for_mesh = healed
                per_face = (per_face + [None] * len(healed_faces))[: len(healed_faces)]
        face_rgbs = [rgb if rgb is not None else part_rgb for rgb in per_face]
        if not face_rgbs:
            face_rgbs = [part_rgb]
        definition = PartDefinition(
            definition_id=definition_id,
            label_key=key,
            product_name=product_name,
            product_path=product_path,
            shape=shape_for_mesh,
            face_rgbs=face_rgbs,
            part_rgb=part_rgb,
            face_count=len(face_rgbs),
        )
        self.definitions[definition_id] = definition
        return definition



    @staticmethod
    def _raw_segment(comp_raw: str, ref_raw: str, fallback: str) -> str:
        for raw in (comp_raw, ref_raw):
            text = " ".join(str(raw or "").split())
            if text and not text.startswith("=>"):
                return text
        return fallback

    def _add_part_node(
        self,
        ref_label: TDF_Label,
        *,
        parent: int | None,
        local_matrix: Matrix4,
        parent_global: Matrix4,
        product_name: str,
        instance_name: str,
        product_stack: list[str],
        cad_path: str,
        source_name: str,
    ) -> CadNode:
        product_path = "/".join([*product_stack, product_name])
        definition = self._make_definition(ref_label, product_name, product_path)
        try:
            original = self.shape_tool.GetShape_s(ref_label)
            own = original.Location()
            if own is not None and not own.IsIdentity():
                local_matrix = matrix_mul(
                    local_matrix, matrix_from_trsf(own.Transformation())
                )
        except Exception:  # noqa: BLE001
            pass
        global_matrix = matrix_mul(parent_global, local_matrix)
        index = self.counter_by_path.get(product_path, 0)
        self.counter_by_path[product_path] = index + 1
        pk = part_key(product_path, index)
        if not definition.part_key:
            definition.part_key = pk
        definition.occurrence_indices.append(index)
        definition.node_count += 1
        return self._add_node(
            kind="part",
            name=instance_name,
            product_name=product_name,
            instance_name=instance_name,
            parent=parent,
            local_matrix=local_matrix,
            global_matrix=global_matrix,
            cad_path=cad_path,
            product_path=product_path,
            occurrence_index=index,
            part_key_value=pk,
            definition_id=definition.definition_id,
            source_name=source_name,
        )




    def _visit_children(
        self,
        assembly_label: TDF_Label,
        parent_id: int,
        parent_global: Matrix4,
        product_stack: list[str],
        raw_stack: list[str],
        path_stack: list[str],
    ) -> None:
        components = Sequence_TDF_Label()
        try:
            self.shape_tool.GetComponents_s(assembly_label, components)
        except Exception:  # noqa: BLE001
            return
        for index in range(1, components.Length() + 1):
            component = components.Value(index)
            ref = TDF_Label()
            try:
                if self.shape_tool.IsReference_s(component):
                    self.shape_tool.GetReferredShape_s(component, ref)
                else:
                    ref = component
            except Exception:  # noqa: BLE001
                continue
            if ref is None or ref.IsNull():
                continue
            comp_raw = name_of(component)
            ref_raw = name_of(ref)
            ref_assembly = bool(self.shape_tool.IsAssembly_s(ref))
            ref_simple = bool(self.shape_tool.IsSimpleShape_s(ref))
            try:
                ref_shape = self.shape_tool.GetShape_s(ref)
            except Exception:  # noqa: BLE001
                ref_shape = None
            if not ref_assembly and not ref_simple and ref_shape is not None:
                if not ref_shape.IsNull():
                    ref_simple = True
            instance_name = clean_name(clean_name(comp_raw, ref_raw), "Part")
            product_name = clean_name(ref_raw, instance_name)
            local = transform_for_label(self.shape_tool, component)
            global_matrix = matrix_mul(parent_global, local)
            segment = (
                entry_of(component)
                or entry_of(ref)
                or self._raw_segment(comp_raw, ref_raw, instance_name)
            )
            cad_path = "/".join([*raw_stack, segment]) if raw_stack else segment
            if ref_assembly:
                node = self._add_node(
                    kind="empty",
                    name=instance_name,
                    product_name=product_name,
                    instance_name=instance_name,
                    parent=parent_id,
                    local_matrix=local,
                    global_matrix=global_matrix,
                    cad_path=cad_path,
                    product_path="/".join([*product_stack, product_name]),
                    source_name=ref_raw,
                )
                self._visit_children(
                    ref,
                    node.node_id,
                    global_matrix,
                    [*product_stack, product_name],
                    [*raw_stack, segment],
                    [*path_stack, instance_name],
                )
            elif ref_simple:
                self._add_part_node(
                    ref,
                    parent=parent_id,
                    local_matrix=local,
                    parent_global=parent_global,
                    product_name=product_name,
                    instance_name=instance_name,
                    product_stack=product_stack,
                    cad_path=cad_path,
                    source_name=ref_raw,
                )

    def visit_roots(self) -> None:
        free = Sequence_TDF_Label()
        self.shape_tool.GetFreeShapes(free)
        for index in range(1, free.Length() + 1):
            label = free.Value(index)
            raw = name_of(label)
            product_name = clean_name(raw, "Assembly")
            try:
                label_assembly = bool(self.shape_tool.IsAssembly_s(label))
                label_simple = bool(self.shape_tool.IsSimpleShape_s(label))
            except Exception:  # noqa: BLE001
                label_assembly = False
                label_simple = False
            local = transform_for_label(self.shape_tool, label)
            root_entry = entry_of(label) or raw or product_name
            if label_assembly:
                node = self._add_node(
                    kind="empty",
                    name=product_name,
                    product_name=product_name,
                    instance_name=product_name,
                    parent=None,
                    local_matrix=local,
                    global_matrix=local,
                    cad_path=root_entry,
                    product_path=product_name,
                    source_name=raw,
                )
                self._visit_children(
                    label,
                    node.node_id,
                    local,
                    [product_name],
                    [root_entry],
                    [product_name],
                )
            elif label_simple:
                self._add_part_node(
                    label,
                    parent=None,
                    local_matrix=local,
                    parent_global=matrix_identity(),
                    product_name=product_name,
                    instance_name=product_name,
                    product_stack=[],
                    cad_path=root_entry,
                    source_name=raw,
                )


def read_cad(path: str | Path) -> CadDocument:
    """Read a STEP/IGES file into a :class:`CadDocument` (geometry in metres)."""
    file_path = Path(path).resolve()
    if not file_path.is_file():
        raise FileNotFoundError(f"CAD file not found: {file_path}")
    source_bytes = file_path.read_bytes()
    data_hash = hashlib.sha256(source_bytes).hexdigest()
    data_sha1 = hashlib.sha1(source_bytes).hexdigest()
    units = read_step_units(file_path)
    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    app.NewDocument(TCollection_ExtendedString("MDTV-XCAF"), doc)
    # Reading into a metre document converts file units (inch, mm, cm, m) to
    # metres, so geometry, transforms and sidecar values share one unit.
    XCAFDoc_DocumentTool.SetLengthUnit_s(doc, 1.0, UnitsMethods_LengthUnit_Meter)
    is_iges = file_path.suffix.lower() in {".igs", ".iges"}
    reader: Any
    if is_iges:
        from OCP.IGESCAFControl import IGESCAFControl_Reader
        from OCP.IGESControl import IGESControl_Controller

        try:
            IGESControl_Controller.Init_s()
        except Exception:  # noqa: BLE001
            pass
        reader = IGESCAFControl_Reader()
        format_name = "IGES"
    else:
        reader = STEPCAFControl_Reader()
        reader.SetMatMode(True)
        format_name = "STEP"
    reader.SetColorMode(True)
    reader.SetNameMode(True)
    reader.SetLayerMode(True)
    try:
        status = reader.ReadFile(str(file_path))
    except Exception as exc:  # noqa: BLE001
        raise CadImportError(f"OCCT could not read {file_path.name}: {exc}") from exc
    if status != IFSelect_RetDone:
        raise CadImportError(f"OCCT could not read {file_path.name} (status {status})")
    try:
        transferred = bool(reader.Transfer(doc))
    except Exception as exc:  # noqa: BLE001
        raise CadImportError(f"OCCT could not transfer {file_path.name}: {exc}") from exc
    if not transferred:
        raise CadImportError(
            f"OCCT could not transfer {format_name} data from {file_path.name}"
        )
    model = _Reader(file_path)
    model.shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    model.color_tool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    model.visit_roots()
    if not model.nodes:
        raise CadImportError(f"{file_path.name} contains no importable shapes")
    for node in model.nodes:
        if node.kind == "part":
            definition = model.definitions.get(node.definition_id)
            if definition is not None and not definition.part_key:
                definition.part_key = node.part_key
            if definition is not None and not definition.brep_file:
                definition.brep_file = f"brep/{definition.part_key}.brep"
    return CadDocument(
        nodes=model.nodes,
        definitions=model.definitions,
        units=units,
        file_hash=data_hash,
        source_name=file_path.name,
        source_path=str(file_path),
        file_sha1=data_sha1,
        heal_changes=model.heal_changes,
    )

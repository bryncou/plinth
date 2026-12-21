#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the Stage 02 CAD test files with OCP/OCCT and record expected values.

Run with a Python 3.11+ environment that has ``cadquery-ocp-novtk`` 8.0.x installed::

    python tests/data/gen_cad.py [--out-dir tests/data]

The script writes the STEP files named in the Stage 02 brief and ``expected.json``.
Expected values are computed from the intended geometry and assembly layout (not by
calling the Plinth importer), so tests catch importer mistakes. Geometry uses
millimetres unless a file explicitly tests another file length unit.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Pnt, gp_Trsf, gp_Vec
from OCP.IFSelect import IFSelect_RetDone
from OCP.IGESCAFControl import IGESCAFControl_Writer
from OCP.IGESControl import IGESControl_Controller
from OCP.Interface import Interface_Static
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.UnitsMethods import UnitsMethods_LengthUnit_Millimeter
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool

RGB = tuple[int, int, int]
Vec = tuple[float, float, float]


@dataclass
class PartDef:
    name: str
    shape: Any
    color: RGB
    face_colors: list[RGB] = field(default_factory=list)
    bbox: tuple[Vec, Vec] = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    label: Any = None


def rgb_hex(rgb: RGB) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def ocp_color(rgb: RGB) -> Quantity_Color:
    return Quantity_Color(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, Quantity_TOC_RGB)


def set_name(label: TDF_Label, name: str) -> None:
    TDataStd_Name.Set_s(label, TCollection_ExtendedString(name))


def make_box(dx: float, dy: float, dz: float) -> Any:
    return BRepPrimAPI_MakeBox(dx, dy, dz).Shape()


def make_cylinder(radius: float, height: float) -> Any:
    return BRepPrimAPI_MakeCylinder(radius, height).Shape()


def make_filleted_box(size: float, radius: float) -> Any:
    shape = make_box(size, size, size)
    fillet = BRepFilletAPI_MakeFillet(shape)
    explorer = TopExp_Explorer(shape, TopAbs_EDGE)
    count = 0
    while explorer.More():
        edge = TopoDS.Edge(explorer.Current())
        fillet.Add(radius, edge)
        count += 1
        explorer.Next()
    if count == 0:
        raise RuntimeError("fillet test body has no edges")
    fillet.Build()
    if not fillet.IsDone():
        raise RuntimeError("fillet test body could not be built")
    return fillet.Shape()


def shape_bbox(shape: Any) -> tuple[Vec, Vec]:
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    lo = box.CornerMin()
    hi = box.CornerMax()
    return ((lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z()))


def add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def transformed_bbox(bbox: tuple[Vec, Vec], offset: Vec) -> tuple[Vec, Vec]:
    lo, hi = bbox
    return (add(lo, offset), add(hi, offset))


def union_bbox(current: tuple[Vec, Vec] | None, other: tuple[Vec, Vec]) -> tuple[Vec, Vec]:
    if current is None:
        return other
    out_lo = (
        min(current[0][0], other[0][0]),
        min(current[0][1], other[0][1]),
        min(current[0][2], other[0][2]),
    )
    out_hi = (
        max(current[1][0], other[1][0]),
        max(current[1][1], other[1][1]),
        max(current[1][2], other[1][2]),
    )
    return (out_lo, out_hi)


def bbox_size_mm(bbox: tuple[Vec, Vec]) -> list[float]:
    return [round(bbox[1][i] - bbox[0][i], 4) for i in range(3)]



def new_document(unit: int) -> tuple[Any, Any, Any]:
    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    app.NewDocument(TCollection_ExtendedString("MDTV-XCAF"), doc)
    XCAFDoc_DocumentTool.SetLengthUnit_s(doc, 1.0, unit)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    return doc, shape_tool, color_tool


def write_step(doc: Any, path: Path, unit_string: str) -> None:
    writer = STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    writer.SetLayerMode(True)
    writer.SetMaterialMode(True)
    # Must be set after the STEP writer initializes its static parameter map.
    if not Interface_Static.SetCVal_s("write.step.unit", unit_string):
        raise RuntimeError(f"could not set STEP write unit {unit_string!r}")
    if not writer.Transfer(doc, STEPControl_AsIs):
        raise RuntimeError(f"STEP transfer failed for {path}")
    status = writer.Write(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f"STEP write failed for {path}: {status}")


def write_iges(doc: Any, path: Path, unit_string: str = "MM") -> None:
    IGESControl_Controller.Init_s()
    writer = IGESCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    Interface_Static.SetCVal_s("write.iges.unit", unit_string)
    if not writer.Transfer(doc):
        raise RuntimeError(f"IGES transfer failed for {path}")
    status = writer.Write(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f"IGES write failed for {path}: {status}")


def new_assembly(shape_tool: Any, name: str) -> Any:
    """Create an empty XCAF assembly label with a human-readable product name."""
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    label = shape_tool.AddShape(compound, True, False)
    set_name(label, name)
    return label


def add_part_label(shape_tool: Any, color_tool: Any, part: PartDef) -> TDF_Label:
    label = shape_tool.AddShape(part.shape, False)
    set_name(label, part.name)
    color_tool.SetColor(label, ocp_color(part.color), XCAFDoc_ColorSurf)
    if part.face_colors:
        faces = []
        explorer = TopExp_Explorer(part.shape, TopAbs_FACE)
        while explorer.More():
            faces.append(TopoDS.Face(explorer.Current()))
            explorer.Next()
        if not faces:
            raise RuntimeError(f"part {part.name} has no faces")
        for index, face in enumerate(faces):
            rgb = part.face_colors[index % len(part.face_colors)]
            sub = shape_tool.AddSubShape(label, face)
            color_tool.SetColor(sub, ocp_color(rgb), XCAFDoc_ColorSurf)
    part.label = label
    return label


def translation(tx: float, ty: float = 0.0, tz: float = 0.0) -> TopLoc_Location:
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(tx, ty, tz))
    return TopLoc_Location(trsf)


def add_instance(
    shape_tool: Any,
    assembly: TDF_Label,
    part_label: TDF_Label,
    name: str,
    offset: Vec,
) -> Any:
    component = shape_tool.AddComponent(assembly, part_label, translation(*offset))
    set_name(component, name)
    return component


def add_subassembly(
    shape_tool: Any,
    parent: TDF_Label,
    name: str,
    offset: Vec,
) -> tuple[TDF_Label, TDF_Label]:
    referred = new_assembly(shape_tool, name)
    component = shape_tool.AddComponent(parent, referred, translation(*offset))
    set_name(component, name)
    return referred, component


def generate_simple_box(out_dir: Path) -> dict[str, Any]:
    doc, shape_tool, color_tool = new_document(UnitsMethods_LengthUnit_Millimeter)
    shape = make_box(100.0, 60.0, 40.0)
    part = PartDef("Simple Box", shape, (64, 128, 192), bbox=shape_bbox(shape))
    add_part_label(shape_tool, color_tool, part)
    path = out_dir / "simple_box.step"
    write_step(doc, path, "MM")
    bbox = transformed_bbox(part.bbox, (0, 0, 0))
    return {
        "path": path.name,
        "units": "mm",
        "object_count": 1,
        "mesh_count": 1,
        "empty_count": 0,
        "part_count": 1,
        "part_definition_count": 1,
        "max_empty_depth": 0,
        "names": ["Simple Box"],
        "unique_colors": 1,
        "color_hexes": [rgb_hex(part.color)],
        "bbox_size_mm": bbox_size_mm(bbox),
        "instanced_part": None,
        "face_color_part": None,
    }


def generate_simple_box_iges(out_dir: Path) -> dict[str, Any]:
    doc, shape_tool, color_tool = new_document(UnitsMethods_LengthUnit_Millimeter)
    shape = make_box(100.0, 60.0, 40.0)
    part = PartDef("Simple Box", shape, (64, 128, 192), bbox=shape_bbox(shape))
    add_part_label(shape_tool, color_tool, part)
    path = out_dir / "simple_box.igs"
    write_iges(doc, path, "MM")
    bbox = transformed_bbox(part.bbox, (0, 0, 0))
    return {
        "path": path.name,
        "units": "mm",
        "object_count": 1,
        "mesh_count": 1,
        "empty_count": 0,
        "part_count": 1,
        "part_definition_count": 1,
        "max_empty_depth": 0,
        "names": ["Simple Box"],
        "unique_colors": 1,
        "color_hexes": [rgb_hex(part.color)],
        "bbox_size_mm": bbox_size_mm(bbox),
        "instanced_part": None,
        "face_color_part": None,
        "format": "iges",
    }


def generate_assembly_colours(out_dir: Path) -> dict[str, Any]:
    doc, shape_tool, color_tool = new_document(UnitsMethods_LengthUnit_Millimeter)
    housing_base = PartDef("Housing Base", make_box(120, 80, 10), (192, 57, 43))
    housing_cover = PartDef("Housing Cover", make_box(120, 80, 15), (243, 156, 18))
    face_plate = PartDef(
        "Face Plate",
        make_box(80, 50, 4),
        (236, 240, 241),
        face_colors=[(41, 128, 185), (39, 174, 96), (142, 68, 173)],
    )
    bracket = PartDef("Bracket", make_box(60, 10, 40), (127, 140, 141))
    clamp = PartDef("Clamp", make_box(15, 15, 25), (211, 84, 0))
    shaft = PartDef("Shaft", make_cylinder(6, 80), (52, 73, 94))
    gear = PartDef("Gear", make_cylinder(20, 8), (22, 160, 133))
    knob = PartDef("Knob", make_cylinder(12, 10), (230, 126, 34))
    insert = PartDef("Insert", make_box(10, 10, 5), (149, 165, 166))
    parts = [
        housing_base,
        housing_cover,
        face_plate,
        bracket,
        clamp,
        shaft,
        gear,
        knob,
        insert,
    ]
    for part in parts:
        part.bbox = shape_bbox(part.shape)
        add_part_label(shape_tool, color_tool, part)

    root = new_assembly(shape_tool, "Assembly Colours")
    housing, _ = add_subassembly(shape_tool, root, "Housing", (0, 0, 20))
    mechanism, _ = add_subassembly(shape_tool, root, "Mechanism", (240, 0, 0))
    add_instance(shape_tool, housing, housing_base.label, "Housing Base", (0, 0, 0))
    add_instance(shape_tool, housing, housing_cover.label, "Housing Cover", (0, 0, 10))
    add_instance(shape_tool, housing, face_plate.label, "Face Plate", (20, 15, 25))
    drive, _ = add_subassembly(shape_tool, mechanism, "Drive", (0, 0, 0))
    add_instance(shape_tool, drive, bracket.label, "Bracket", (0, 0, 0))
    add_instance(shape_tool, drive, shaft.label, "Shaft", (0, 20, 10))
    add_instance(shape_tool, drive, gear.label, "Gear", (20, 20, 0))
    add_instance(shape_tool, drive, knob.label, "Knob", (0, 40, 0))
    add_instance(shape_tool, drive, insert.label, "Insert", (20, 0, 0))
    for index, x in enumerate((60, 85, 110, 135)):
        add_instance(shape_tool, mechanism, clamp.label, f"Clamp {index + 1}", (x, 0, 0))
    shape_tool.UpdateAssemblies()

    offsets = [
        ((0, 0, 20), housing_base.bbox),
        ((0, 0, 30), housing_cover.bbox),
        ((20, 15, 45), face_plate.bbox),
        ((240, 0, 0), bracket.bbox),
        ((240, 20, 10), shaft.bbox),
        ((260, 20, 0), gear.bbox),
        ((240, 40, 0), knob.bbox),
        ((260, 0, 0), insert.bbox),
        ((300, 0, 0), clamp.bbox),
        ((325, 0, 0), clamp.bbox),
        ((350, 0, 0), clamp.bbox),
        ((375, 0, 0), clamp.bbox),
    ]
    overall: tuple[Vec, Vec] | None = None
    for offset, bbox in offsets:
        overall = union_bbox(overall, transformed_bbox(bbox, offset))
    assert overall is not None
    path = out_dir / "assembly_colours.step"
    write_step(doc, path, "MM")

    unique_colors = [
        housing_base.color,
        housing_cover.color,
        *face_plate.face_colors,
        bracket.color,
        clamp.color,
        shaft.color,
        gear.color,
        knob.color,
        insert.color,
    ]
    names = [
        "Assembly Colours",
        "Housing",
        "Housing Base",
        "Housing Cover",
        "Face Plate",
        "Mechanism",
        "Drive",
        "Bracket",
        "Shaft",
        "Gear",
        "Knob",
        "Insert",
        "Clamp 1",
        "Clamp 2",
        "Clamp 3",
        "Clamp 4",
    ]
    return {
        "path": path.name,
        "units": "mm",
        "object_count": 16,
        "mesh_count": 12,
        "empty_count": 4,
        "part_count": 12,
        "part_definition_count": 9,
        "max_empty_depth": 3,
        "names": names,
        "unique_colors": len(unique_colors),
        "color_hexes": [rgb_hex(rgb) for rgb in unique_colors],
        "bbox_size_mm": bbox_size_mm(overall),
        "instanced_part": {"name": "Clamp", "object_count": 4, "mesh_count": 1},
        "face_color_part": {
            "name": "Face Plate",
            "material_slots": 3,
            "min_polygons_per_slot": 1,
        },
        "hierarchy": {
            "Assembly Colours": [
                {"Housing": ["Housing Base", "Housing Cover", "Face Plate"]},
                {
                    "Mechanism": [
                        {"Drive": ["Bracket", "Shaft", "Gear", "Knob", "Insert"]},
                        "Clamp 1",
                        "Clamp 2",
                        "Clamp 3",
                        "Clamp 4",
                    ]
                },
            ]
        },
    }


def _generate_units_block(
    out_dir: Path,
    *,
    filename: str,
    name: str,
    size_mm: tuple[float, float, float],
    unit_string: str,
    unit_name: str,
    color: RGB,
) -> dict[str, Any]:
    doc, shape_tool, color_tool = new_document(UnitsMethods_LengthUnit_Millimeter)
    shape = make_box(*size_mm)
    part = PartDef(name, shape, color, bbox=shape_bbox(shape))
    add_part_label(shape_tool, color_tool, part)
    path = out_dir / filename
    write_step(doc, path, unit_string)
    bbox = transformed_bbox(part.bbox, (0, 0, 0))
    return {
        "path": path.name,
        "units": unit_name,
        "object_count": 1,
        "mesh_count": 1,
        "empty_count": 0,
        "part_count": 1,
        "part_definition_count": 1,
        "max_empty_depth": 0,
        "names": [name],
        "unique_colors": 1,
        "color_hexes": [rgb_hex(part.color)],
        "bbox_size_mm": bbox_size_mm(bbox),
        "instanced_part": None,
        "face_color_part": None,
    }


def generate_units_inch(out_dir: Path) -> dict[str, Any]:
    # A real 4 x 3 x 2 inch block: geometry is 101.6 x 76.2 x 50.8 mm, written
    # with STEP length unit INCH so the file contains 4 x 3 x 2 inch coordinates.
    return _generate_units_block(
        out_dir,
        filename="units_inch.step",
        name="Inch Block",
        size_mm=(101.6, 76.2, 50.8),
        unit_string="INCH",
        unit_name="inch",
        color=(46, 204, 113),
    )


def generate_units_cm(out_dir: Path) -> dict[str, Any]:
    # A real 10 x 5 x 2 cm block (100 x 50 x 20 mm).
    return _generate_units_block(
        out_dir,
        filename="units_cm.step",
        name="Cm Block",
        size_mm=(100.0, 50.0, 20.0),
        unit_string="CM",
        unit_name="cm",
        color=(52, 152, 219),
    )


def generate_units_m(out_dir: Path) -> dict[str, Any]:
    # A real 0.5 x 0.2 x 0.1 m block (500 x 200 x 100 mm).
    return _generate_units_block(
        out_dir,
        filename="units_m.step",
        name="Metre Block",
        size_mm=(500.0, 200.0, 100.0),
        unit_string="M",
        unit_name="m",
        color=(155, 89, 182),
    )


def generate_offset_part(out_dir: Path) -> dict[str, Any]:
    doc, shape_tool, color_tool = new_document(UnitsMethods_LengthUnit_Millimeter)
    # Bake the offset into the geometry so the file is one part named
    # "Offset Box" whose bounding box is deliberately off-origin.
    shape = BRepPrimAPI_MakeBox(gp_Pnt(500.0, -200.0, 75.0), 40.0, 30.0, 20.0).Shape()
    part = PartDef("Offset Box", shape, (231, 76, 60), bbox=shape_bbox(shape))
    add_part_label(shape_tool, color_tool, part)
    path = out_dir / "offset_part.step"
    write_step(doc, path, "MM")
    bbox = transformed_bbox(part.bbox, (0, 0, 0))
    return {
        "path": path.name,
        "units": "mm",
        "object_count": 1,
        "mesh_count": 1,
        "empty_count": 0,
        "part_count": 1,
        "part_definition_count": 1,
        "max_empty_depth": 0,
        "names": ["Offset Box"],
        "unique_colors": 1,
        "color_hexes": [rgb_hex(part.color)],
        "bbox_size_mm": bbox_size_mm(bbox),
        "source_bbox_min_mm": [round(value * 1.0, 4) for value in bbox[0]],
        "source_bbox_max_mm": [round(value * 1.0, 4) for value in bbox[1]],
        "instanced_part": None,
        "face_color_part": None,
    }


def generate_fillets_smooth(out_dir: Path) -> dict[str, Any]:
    doc, shape_tool, color_tool = new_document(UnitsMethods_LengthUnit_Millimeter)
    shape = make_filleted_box(100.0, 10.0)
    part = PartDef("Fillet Block", shape, (180, 185, 190), bbox=shape_bbox(shape))
    add_part_label(shape_tool, color_tool, part)
    path = out_dir / "fillets_smooth.step"
    write_step(doc, path, "MM")
    bbox = transformed_bbox(part.bbox, (0, 0, 0))
    return {
        "path": path.name,
        "units": "mm",
        "object_count": 1,
        "mesh_count": 1,
        "empty_count": 0,
        "part_count": 1,
        "part_definition_count": 1,
        "max_empty_depth": 0,
        "names": ["Fillet Block"],
        "unique_colors": 1,
        "color_hexes": [rgb_hex(part.color)],
        "bbox_size_mm": bbox_size_mm(bbox),
        "fillet_radius_mm": 10.0,
        "instanced_part": None,
        "face_color_part": None,
    }


def generate_big_assembly(out_dir: Path) -> dict[str, Any]:
    doc, shape_tool, color_tool = new_document(UnitsMethods_LengthUnit_Millimeter)
    prototypes = [
        PartDef("Tile 0", make_box(10, 10, 6), (231, 76, 60)),
        PartDef("Tile 1", make_box(10, 10, 8), (52, 152, 219)),
        PartDef("Tile 2", make_box(12, 8, 5), (46, 204, 113)),
        PartDef("Tile 3", make_cylinder(5, 8), (155, 89, 182)),
        PartDef("Tile 4", make_box(8, 12, 7), (241, 196, 15)),
        PartDef("Tile 5", make_box(10, 10, 10), (230, 126, 34)),
        PartDef("Tile 6", make_box(6, 6, 12), (26, 188, 156)),
        PartDef("Tile 7", make_box(14, 6, 6), (149, 165, 166)),
        PartDef("Tile 8", make_cylinder(4, 10), (192, 57, 43)),
        PartDef("Tile 9", make_box(9, 9, 9), (127, 140, 141)),
    ]
    for part in prototypes:
        part.bbox = shape_bbox(part.shape)
        add_part_label(shape_tool, color_tool, part)
    root = new_assembly(shape_tool, "Big Assembly")
    rows = 50
    columns = 100
    pitch_x = 18.0
    pitch_y = 14.0
    overall: tuple[Vec, Vec] | None = None
    for row in range(rows):
        row_label, _ = add_subassembly(
            shape_tool, root, f"Row {row + 1:02d}", (0.0, row * pitch_y, 0.0)
        )
        for col in range(columns):
            proto = prototypes[(row * 7 + col * 3) % len(prototypes)]
            add_instance(
                shape_tool,
                row_label,
                proto.label,
                f"Part {col + 1:03d}",
                (col * pitch_x, 0.0, 0.0),
            )
            global_offset = (col * pitch_x, row * pitch_y, 0.0)
            overall = union_bbox(overall, transformed_bbox(proto.bbox, global_offset))
    assert overall is not None
    shape_tool.UpdateAssemblies()
    path = out_dir / "big_assembly.step"
    write_step(doc, path, "MM")
    unique_colors = [part.color for part in prototypes]
    return {
        "path": path.name,
        "units": "mm",
        "object_count": 1 + rows + rows * columns,
        "mesh_count": rows * columns,
        "empty_count": 1 + rows,
        "part_count": rows * columns,
        "part_definition_count": len(prototypes),
        "max_empty_depth": 2,
        "max_hierarchy_depth": 3,
        "names": ["Big Assembly"] + [f"Row {i + 1:02d}" for i in range(rows)],
        "unique_colors": len(unique_colors),
        "color_hexes": [rgb_hex(rgb) for rgb in unique_colors],
        "bbox_size_mm": bbox_size_mm(overall),
        "instanced_part": {"name": "Tile 0", "object_count": 500, "mesh_count": 1},
        "face_color_part": None,
        "row_count": rows,
        "parts_per_row": columns,
    }


def _ocp_version() -> str:
    try:
        import importlib.metadata

        return importlib.metadata.version("cadquery-ocp-novtk")
    except Exception:  # noqa: BLE001
        return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Directory to write generated STEP files and expected.json",
    )
    args = parser.parse_args()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    expected = {
        "generator": "tests/data/gen_cad.py",
        "ocp_version": _ocp_version(),
        "files": {
            "simple_box.step": generate_simple_box(out_dir),
            "simple_box.igs": generate_simple_box_iges(out_dir),
            "assembly_colours.step": generate_assembly_colours(out_dir),
            "units_inch.step": generate_units_inch(out_dir),
            "units_cm.step": generate_units_cm(out_dir),
            "units_m.step": generate_units_m(out_dir),
            "offset_part.step": generate_offset_part(out_dir),
            "fillets_smooth.step": generate_fillets_smooth(out_dir),
            "big_assembly.step": generate_big_assembly(out_dir),
        },
    }
    (out_dir / "expected.json").write_text(
        json.dumps(expected, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    print(f"generated {len(expected['files'])} CAD files in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


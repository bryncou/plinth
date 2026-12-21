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
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps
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
    return make_filleted_block(size, size, size, radius)


def make_filleted_block(dx: float, dy: float, dz: float, radius: float) -> Any:
    shape = make_box(dx, dy, dz)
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


def make_cylindrical_part_with_hole(radius: float, height: float, hole_radius: float) -> Any:
    """Make an upright cylinder with a concentric through-hole."""
    outer = make_cylinder(radius, height)
    axis = gp_Ax2(gp_Pnt(0.0, 0.0, -1.0), gp_Dir(0, 0, 1))
    cutter = BRepPrimAPI_MakeCylinder(axis, hole_radius, height + 2.0).Shape()
    cut = BRepAlgoAPI_Cut(outer, cutter)
    cut.Build()
    if not cut.IsDone():
        raise RuntimeError("cylinder with hole could not be built")
    return cut.Shape()


def shape_geometry(shape: Any) -> dict[str, Any]:
    """Return volume, area, centroid and local bbox size (mm), rounded for stable JSON."""
    volume_props = GProp_GProps()
    surface_props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, volume_props)
    BRepGProp.SurfaceProperties_s(shape, surface_props)
    # These shapes are built with millimetre coordinates (unlike the importer,
    # which reads into a metre document), so Mass() is already in mm^3 / mm^2.
    volume_mm3 = abs(float(volume_props.Mass()))
    area_mm2 = abs(float(surface_props.Mass()))
    center = volume_props.CentreOfMass() if volume_mm3 > 1e-9 else surface_props.CentreOfMass()
    return {
        "volume": round(volume_mm3, 3) + 0.0,
        "area": round(area_mm2, 3) + 0.0,
        "centroid": [
            round(float(center.X()), 3) + 0.0,
            round(float(center.Y()), 3) + 0.0,
            round(float(center.Z()), 3) + 0.0,
        ],
        "bbox_local_size_mm": bbox_size_mm(shape_bbox(shape)),
    }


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


# Stage 07 revision pair: product_v1.step and product_v2.step are the same
# assembly before and after a CAD revision.  Part keys follow the Stage 02
# formula in importer_service/plinth_importer/keys.py: sha1(product_path + index).
REVISION_ROOT = "Revision Product"
REVISION_SUBASSEMBLIES = {
    "Housing": (0.0, 0.0, 0.0),
    "Mechanism": (300.0, 0.0, 0.0),
    "Electronics": (300.0, 200.0, 0.0),
}
REVISION_SUBASSEMBLY_ORDER = {
    "v1": ("Housing", "Mechanism", "Electronics"),
    "v2": ("Housing", "Mechanism"),
}


def _revision_part_key(product_path: str, occurrence_index: int = 0) -> str:
    return hashlib.sha1(f"{product_path}{int(occurrence_index)}".encode()).hexdigest()


def _rev(
    ident: str,
    parent: str,
    name: str,
    shape: Any,
    color: RGB,
    offset: Vec,
    face_colors: tuple[RGB, ...] = (),
    fillet: float | None = None,
) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "ident": ident,
        "parent": parent,
        "name": name,
        "shape": shape,
        "color": color,
        "offset": offset,
    }
    if face_colors:
        spec["face_colors"] = list(face_colors)
    if fillet is not None:
        spec["fillet_radius_mm"] = float(fillet)
    return spec


def _revision_parts_v1() -> list[dict[str, Any]]:
    return [
        _rev(
            "housing/base_plate",
            "Housing",
            "Base Plate",
            make_box(160, 100, 8),
            (192, 57, 43),
            (0.0, 0.0, 0.0),
        ),
        _rev(
            "housing/top_cover",
            "Housing",
            "Top Cover",
            make_box(160, 100, 12),
            (243, 156, 18),
            (0.0, 0.0, 8.0),
        ),
        _rev(
            "housing/front_panel",
            "Housing",
            "Front Panel",
            make_box(80, 50, 4),
            (236, 240, 241),
            (40.0, 25.0, 20.0),
            face_colors=((41, 128, 185), (39, 174, 96), (142, 68, 173)),
        ),
        _rev(
            "housing/bracket",
            "Housing",
            "Bracket",
            make_box(30, 20, 40),
            (127, 140, 141),
            (0.0, 105.0, 0.0),
        ),
        _rev(
            "housing/vent_grille",
            "Housing",
            "Vent Grille",
            make_box(60, 4, 30),
            (52, 73, 94),
            (80.0, 110.0, 0.0),
        ),
        _rev(
            "housing/status_lens",
            "Housing",
            "Status Lens",
            make_box(15, 6, 6),
            (26, 188, 156),
            (120.0, 20.0, 20.0),
        ),
        _rev(
            "housing/hinge_arm",
            "Housing",
            "Hinge Arm",
            make_box(12, 12, 45),
            (149, 165, 166),
            (150.0, 105.0, 0.0),
        ),
        _rev(
            "housing/housing_shell",
            "Housing",
            "Housing Shell",
            make_box(80, 60, 25),
            (155, 89, 182),
            (0.0, 130.0, 0.0),
        ),
        _rev(
            "electronics/sensor_board",
            "Electronics",
            "Sensor Board",
            make_box(50, 40, 6),
            (39, 174, 96),
            (20.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/drive_shaft",
            "Mechanism",
            "Drive Shaft",
            make_cylinder(8, 80),
            (41, 128, 185),
            (20.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/gear_wheel",
            "Mechanism",
            "Gear Wheel",
            make_cylinder(24, 10),
            (22, 160, 133),
            (60.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/corner_block",
            "Mechanism",
            "Corner Block",
            make_filleted_block(40, 40, 20, 2.0),
            (230, 126, 34),
            (120.0, 20.0, 0.0),
            fillet=2.0,
        ),
        _rev(
            "mechanism/motor_can",
            "Mechanism",
            "Motor Can",
            make_box(40, 40, 30),
            (142, 68, 173),
            (180.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/clamp_a",
            "Mechanism",
            "Clamp A",
            make_box(30, 15, 25),
            (211, 84, 0),
            (240.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/bearing_cap",
            "Mechanism",
            "Bearing Cap",
            make_cylinder(15, 8),
            (241, 196, 15),
            (300.0, 20.0, 0.0),
        ),
    ]


def _revision_parts_v2() -> list[dict[str, Any]]:
    return [
        _rev(
            "housing/base_plate",
            "Housing",
            "Base Plate",
            make_box(160, 100, 8),
            (192, 57, 43),
            (0.0, 0.0, 0.0),
        ),
        _rev(
            "housing/upper_cover",
            "Housing",
            "Upper Cover",
            make_box(160, 100, 12),
            (243, 156, 18),
            (0.0, 0.0, 8.0),
        ),
        _rev(
            "housing/front_panel",
            "Housing",
            "Front Panel",
            make_box(80, 50, 4),
            (236, 240, 241),
            (40.0, 25.0, 20.0),
            face_colors=((41, 128, 185), (231, 76, 60)),
        ),
        _rev(
            "housing/mounting_bracket",
            "Housing",
            "Mounting Bracket",
            make_box(30, 20, 40),
            (127, 140, 141),
            (0.0, 105.0, 0.0),
        ),
        _rev(
            "housing/status_lens",
            "Housing",
            "Status Lens",
            make_box(15, 6, 6),
            (26, 188, 156),
            (120.0, 20.0, 28.0),
        ),
        _rev(
            "housing/pivot_arm",
            "Housing",
            "Pivot Arm",
            make_box(12, 12, 45),
            (149, 165, 166),
            (150.0, 105.0, 0.0),
        ),
        _rev(
            "housing/housing_shell",
            "Housing",
            "Housing Shell",
            make_box(80, 60, 25),
            (155, 89, 182),
            (0.0, 130.0, 0.0),
        ),
        _rev(
            "mechanism/sensor_board",
            "Mechanism",
            "Sensor Board",
            make_box(50, 40, 6),
            (39, 174, 96),
            (20.0, 220.0, 0.0),
        ),
        _rev(
            "mechanism/drive_shaft",
            "Mechanism",
            "Drive Shaft",
            make_cylinder(8, 80),
            (41, 128, 185),
            (20.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/gear_wheel",
            "Mechanism",
            "Gear Wheel",
            make_cylindrical_part_with_hole(24, 10, 6),
            (22, 160, 133),
            (60.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/corner_block",
            "Mechanism",
            "Corner Block",
            make_filleted_block(40, 40, 20, 4.0),
            (230, 126, 34),
            (120.0, 20.0, 0.0),
            fillet=4.0,
        ),
        _rev(
            "mechanism/motor_can",
            "Mechanism",
            "Motor Can",
            make_box(40, 40, 31),
            (142, 68, 173),
            (180.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/clamp_a_left",
            "Mechanism",
            "Clamp A Left",
            make_box(15, 15, 25),
            (211, 84, 0),
            (240.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/clamp_a_right",
            "Mechanism",
            "Clamp A Right",
            make_box(15, 15, 25),
            (211, 84, 0),
            (255.0, 20.0, 0.0),
        ),
        _rev(
            "mechanism/sensor_housing",
            "Mechanism",
            "Sensor Housing",
            make_box(25, 20, 15),
            (46, 204, 113),
            (300.0, 80.0, 0.0),
        ),
        _rev(
            "mechanism/cable_gland",
            "Mechanism",
            "Cable Gland",
            make_cylinder(6, 18),
            (241, 196, 15),
            (340.0, 80.0, 0.0),
        ),
    ]


def _revision_parts(version: str) -> list[dict[str, Any]]:
    return _revision_parts_v1() if version == "v1" else _revision_parts_v2()


# (v1 ident, v2 ident, how the matching pipeline is expected to pair them, changes)
REVISION_MATCHES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("housing/base_plate", "housing/base_plate", "exact_key", ()),
    ("housing/top_cover", "housing/upper_cover", "shape", ("renamed",)),
    ("housing/front_panel", "housing/front_panel", "exact_key", ("face_colours_changed",)),
    ("housing/bracket", "housing/mounting_bracket", "shape", ("renamed",)),
    ("housing/status_lens", "housing/status_lens", "exact_key", ("moved",)),
    ("housing/hinge_arm", "housing/pivot_arm", "shape", ("renamed",)),
    ("housing/housing_shell", "housing/housing_shell", "exact_key", ()),
    ("electronics/sensor_board", "mechanism/sensor_board", "shape", ("reparented",)),
    ("mechanism/drive_shaft", "mechanism/drive_shaft", "exact_key", ()),
    ("mechanism/gear_wheel", "mechanism/gear_wheel", "exact_key", ("geometry_changed:hole_added",)),
    (
        "mechanism/corner_block",
        "mechanism/corner_block",
        "exact_key",
        ("geometry_changed:fillet_radius_changed",),
    ),
    ("mechanism/motor_can", "mechanism/motor_can", "exact_key", ("geometry_changed:resized_1mm",)),
)
REVISION_ADDED: tuple[dict[str, Any], ...] = (
    {"ident": "mechanism/clamp_a_left", "reason": "split_half", "split_from": "Clamp A"},
    {"ident": "mechanism/clamp_a_right", "reason": "split_half", "split_from": "Clamp A"},
    {"ident": "mechanism/sensor_housing", "reason": "added"},
    {"ident": "mechanism/cable_gland", "reason": "added"},
)
REVISION_REMOVED: tuple[dict[str, Any], ...] = (
    {"ident": "housing/vent_grille", "reason": "removed"},
    {"ident": "mechanism/bearing_cap", "reason": "removed"},
    {
        "ident": "mechanism/clamp_a",
        "reason": "split_source",
        "split_into": ["Clamp A Left", "Clamp A Right"],
    },
)


def _revision_entry(spec: dict[str, Any], parent_offset: Vec) -> dict[str, Any]:
    name = str(spec["name"])
    parent = str(spec["parent"])
    product_path = f"{REVISION_ROOT}/{parent}/{name}"
    local_offset = tuple(float(value) for value in spec["offset"])
    global_offset = add(parent_offset, local_offset)  # type: ignore[arg-type]
    bbox = transformed_bbox(shape_bbox(spec["shape"]), global_offset)
    geometry = shape_geometry(spec["shape"])
    face_colours = spec.get("face_colors") or [spec["color"]]
    entry: dict[str, Any] = {
        "part_key": _revision_part_key(product_path, 0),
        "name": name,
        "product_name": name,
        "product_path": product_path,
        "occurrence_index": 0,
        "parent": parent,
        "colour_hex": rgb_hex(spec["color"]),
        "face_colours_hex": sorted({rgb_hex(rgb) for rgb in face_colours}),
        "translation_mm": [round(value, 4) + 0.0 for value in global_offset],
        "local_offset_mm": [round(value, 4) + 0.0 for value in local_offset],
        "bbox_min_mm": [round(value, 4) + 0.0 for value in bbox[0]],
        "bbox_max_mm": [round(value, 4) + 0.0 for value in bbox[1]],
        "bbox_size_mm": bbox_size_mm(bbox),
        "volume_mm3": geometry["volume"],
        "area_mm2": geometry["area"],
        "geometry_fingerprint": {
            "volume": geometry["volume"],
            "area": geometry["area"],
            "bbox": geometry["bbox_local_size_mm"],
            "centroid": geometry["centroid"],
        },
        "centroid_global_mm": [
            round(geometry["centroid"][axis] + global_offset[axis], 3) for axis in range(3)
        ],
    }
    if "face_colors" in spec:
        entry["face_colour_slots"] = len(spec["face_colors"])
    if "fillet_radius_mm" in spec:
        entry["fillet_radius_mm"] = float(spec["fillet_radius_mm"])
    return entry


def _build_revision_version(
    out_dir: Path, version: str
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, dict[str, Any]]]:
    doc, shape_tool, color_tool = new_document(UnitsMethods_LengthUnit_Millimeter)
    root = new_assembly(shape_tool, REVISION_ROOT)
    assemblies: dict[str, TDF_Label] = {}
    for name in REVISION_SUBASSEMBLY_ORDER[version]:
        offset = REVISION_SUBASSEMBLIES[name]
        assemblies[name], _ = add_subassembly(shape_tool, root, name, offset)
    entries: list[dict[str, Any]] = []
    by_ident: dict[str, dict[str, Any]] = {}
    overall: tuple[Vec, Vec] | None = None
    for spec in _revision_parts(version):
        part = PartDef(
            str(spec["name"]),
            spec["shape"],
            spec["color"],
            face_colors=list(spec.get("face_colors", [])),
        )
        add_part_label(shape_tool, color_tool, part)
        offset = tuple(float(value) for value in spec["offset"])
        add_instance(
            shape_tool,
            assemblies[str(spec["parent"])],
            part.label,
            str(spec["name"]),
            offset,  # type: ignore[arg-type]
        )
        parent_offset = REVISION_SUBASSEMBLIES[str(spec["parent"])]
        entry = _revision_entry(spec, parent_offset)
        entries.append(entry)
        by_ident[str(spec["ident"])] = entry
        part_bbox = (tuple(entry["bbox_min_mm"]), tuple(entry["bbox_max_mm"]))
        overall = union_bbox(overall, part_bbox)  # type: ignore[arg-type]
    shape_tool.UpdateAssemblies()
    assert overall is not None
    path = out_dir / f"product_{version}.step"
    write_step(doc, path, "MM")
    part_count = len(entries)
    empty_count = 1 + len(REVISION_SUBASSEMBLY_ORDER[version])
    color_hexes = sorted(
        {entry["colour_hex"] for entry in entries}
        | {value for entry in entries for value in entry["face_colours_hex"]}
    )
    face_entry = next(
        (entry for entry in entries if "face_colour_slots" in entry), None
    )
    summary = {
        "path": path.name,
        "units": "mm",
        "object_count": part_count + empty_count,
        "mesh_count": part_count,
        "empty_count": empty_count,
        "part_count": part_count,
        "part_definition_count": part_count,
        "max_empty_depth": 2,
        "names": [REVISION_ROOT]
        + list(REVISION_SUBASSEMBLY_ORDER[version])
        + [entry["name"] for entry in entries],
        "unique_colors": len(color_hexes),
        "color_hexes": color_hexes,
        "bbox_size_mm": bbox_size_mm(overall),
        "instanced_part": None,
        "face_color_part": (
            {
                "name": face_entry["name"],
                "material_slots": face_entry["face_colour_slots"],
                "min_polygons_per_slot": 1,
            }
            if face_entry is not None
            else None
        ),
        "parts": entries,
    }
    return entries, summary, by_ident


def _delta(a: list[float], b: list[float]) -> list[float]:
    return [round(b[axis] - a[axis], 4) for axis in range(3)]


def _update_matches(
    v1_by_ident: dict[str, dict[str, Any]],
    v2_by_ident: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    matches: list[dict[str, Any]] = []
    method_counts = {"exact_key": 0, "name": 0, "shape": 0, "probable": 0}
    for v1_ident, v2_ident, method, changes in REVISION_MATCHES:
        first = v1_by_ident[v1_ident]
        second = v2_by_ident[v2_ident]
        method_counts[method] += 1
        identical = first["geometry_fingerprint"] == second["geometry_fingerprint"]
        matches.append(
            {
                "v1_part_key": first["part_key"],
                "v1_name": first["name"],
                "v1_product_path": first["product_path"],
                "v2_part_key": second["part_key"],
                "v2_name": second["name"],
                "v2_product_path": second["product_path"],
                "method": method,
                "changes": list(changes),
                "expected_finish_kept": True,
                "geometry_identical": identical,
                "fingerprint_identical": identical,
                "translation_delta_mm": _delta(first["translation_mm"], second["translation_mm"]),
                "bbox_size_delta_mm": _delta(first["bbox_size_mm"], second["bbox_size_mm"]),
                "face_colours_changed": first["face_colours_hex"] != second["face_colours_hex"],
            }
        )
    return matches, method_counts


def _update_added_removed(
    v1_by_ident: dict[str, dict[str, Any]],
    v2_by_ident: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    added = []
    for item in REVISION_ADDED:
        entry = v2_by_ident[item["ident"]]
        record: dict[str, Any] = {
            "part_key": entry["part_key"],
            "name": entry["name"],
            "product_path": entry["product_path"],
            "bbox_size_mm": entry["bbox_size_mm"],
            "reason": item["reason"],
        }
        if "split_from" in item:
            record["split_from"] = item["split_from"]
        added.append(record)
    removed = []
    for item in REVISION_REMOVED:
        entry = v1_by_ident[item["ident"]]
        record = {
            "part_key": entry["part_key"],
            "name": entry["name"],
            "product_path": entry["product_path"],
            "bbox_size_mm": entry["bbox_size_mm"],
            "reason": item["reason"],
        }
        if "split_into" in item:
            record["split_into"] = list(item["split_into"])
        removed.append(record)
    return added, removed


def _update_changes(
    v1_by_ident: dict[str, dict[str, Any]],
    v2_by_ident: dict[str, dict[str, Any]],
    matches: list[dict[str, Any]],
) -> dict[str, Any]:
    renamed = [
        {
            "v1_name": match["v1_name"],
            "v2_name": match["v2_name"],
            "shape_identical": match["fingerprint_identical"],
        }
        for match in matches
        if "renamed" in match["changes"]
    ]
    reparented = [
        {
            "part": match["v2_name"],
            "v1_product_path": match["v1_product_path"],
            "v2_product_path": match["v2_product_path"],
            "shape_identical": match["fingerprint_identical"],
        }
        for match in matches
        if "reparented" in match["changes"]
    ]
    lens_v1 = v1_by_ident["housing/status_lens"]
    lens_v2 = v2_by_ident["housing/status_lens"]
    moved = [
        {
            "part": "Status Lens",
            "v1_part_key": lens_v1["part_key"],
            "v2_part_key": lens_v2["part_key"],
            "translation_mm_v1": lens_v1["translation_mm"],
            "translation_mm_v2": lens_v2["translation_mm"],
            "delta_mm": _delta(lens_v1["translation_mm"], lens_v2["translation_mm"]),
        }
        for match in matches
        if "moved" in match["changes"]
    ]
    motor_v1 = v1_by_ident["mechanism/motor_can"]
    motor_v2 = v2_by_ident["mechanism/motor_can"]
    resized = [
        {
            "part": "Motor Can",
            "v1_part_key": motor_v1["part_key"],
            "v2_part_key": motor_v2["part_key"],
            "bbox_size_mm_v1": motor_v1["bbox_size_mm"],
            "bbox_size_mm_v2": motor_v2["bbox_size_mm"],
            "bbox_delta_mm": _delta(motor_v1["bbox_size_mm"], motor_v2["bbox_size_mm"]),
            "resized_axis": "z",
            "resized_mm": 1.0,
        }
    ]
    gear_v1 = v1_by_ident["mechanism/gear_wheel"]
    gear_v2 = v2_by_ident["mechanism/gear_wheel"]
    corner_v1 = v1_by_ident["mechanism/corner_block"]
    corner_v2 = v2_by_ident["mechanism/corner_block"]
    geometry = [
        {
            "part": "Gear Wheel",
            "change": "hole_added",
            "v1_part_key": gear_v1["part_key"],
            "v2_part_key": gear_v2["part_key"],
            "hole_radius_mm": 6.0,
            "v1_volume_mm3": gear_v1["volume_mm3"],
            "v2_volume_mm3": gear_v2["volume_mm3"],
            "v1_area_mm2": gear_v1["area_mm2"],
            "v2_area_mm2": gear_v2["area_mm2"],
        },
        {
            "part": "Corner Block",
            "change": "fillet_radius_changed",
            "v1_part_key": corner_v1["part_key"],
            "v2_part_key": corner_v2["part_key"],
            "fillet_radius_mm_v1": corner_v1["fillet_radius_mm"],
            "fillet_radius_mm_v2": corner_v2["fillet_radius_mm"],
            "v1_volume_mm3": corner_v1["volume_mm3"],
            "v2_volume_mm3": corner_v2["volume_mm3"],
        },
        {
            "part": "Motor Can",
            "change": "resized_1mm",
            "v1_part_key": motor_v1["part_key"],
            "v2_part_key": motor_v2["part_key"],
            "v1_volume_mm3": motor_v1["volume_mm3"],
            "v2_volume_mm3": motor_v2["volume_mm3"],
        },
    ]
    panel_v1 = v1_by_ident["housing/front_panel"]
    panel_v2 = v2_by_ident["housing/front_panel"]
    face_colours = [
        {
            "part": "Front Panel",
            "v1_part_key": panel_v1["part_key"],
            "v2_part_key": panel_v2["part_key"],
            "base_colour_hex": panel_v1["colour_hex"],
            "v1_face_colours_hex": panel_v1["face_colours_hex"],
            "v2_face_colours_hex": panel_v2["face_colours_hex"],
            "v1_face_colour_slots": panel_v1.get("face_colour_slots", 1),
            "v2_face_colour_slots": panel_v2.get("face_colour_slots", 1),
        }
    ]
    clamp_v1 = v1_by_ident["mechanism/clamp_a"]
    clamp_left = v2_by_ident["mechanism/clamp_a_left"]
    clamp_right = v2_by_ident["mechanism/clamp_a_right"]
    split_into_two = [
        {
            "v1_part": "Clamp A",
            "v1_part_key": clamp_v1["part_key"],
            "v2_parts": ["Clamp A Left", "Clamp A Right"],
            "v2_part_keys": [clamp_left["part_key"], clamp_right["part_key"]],
            "v1_bbox_size_mm": clamp_v1["bbox_size_mm"],
            "v2_bbox_size_mm": [clamp_left["bbox_size_mm"], clamp_right["bbox_size_mm"]],
            "volume_ratio": [
                round(clamp_left["volume_mm3"] / clamp_v1["volume_mm3"], 4),
                round(clamp_right["volume_mm3"] / clamp_v1["volume_mm3"], 4),
            ],
        }
    ]
    return {
        "moved": moved,
        "resized_1mm": resized,
        "geometry": geometry,
        "face_colours": face_colours,
        "renamed": renamed,
        "reparented": reparented,
        "split_into_two": split_into_two,
        "bbox_size_deltas_mm": [
            {
                "v1_name": match["v1_name"],
                "v2_name": match["v2_name"],
                "delta_mm": match["bbox_size_delta_mm"],
            }
            for match in matches
        ],
    }


def _build_expected_update(
    v1_entries: list[dict[str, Any]],
    v2_entries: list[dict[str, Any]],
    v1_by_ident: dict[str, dict[str, Any]],
    v2_by_ident: dict[str, dict[str, Any]],
    v1_summary: dict[str, Any],
    v2_summary: dict[str, Any],
) -> dict[str, Any]:
    matches, method_counts = _update_matches(v1_by_ident, v2_by_ident)
    added, removed = _update_added_removed(v1_by_ident, v2_by_ident)
    changes = _update_changes(v1_by_ident, v2_by_ident, matches)
    renamed_by_shape = sorted(
        match["v2_name"] for match in matches if "renamed" in match["changes"]
    )
    shape_identical_pairs = [
        {"v1_name": match["v1_name"], "v2_name": match["v2_name"]}
        for match in matches
        if match["fingerprint_identical"]
    ]
    exact_pairs = [
        {
            "v1_name": match["v1_name"],
            "v2_name": match["v2_name"],
            "part_key": match["v1_part_key"],
        }
        for match in matches
        if match["method"] == "exact_key"
    ]
    rekeyed_pairs = [
        {
            "v1_name": match["v1_name"],
            "v2_name": match["v2_name"],
            "v1_part_key": match["v1_part_key"],
            "v2_part_key": match["v2_part_key"],
        }
        for match in matches
        if match["method"] != "exact_key"
    ]
    shell_v1 = v1_by_ident["housing/housing_shell"]
    shell_v2 = v2_by_ident["housing/housing_shell"]
    base_v1 = v1_by_ident["housing/base_plate"]
    base_v2 = v2_by_ident["housing/base_plate"]
    criteria = {
        "criterion_2_update_accuracy": {
            "v1_part_count": v1_summary["part_count"],
            "v2_part_count": v2_summary["part_count"],
            "continuing_parts": len(matches),
            "continuing_part_pairs": [
                {"v1_name": match["v1_name"], "v2_name": match["v2_name"]} for match in matches
            ],
            "matched_expected": len(matches),
            "match_method_expected_counts": method_counts,
            "min_automatic_finish_retention": 0.95,
            "expected_automatic_finish_retention": 1.0,
            "renamed_matched_by_shape": renamed_by_shape,
            "renamed_count": len(renamed_by_shape),
            "geometry_changed_matched": [
                {
                    "v1_name": item["part"],
                    "v2_name": item["part"],
                    "change": item["change"],
                    "allowed_match": ["exact_key", "probable"],
                    "expected_match": "exact_key",
                }
                for item in changes["geometry"]
            ],
            "false_matches_max": 0,
            "added_expected": [item["name"] for item in added],
            "removed_expected": [item["name"] for item in removed],
            "added_new_parts": [item["name"] for item in added if item["reason"] == "added"],
            "removed_plain_parts": [
                item["name"] for item in removed if item["reason"] == "removed"
            ],
            "split_source_removed": "Clamp A",
            "split_halves_added": ["Clamp A Left", "Clamp A Right"],
            "thresholds": {"accept": 0.9, "probable_min": 0.7},
        },
        "criterion_3_variants_and_shots_survive": {
            "run_stage06_batch_on": "product_v2.step",
            "with_v1_shots_and_variants": True,
            "v1_part_keys_preserved": exact_pairs,
            "rekeyed_pairs": rekeyed_pairs,
        },
        "criterion_4_manual_locks_and_user_props": {
            "continuing_part": "Base Plate",
            "continuing_part_key_v1": base_v1["part_key"],
            "continuing_part_key_v2": base_v2["part_key"],
            "user_prop_name": "plinth_user_note",
            "user_prop_value": "keep-me",
        },
        "criterion_7a_rounded_edges_survive": {
            "continuing_part": "Housing Shell",
            "continuing_part_key_v1": shell_v1["part_key"],
            "continuing_part_key_v2": shell_v2["part_key"],
            "property_name": "plinth_round_mm",
            "test_radius_mm": 1.0,
        },
        "criterion_7b_split_surfaces": {
            "continuing_part": "Housing Shell",
            "continuing_part_key_v1": shell_v1["part_key"],
            "continuing_part_key_v2": shell_v2["part_key"],
            "bbox_size_mm": shell_v1["bbox_size_mm"],
            "top_face_normal": [0.0, 0.0, 1.0],
            "split_angle_deg": 30.0,
            "expected_child_key_example": f"{shell_v2['part_key']}/split:1",
        },
        "criterion_8_stock_edit_fallback": {
            "scenarios": [
                {
                    "edit": "rename_all_blender_objects",
                    "expected_fallback": "geometric_fingerprint",
                    "expected_shape_identical_pairs": len(shape_identical_pairs),
                },
                {
                    "edit": "change_material_by_hand",
                    "expected": "manual_override_preserved",
                },
            ],
            "shape_identical_pairs": shape_identical_pairs,
            "geometry_changed_pairs": [
                {
                    "v1_name": item["part"],
                    "v2_name": item["part"],
                    "change": item["change"],
                }
                for item in changes["geometry"]
            ],
        },
    }
    return {
        "generator": "tests/data/gen_cad.py",
        "files": {"v1": "product_v1.step", "v2": "product_v2.step"},
        "assembly_name": REVISION_ROOT,
        "part_key_rule": (
            "sha1(product_path + occurrence_index) (importer_service/plinth_importer/keys.py)"
        ),
        "assemblies": {"v1": v1_summary, "v2": v2_summary},
        "parts": {"v1": v1_entries, "v2": v2_entries},
        "matches": matches,
        "added": added,
        "removed": removed,
        "changed": changes,
        "criteria": criteria,
    }


def generate_revision_pair(out_dir: Path) -> dict[str, Any]:
    """Write product_v1.step, product_v2.step and expected_update.json."""
    v1_entries, v1_summary, v1_by_ident = _build_revision_version(out_dir, "v1")
    v2_entries, v2_summary, v2_by_ident = _build_revision_version(out_dir, "v2")
    update = _build_expected_update(
        v1_entries, v2_entries, v1_by_ident, v2_by_ident, v1_summary, v2_summary
    )
    (out_dir / "expected_update.json").write_text(
        json.dumps(update, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    return {
        "files": {
            "product_v1.step": v1_summary,
            "product_v2.step": v2_summary,
        },
        "update": update,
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
    revision = generate_revision_pair(out_dir)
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
            "product_v1.step": revision["files"]["product_v1.step"],
            "product_v2.step": revision["files"]["product_v2.step"],
        },
    }
    (out_dir / "expected.json").write_text(
        json.dumps(expected, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    print(f"generated {len(expected['files'])} CAD files in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

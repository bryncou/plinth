# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Import CAD operator, import menu entry and drag-and-drop file handler (Stage 02)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import bpy
from bpy_extras.io_utils import ImportHelper, poll_file_object_drop

from ..importers import client as import_client

IMPORT_LABEL = "STEP / IGES CAD…"
IMPORT_EXTENSIONS = (".step", ".stp", ".iges", ".igs")
IMPORT_GLOB = "*.step;*.stp;*.iges;*.igs"

_IMPORT_MENU_FUNC: Any = None


def _quality_items():
    return [
        ("draft", "Draft", "Fastest preview mesh"),
        ("standard", "Standard", "Balanced quality (default)"),
        ("high", "High", "Finer tessellation for close-ups"),
        ("ultra", "Ultra", "Very fine tessellation; larger files"),
    ]


def _apply_sidecar_fallback(response: dict[str, Any]) -> None:
    """Ensure imported objects have metadata even if a glTF hook was unavailable."""
    metadata = response.get("metadata") or {}
    nodes = metadata.get("nodes") or []
    by_name = {str(item.get("name")): item for item in nodes if item.get("name")}
    by_key = {str(item.get("part_key")): item for item in nodes if item.get("part_key")}
    output_dir = str(response.get("output_dir") or "")
    for obj in list(getattr(bpy.data, "objects", []) or []):
        if getattr(obj, "type", "") != "MESH":
            continue
        info = None
        try:
            info = by_key.get(str(obj.get("plinth_part_key") or ""))
            if info is None:
                info = by_name.get(str(obj.name))
            if info is None:
                info = by_name.get(str(obj.name).rsplit(".", 1)[0])
        except Exception:  # noqa: BLE001
            info = None
        if info is None:
            continue
        try:
            group = obj.plinth
            group.part_key = str(info.get("part_key") or "")
            group.fingerprint = str(info.get("fingerprint") or "")
            brep = str(info.get("brep_cache") or "")
            if brep and output_dir and not Path(brep).is_absolute():
                brep = str(Path(output_dir) / brep)
            group.brep_cache = brep
        except Exception:  # noqa: BLE001
            pass


def import_cad_into_scene(
    context,
    filepath: str,
    *,
    quality: str = "standard",
    linear_mm: float | None = None,
    angular_deg: float | None = None,
    output_dir: str | None = None,
    timeout: float | None = None,
    python: str | None = None,
) -> dict[str, Any]:
    """Run the worker, import its GLB through Blender's glTF importer and tag metadata."""
    source = str(Path(filepath).expanduser())
    if not Path(source).is_file():
        raise FileNotFoundError(f"CAD file not found: {source}")
    response = import_client.import_file(
        source,
        output_dir=output_dir,
        quality=quality,
        linear_mm=linear_mm,
        angular_deg=angular_deg,
        python=python,
        timeout=timeout,
    )
    glb_path = str(response.get("glb_path") or "")
    if not glb_path or not Path(glb_path).is_file():
        raise import_client.WorkerError("Importer worker did not return a GLB file")
    result = bpy.ops.import_scene.gltf(filepath=glb_path)
    if result != {"FINISHED"}:
        raise import_client.WorkerError("Blender's glTF importer could not import the worker GLB")
    _apply_sidecar_fallback(response)
    try:
        from . import plinth_props

        scene = getattr(context, "scene", None)
        if scene is not None:
            plinth_props.ensure_scene_metadata(scene)
            scene["plinth_import_source"] = source
            scene["plinth_import_sidecar"] = str(response.get("sidecar_path") or "")
            scene["plinth_import_quality"] = quality
    except Exception:  # noqa: BLE001
        pass
    return response


class PLINTH_OT_import_cad(bpy.types.Operator, ImportHelper):
    """Import a STEP or IGES CAD model through the out-of-process importer worker."""

    bl_idname = "plinth.import_cad"
    bl_label = "Import CAD"
    bl_description = (
        "Import a STEP or IGES file as CAD parts with colours, hierarchy and B-rep face IDs"
    )
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".step"
    filter_glob: bpy.props.StringProperty(default=IMPORT_GLOB, options={"HIDDEN"})  # type: ignore[valid-type]
    quality: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Quality",
        description="Tessellation quality preset",
        items=_quality_items(),
        default="standard",
    )
    linear_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Linear Deflection (mm)",
        description="Override maximum linear mesh deflection in millimetres (0 = preset)",
        default=0.0,
        min=0.0,
        precision=4,
    )
    angular_deg: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Angular Deflection (deg)",
        description="Override maximum angle between facets in degrees (0 = preset)",
        default=0.0,
        min=0.0,
        max=90.0,
        precision=2,
    )

    def execute(self, context):
        filepath = str(self.filepath or "")
        if not filepath:
            self.report({"ERROR"}, "No STEP/IGES file selected")
            return {"CANCELLED"}
        try:
            response = import_cad_into_scene(
                context,
                filepath,
                quality=self.quality,
                linear_mm=self.linear_mm if self.linear_mm > 0.0 else None,
                angular_deg=self.angular_deg if self.angular_deg > 0.0 else None,
            )
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, f"CAD import failed: {exc}")
            return {"CANCELLED"}
        counts = response.get("counts") or {}
        self.report(
            {"INFO"},
            f"Imported {Path(filepath).name}: {counts.get('part_count', 0)} parts, "
            f"{counts.get('empty_count', 0)} assemblies",
        )
        return {"FINISHED"}


class PLINTH_FH_cad(bpy.types.FileHandler):
    """Drag-and-drop handler for STEP/IGES files."""

    bl_idname = "PLINTH_FH_cad"
    bl_label = "STEP / IGES CAD"
    bl_import_operator = "plinth.import_cad"
    bl_file_extensions = ";".join(IMPORT_EXTENSIONS)

    @classmethod
    def poll_drop(cls, context):
        return poll_file_object_drop(context)


import_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_import_cad,
    PLINTH_FH_cad,
)


def _import_menu_callback(self, _context) -> None:
    layout = self.layout
    layout.operator("plinth.import_cad", text=IMPORT_LABEL, icon="IMPORT")


def register_menu() -> None:
    global _IMPORT_MENU_FUNC
    if _IMPORT_MENU_FUNC is not None:
        return
    try:
        bpy.types.TOPBAR_MT_file_import.append(_import_menu_callback)
        _IMPORT_MENU_FUNC = _import_menu_callback
    except Exception:  # noqa: BLE001
        _IMPORT_MENU_FUNC = None


def unregister_menu() -> None:
    global _IMPORT_MENU_FUNC
    func = _IMPORT_MENU_FUNC
    _IMPORT_MENU_FUNC = None
    if func is None:
        return
    try:
        bpy.types.TOPBAR_MT_file_import.remove(func)
    except Exception:  # noqa: BLE001
        pass


def import_menu_labels() -> tuple[str, ...]:
    return (IMPORT_LABEL,)

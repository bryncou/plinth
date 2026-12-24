# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""CAD import operator, modal progress/cancel, drag-drop and metadata setup (Stage 02)."""

from __future__ import annotations

import math
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

import bpy
from bpy_extras.io_utils import ImportHelper, poll_file_object_drop
from mathutils import Vector

from ..importers import bootstrap
from ..importers import cache as cache_core
from ..importers import client as import_client
from ..importers import errors as error_core
from . import draw_hooks, part_slots, preferences, sample_scene, scene_collections

IMPORT_LABEL = "STEP / IGES CAD…"
IMPORT_EXTENSIONS = (".step", ".stp", ".iges", ".igs")
IMPORT_GLOB = "*.step;*.stp;*.iges;*.igs"
QUALITY_PRESETS = ("draft", "standard", "high", "ultra")
QUALITY_LABELS = ("Draft", "Standard", "High", "Ultra")
SHARP_ANGLE_DEG = 30.0
CAD_SETUP_TITLE = "Set Up CAD Import"
IMPORT_ACTION_SETUP = "setup"
IMPORT_ACTION_FILES = "files"
IMPORT_ACTION_DIALOG = "dialog"
SETUP_PROGRESS_NOTE = "Plinth carries on by itself when it is done."

_IMPORT_MENU_FUNC: Any = None
_TOOLTIPS_BEFORE: bool | None = None
_TOOLTIPS_GENERATION = 0
_SETUP_STATE: dict[str, Any] = {
    "message": "Checking...",
    "filepath": "",
    "joined": False,
}
_SETUP_ERROR_DATA: dict[str, Any] = {}
_PENDING_RESUME: list[str] = []
_IMPORT_PROGRESS: dict[str, Any] = {
    "active": False,
    "stage": "",
    "done": 0,
    "total": 1,
    "fraction": 0.0,
    "message": "",
    "updates": 0,
    "timer_ticks": 0,
}
_ERROR_POPUP_DATA: dict[str, Any] = {}


def import_progress() -> dict[str, Any]:
    return dict(_IMPORT_PROGRESS)


def last_error_popup_data() -> dict[str, Any]:
    return dict(_ERROR_POPUP_DATA)


def _reset_progress() -> None:
    _IMPORT_PROGRESS.update(
        active=True,
        stage="starting",
        done=0,
        total=1,
        fraction=0.0,
        message="Starting CAD import…",
        updates=0,
    )


def _set_progress(stage: str, done: int, total: int, message: str = "") -> None:
    total = max(1, int(total or 1))
    fraction = max(0.0, min(1.0, float(done) / float(total)))
    _IMPORT_PROGRESS.update(
        active=True,
        stage=str(stage),
        done=int(done),
        total=total,
        fraction=fraction,
        message=message or f"{stage} {done}/{total}",
        updates=int(_IMPORT_PROGRESS.get("updates", 0)) + 1,
    )
    try:
        wm = bpy.context.window_manager
        if wm is not None:
            wm.progress_update(int(fraction * 100.0))
    except Exception:  # noqa: BLE001
        pass


def _redraw_all() -> None:
    try:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


def build_error_popup_data(exc: BaseException) -> dict[str, Any]:
    """Build the friendly popup payload for a failed import."""
    global _ERROR_POPUP_DATA
    data = error_core.friendly_error(exc)
    _ERROR_POPUP_DATA = dict(data)
    try:
        print(f"[plinth] CAD import failed ({data['code']}):\n{data['details']}", flush=True)
    except Exception:  # noqa: BLE001
        pass
    return data


class PLINTH_OT_copy_worker_error(bpy.types.Operator):
    """Copy the worker error details to the clipboard."""

    bl_idname = "plinth.copy_worker_error"
    bl_label = "Copy details"
    bl_description = "Copy the error code, worker stderr tail and command to the clipboard"

    details: bpy.props.StringProperty(default="")  # type: ignore[valid-type]

    def execute(self, context):
        text = str(self.details or error_core.error_details_text(RuntimeError("CAD import failed")))
        try:
            context.window_manager.clipboard = text
        except Exception:  # noqa: BLE001
            pass
        self.report({"INFO"}, "Copied import error details")
        return {"FINISHED"}


class PLINTH_OT_dismiss_worker_error(bpy.types.Operator):
    """Close the import error popup."""

    bl_idname = "plinth.dismiss_worker_error"
    bl_label = "Close"
    bl_description = "Close this message"

    def execute(self, context):
        _restore_tooltips()
        return {"CANCELLED"}


def _draw_error_popup(menu, _context) -> None:
    data = _ERROR_POPUP_DATA
    if not data:
        layout = menu.layout
        layout.label(text="No import error details available")
        return
    layout = menu.layout
    for line in str(data.get("message", "")).splitlines():
        if line.strip():
            layout.label(text=line[:120])
    layout.separator()
    row = layout.row(align=True)
    op = row.operator("plinth.copy_worker_error", text=data.get("copy_button", "Copy details"))
    op.details = str(data.get("details", ""))
    row.operator("plinth.dismiss_worker_error", text=data.get("close_button", "Close"))


def show_import_error(context, exc: BaseException) -> dict[str, Any]:
    data = build_error_popup_data(exc)
    try:
        window_manager = getattr(context, "window_manager", None) or bpy.context.window_manager
        if window_manager is not None and not bpy.app.background:
            window_manager.popup_menu(
                _draw_error_popup, title=str(data.get("title", "CAD import failed")), icon="ERROR"
            )
    except Exception:  # noqa: BLE001
        pass
    return data


def choose_import_action(*, worker_installed: bool, filepath: str) -> str:
    """Which step Import starts: the setup popup, the file browser or the options dialog."""
    if not worker_installed:
        return IMPORT_ACTION_SETUP
    if not str(filepath or "").strip():
        return IMPORT_ACTION_FILES
    return IMPORT_ACTION_DIALOG


def import_path_problem(filepath: str) -> tuple[str, str] | None:
    """Return ``(code, message)`` for a path the importer cannot read, else None."""
    text = str(filepath or "").strip()
    if not text:
        return ("bad_request", "No STEP/IGES file selected")
    path = Path(text).expanduser()
    if not path.exists():
        return ("not_found", f"The CAD file does not exist: {path}")
    if path.is_dir():
        return ("import_failed", f"That is a folder, not a STEP or IGES file: {path}")
    if path.suffix.lower() not in IMPORT_EXTENSIONS:
        return (
            "import_failed",
            f"Not a STEP or IGES file: {path.name} (expected .step, .stp, .iges or .igs)",
        )
    return None


def _main_window() -> Any:
    try:
        windows = bpy.context.window_manager.windows
        return windows[0] if len(windows) else None
    except Exception:  # noqa: BLE001
        return None


def _set_status_text(text: str | None) -> None:
    """Set the status text; clearing also reaches workspaces that are not current now."""
    workspaces: list[Any] = []
    try:
        current = getattr(bpy.context, "workspace", None)
        if current is not None:
            workspaces.append(current)
        for window in bpy.context.window_manager.windows:
            workspace = getattr(window, "workspace", None)
            if workspace is not None and workspace not in workspaces:
                workspaces.append(workspace)
    except Exception:  # noqa: BLE001
        pass
    if text is None:
        try:
            for workspace in bpy.data.workspaces:
                if workspace not in workspaces:
                    workspaces.append(workspace)
        except Exception:  # noqa: BLE001
            pass
    for workspace in workspaces:
        try:
            workspace.status_text_set(text)
        except Exception:  # noqa: BLE001
            pass


def _pause_tooltips() -> None:
    """Keep asset tooltips from covering the progress popup without moving the user's mouse."""
    global _TOOLTIPS_BEFORE, _TOOLTIPS_GENERATION
    if getattr(bpy.app, "background", False):
        return
    try:
        view = bpy.context.preferences.view
        if _TOOLTIPS_BEFORE is None:
            _TOOLTIPS_BEFORE = bool(view.show_tooltips)
            _TOOLTIPS_GENERATION += 1
        view.show_tooltips = False
    except Exception:  # noqa: BLE001
        pass


def _restore_tooltips() -> None:
    global _TOOLTIPS_BEFORE
    if _TOOLTIPS_BEFORE is None:
        return
    try:
        bpy.context.preferences.view.show_tooltips = _TOOLTIPS_BEFORE
    except Exception:  # noqa: BLE001
        pass
    finally:
        _TOOLTIPS_BEFORE = None


def _schedule_restore_tooltips(delay: float = 2.0) -> None:
    """Bring tooltips back after the window has settled; a tooltip must not cover a popup."""
    if _TOOLTIPS_BEFORE is None:
        return
    generation = _TOOLTIPS_GENERATION

    def _restore() -> float | None:
        if generation == _TOOLTIPS_GENERATION:
            _restore_tooltips()
        return None

    try:
        bpy.app.timers.register(_restore, first_interval=delay, persistent=True)
    except Exception:  # noqa: BLE001
        _restore_tooltips()


def _close_setup_progress() -> None:
    """Close open popups (the setup progress popup) on the main window.

    Blender 5.2 has no popup-dismiss call for timers; reassigning the window's workspace
    to itself closes open popups, so the progress popup does not stay behind. The main
    window is looked up here, at the moment of use, because opening another file frees
    the window that existed when the install started.
    """
    win = _main_window()
    if win is None:
        return
    try:
        win.workspace = win.workspace
    except Exception:  # noqa: BLE001
        pass


def setup_progress_text() -> str:
    """The plain-words status the setup popup shows: the running install's word."""
    state = preferences.worker_install_state()
    if state.get("active"):
        return preferences.worker_install_progress_word(str(state.get("stage") or ""))
    return str(_SETUP_STATE.get("message") or "Checking...")


def _open_setup_dialog(context, filepath: str) -> Any:
    """Open the setup popup from Import, carrying a dropped file through."""
    _ = context
    if filepath:
        return bpy.ops.plinth.cad_setup("INVOKE_DEFAULT", filepath=filepath)
    return bpy.ops.plinth.cad_setup("INVOKE_DEFAULT")


def _open_setup_progress() -> None:
    """Reopen the setup popup in progress mode so Studio users see the download."""

    def _show() -> float | None:
        win = _main_window()
        if win is None:
            return None
        _pause_tooltips()
        try:
            with bpy.context.temp_override(window=win):
                bpy.ops.plinth.cad_setup("INVOKE_DEFAULT", progress=True)
        except Exception:  # noqa: BLE001
            pass
        return None

    try:
        bpy.app.timers.register(_show, first_interval=0.05, persistent=True)
    except Exception:  # noqa: BLE001
        pass


def _run_import_operator(filepath: str) -> None:
    """Start plinth.import_cad in the main window, for the dropped file or the browser."""
    win = _main_window()
    if win is None:
        return
    try:
        with bpy.context.temp_override(window=win):
            if filepath:
                bpy.ops.plinth.import_cad("INVOKE_DEFAULT", filepath=filepath)
            else:
                bpy.ops.plinth.import_cad("INVOKE_DEFAULT")
    except Exception:  # noqa: BLE001
        pass


def _resume_timer() -> float | None:
    while _PENDING_RESUME:
        filepath = _PENDING_RESUME.pop(0)
        _run_import_operator(filepath)
    return None


def _schedule_resume_import(filepath: str) -> None:
    """Carry on with the import from a fresh timer, once the setup popup has closed."""
    _PENDING_RESUME.append(str(filepath or ""))
    try:
        bpy.app.timers.register(_resume_timer, first_interval=0.1, persistent=True)
    except Exception:  # noqa: BLE001
        pass


def start_setup_install(context, *, filepath: str = "", repair: bool = False) -> bool:
    """Start the shared background install for the Import flow; False if one already runs."""
    _ = context
    if preferences.worker_install_state().get("active") and _SETUP_STATE.get("joined"):
        # This flow is already following the running install: show it, never start a second.
        _open_setup_progress()
        return False
    target_filepath = str(filepath or "")
    _SETUP_STATE["filepath"] = target_filepath
    _SETUP_STATE["message"] = "Checking..."
    _SETUP_STATE["joined"] = True

    def _on_progress(word: str) -> None:
        if word == _SETUP_STATE.get("message"):
            return
        _SETUP_STATE["message"] = word
        _set_status_text(word)
        _redraw_all()
        preferences.redraw_windows()
        # Popup layouts are cached once drawn, so reopen the setup popup to show new words.
        _open_setup_progress()

    def _on_done(error: BaseException | None) -> None:
        _SETUP_STATE["joined"] = False
        _close_setup_progress()
        _set_status_text(None)
        _redraw_all()
        if error is None:
            _schedule_resume_import(target_filepath)
        else:
            show_setup_error(error, filepath=target_filepath)

    started = preferences.start_worker_install(
        repair=bool(repair), consent=True, on_progress=_on_progress, on_done=_on_done
    )
    _open_setup_progress()
    return started


def last_setup_error_data() -> dict[str, Any]:
    return dict(_SETUP_ERROR_DATA)


def _draw_setup_error_popup(menu, _context) -> None:
    data = _SETUP_ERROR_DATA
    layout = menu.layout
    lines = [line for line in str(data.get("message", "")).splitlines() if line.strip()]
    if not lines:
        layout.label(text="Setting up CAD import failed", icon="ERROR")
    for index, line in enumerate(lines[:8]):
        layout.label(text=line[:120], icon="ERROR" if index == 0 else "NONE")
    layout.separator()
    row = layout.row(align=True)
    retry = row.operator("plinth.cad_setup_retry", text="Try Again")
    retry.filepath = str(data.get("filepath", ""))
    copy = row.operator("plinth.copy_worker_error", text=data.get("copy_button", "Copy details"))
    copy.details = str(data.get("details", ""))
    row.operator("plinth.dismiss_worker_error", text=data.get("close_button", "Close"))


def show_setup_error(exc: BaseException, *, filepath: str = "") -> dict[str, Any]:
    """Show the setup failure with the message, Try Again and the copy-details button."""
    friendly = error_core.friendly_error(exc)
    data = {
        "message": str(friendly.get("message") or str(exc) or exc.__class__.__name__),
        "details": str(friendly.get("details") or error_core.error_details_text(exc)),
        "copy_button": str(friendly.get("copy_button") or "Copy details"),
        "close_button": str(friendly.get("close_button") or "Close"),
        "filepath": str(filepath or ""),
    }
    _SETUP_ERROR_DATA.clear()
    _SETUP_ERROR_DATA.update(data)
    try:
        window_manager = getattr(bpy.context, "window_manager", None)
        if window_manager is not None and not bpy.app.background:
            win = _main_window()
            overrides = {"window": win} if win is not None else {}
            with bpy.context.temp_override(**overrides):
                window_manager.popup_menu(
                    _draw_setup_error_popup, title="CAD Import Setup Failed", icon="ERROR"
                )
    except Exception:  # noqa: BLE001
        pass
    return data


class PLINTH_OT_cad_setup(bpy.types.Operator):
    """Download the one-time CAD import worker so Plinth can read STEP and IGES files."""

    bl_idname = "plinth.cad_setup"
    bl_label = CAD_SETUP_TITLE
    bl_description = "Download Plinth's CAD import worker (one time)"
    bl_options = {"REGISTER"}

    filepath: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="File Path",
        description="CAD file that started this setup; imported after the download",
        subtype="FILE_PATH",
        options={"SKIP_SAVE"},
    )
    repair: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Repair",
        description="Recreate the worker environment from scratch",
        default=False,
        options={"SKIP_SAVE"},
    )
    progress: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Progress",
        description="Show the download progress instead of the Download button",
        default=False,
        options={"SKIP_SAVE"},
    )

    def invoke(self, context, event):
        wm = context.window_manager
        if self.progress or preferences.worker_install_state().get("active"):
            # A second Import click while an install runs shows its progress, not a new dialog.
            self.progress = True
            return wm.invoke_popup(self, width=380)
        # The cursor stays where the user clicked; an asset tooltip underneath would cover
        # the progress popup that opens at the same spot.
        _pause_tooltips()
        return wm.invoke_props_dialog(
            self, width=380, title=CAD_SETUP_TITLE, confirm_text="Download"
        )

    def cancel(self, context):
        if not self.progress:
            _restore_tooltips()
        return None

    def draw(self, context):
        layout = self.layout
        if self.progress:
            layout.label(text=setup_progress_text(), icon="TIME")
            layout.label(text=SETUP_PROGRESS_NOTE)
            return
        layout.label(text=preferences.SETUP_TEXT_ONE)
        layout.label(text=preferences.SETUP_TEXT_TWO)

    def execute(self, context):
        # The click on Download is the consent: nothing was downloaded before it.
        start_setup_install(context, filepath=str(self.filepath or ""), repair=bool(self.repair))
        return {"FINISHED"}


class PLINTH_OT_cad_setup_retry(bpy.types.Operator):
    """Try the CAD import setup again, repairing a half-made environment."""

    bl_idname = "plinth.cad_setup_retry"
    bl_label = "Try Again"
    bl_description = "Download and set up the CAD import worker again"
    bl_options = {"REGISTER"}

    filepath: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="File Path",
        description="CAD file that started this setup; imported after the download",
        subtype="FILE_PATH",
        options={"SKIP_SAVE"},
    )

    def execute(self, context):
        # A half-made venv already has its python file, so a plain install would skip it.
        start_setup_install(context, filepath=str(self.filepath or ""), repair=True)
        return {"FINISHED"}


def _apply_sidecar_fallback(response: dict[str, Any], objects: list[Any] | None = None) -> None:
    """Ensure imported objects have metadata even if a glTF hook was unavailable."""
    metadata = response.get("metadata") or {}
    nodes = metadata.get("nodes") or []
    by_name = {str(item.get("name")): item for item in nodes if item.get("name")}
    by_key = {str(item.get("part_key")): item for item in nodes if item.get("part_key")}
    definitions = metadata.get("definitions") or {}
    candidates = list(objects or getattr(bpy.data, "objects", []) or [])
    for obj in candidates:
        if getattr(obj, "type", "") != "MESH":
            continue
        info = None
        try:
            info = by_key.get(str(obj.get("plinth_part_key") or ""))
            if info is None:
                group = getattr(obj, "plinth", None)
                if group is not None:
                    info = by_key.get(str(getattr(group, "part_key", "") or ""))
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
            group.part_key = str(info.get("part_key") or group.part_key or "")
            group.fingerprint = str(info.get("fingerprint") or group.fingerprint or "")
            definition = definitions.get(str(info.get("definition_id") or ""))
            if isinstance(definition, dict):
                if definition.get("plinth_fp"):
                    obj["plinth_fp"] = str(definition.get("plinth_fp"))
                if not obj.get("plinth_cad_path") and info.get("cad_path"):
                    obj["plinth_cad_path"] = str(info.get("cad_path"))
                if not obj.get("plinth_product_path") and info.get("product_path"):
                    obj["plinth_product_path"] = str(info.get("product_path"))
            if info.get("brep_sha"):
                obj["plinth_brep_sha"] = str(info.get("brep_sha"))
        except Exception:  # noqa: BLE001
            pass


_CAD_MATERIAL_RE = re.compile(r"^CAD #[0-9A-Fa-f]{6}(?:\.\d{3})?$")


def _material_base_name(name: str) -> str:
    return re.sub(r"\.\d{3}$", "", str(name or ""))


def _mark_and_reuse_materials(
    imported_objects: list[Any], existing_materials: list[Any]
) -> None:
    """Reuse existing CAD #RRGGBB materials and tag them with plinth_cad_colour."""
    existing_by_base: dict[str, Any] = {}
    for mat in existing_materials:
        if mat is None:
            continue
        base = _material_base_name(mat.name)
        current = existing_by_base.get(base)
        if current is None or str(mat.name) == base:
            existing_by_base[base] = mat
    existing_set = set(existing_by_base.values())
    new_materials: set[Any] = set()
    for obj in imported_objects:
        if getattr(obj, "type", "") != "MESH" or obj.data is None:
            continue
        for mat in obj.data.materials:
            if mat is not None and mat not in existing_set:
                new_materials.add(mat)
    for obj in imported_objects:
        if getattr(obj, "type", "") != "MESH" or obj.data is None:
            continue
        for index, mat in enumerate(list(obj.data.materials)):
            if mat is None:
                continue
            base = _material_base_name(mat.name)
            if _CAD_MATERIAL_RE.match(mat.name or ""):
                target = existing_by_base.get(base)
                if target is not None and target != mat:
                    obj.data.materials[index] = target
                    new_materials.discard(mat)
                    mat = target
            if _CAD_MATERIAL_RE.match(str(mat.name or "")):
                try:
                    mat["plinth_cad_colour"] = True
                except Exception:  # noqa: BLE001
                    pass
    for mat in list(bpy.data.materials):
        if mat is not None and _CAD_MATERIAL_RE.match(str(mat.name or "")):
            try:
                mat["plinth_cad_colour"] = True
            except Exception:  # noqa: BLE001
                pass
    for mat in list(new_materials):
        try:
            if getattr(mat, "users", 0) == 0:
                bpy.data.materials.remove(mat)
        except Exception:  # noqa: BLE001
            pass
    # Clean up suffixed duplicates left behind by an earlier glTF import; keep
    # the canonical unsuffixed CAD #RRGGBB material.
    for mat in list(bpy.data.materials):
        if mat is None:
            continue
        name = str(mat.name or "")
        if not _CAD_MATERIAL_RE.match(name):
            continue
        if name != _material_base_name(name) and getattr(mat, "users", 0) == 0:
            try:
                bpy.data.materials.remove(mat)
            except Exception:  # noqa: BLE001
                pass


def _polygon_vertices(polygon: Any) -> list[int]:
    try:
        return [int(value) for value in polygon.vertices]
    except Exception:  # noqa: BLE001
        return []


def _weld_mesh(old_mesh: Any, sharp_angle_deg: float = SHARP_ANGLE_DEG) -> Any:
    """Merge coincident vertices across B-rep faces, keep normals, mark sharp edges."""
    if old_mesh is None or len(old_mesh.polygons) == 0 or len(old_mesh.vertices) == 0:
        return old_mesh
    coords = [(float(v.co.x), float(v.co.y), float(v.co.z)) for v in old_mesh.vertices]
    lo = [min(point[index] for point in coords) for index in range(3)]
    hi = [max(point[index] for point in coords) for index in range(3)]
    size = max(hi[index] - lo[index] for index in range(3))
    tolerance = max(1e-10, size * 1e-6)
    grid = tolerance
    buckets: dict[tuple[int, int, int], list[int]] = {}
    canonical_coords: list[tuple[float, float, float]] = []
    remap: list[int] = [0] * len(coords)
    for old_index, point in enumerate(coords):
        cell = (
            int(math.floor(point[0] / grid)),
            int(math.floor(point[1] / grid)),
            int(math.floor(point[2] / grid)),
        )
        found = -1
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for candidate in buckets.get((cell[0] + dx, cell[1] + dy, cell[2] + dz), []):
                        other = canonical_coords[candidate]
                        dist2 = (
                            (point[0] - other[0]) ** 2
                            + (point[1] - other[1]) ** 2
                            + (point[2] - other[2]) ** 2
                        )
                        if dist2 <= tolerance * tolerance:
                            found = candidate
                            break
                    if found >= 0:
                        break
                if found >= 0:
                    break
            if found >= 0:
                break
        if found < 0:
            found = len(canonical_coords)
            canonical_coords.append(point)
            buckets.setdefault(cell, []).append(found)
        remap[old_index] = found
    uv_names = [str(layer.name) for layer in old_mesh.uv_layers]
    old_uv_data: list[float] = []
    if old_mesh.uv_layers:
        old_uv_data = [0.0] * (len(old_mesh.uv_layers[0].data) * 2)
        old_mesh.uv_layers[0].data.foreach_get("uv", old_uv_data)
    corner_normals: list[tuple[float, float, float]] = []
    try:
        for item in old_mesh.corner_normals:
            vector = getattr(item, "vector", item)
            corner_normals.append((float(vector[0]), float(vector[1]), float(vector[2])))
    except Exception:  # noqa: BLE001
        corner_normals = []
    face_attr = old_mesh.attributes.get("plinth_brep_face")
    face_ids: list[int] = []
    if face_attr is not None:
        try:
            face_ids = [0] * len(face_attr.data)
            face_attr.data.foreach_get("value", face_ids)
        except Exception:  # noqa: BLE001
            face_ids = []
    new_polygons: list[list[int]] = []
    new_material_indices: list[int] = []
    new_face_ids: list[int] = []
    new_uvs: list[float] = []
    new_normals: list[tuple[float, float, float]] = []
    for poly_index, polygon in enumerate(old_mesh.polygons):
        vertices = _polygon_vertices(polygon)
        mapped = [remap[index] for index in vertices]
        if len(mapped) < 3 or len(set(mapped)) < 3:
            continue
        new_polygons.append(mapped)
        new_material_indices.append(int(getattr(polygon, "material_index", 0)))
        new_face_ids.append(face_ids[poly_index] if poly_index < len(face_ids) else -1)
        loop_start = int(getattr(polygon, "loop_start", 0))
        loop_total = int(getattr(polygon, "loop_total", len(mapped)))
        for offset in range(loop_total):
            loop_index = loop_start + offset
            if old_uv_data:
                base = loop_index * 2
                if base + 1 < len(old_uv_data):
                    new_uvs.extend((old_uv_data[base], old_uv_data[base + 1]))
                else:
                    new_uvs.extend((0.0, 0.0))
            if loop_index < len(corner_normals):
                new_normals.append(corner_normals[loop_index])
    if not new_polygons:
        return old_mesh
    new_mesh = bpy.data.meshes.new(str(old_mesh.name) + "_welded")
    new_mesh.from_pydata(canonical_coords, [], new_polygons)
    new_mesh.update()
    for mat in old_mesh.materials:
        new_mesh.materials.append(mat)
    if len(new_mesh.polygons) == len(new_material_indices):
        new_mesh.polygons.foreach_set("material_index", new_material_indices)
        try:
            new_mesh.polygons.foreach_set("use_smooth", [True] * len(new_material_indices))
        except Exception:  # noqa: BLE001
            for polygon in new_mesh.polygons:
                polygon.use_smooth = True
    if new_uvs:
        uv_layer = new_mesh.uv_layers.new(name=uv_names[0] if uv_names else "UVMap")
        try:
            uv_layer.data.foreach_set("uv", new_uvs)
        except Exception:  # noqa: BLE001
            pass
    if new_face_ids:
        attribute = new_mesh.attributes.new("plinth_brep_face", "INT", "FACE")
        attribute.data.foreach_set("value", new_face_ids)
    if len(new_normals) == len(new_mesh.loops):
        try:
            new_mesh.normals_split_custom_set(new_normals)
        except Exception:  # noqa: BLE001
            pass
    new_mesh.update()
    adjacency: dict[tuple[int, int], list[tuple[int, Any]]] = {}
    normals_list = list(new_mesh.polygon_normals)
    for poly_index, polygon in enumerate(new_mesh.polygons):
        vertices = _polygon_vertices(polygon)
        face_id = new_face_ids[poly_index] if poly_index < len(new_face_ids) else -1
        normal = normals_list[poly_index] if poly_index < len(normals_list) else None
        count = len(vertices)
        for offset in range(count):
            a = vertices[offset]
            b = vertices[(offset + 1) % count]
            key = (a, b) if a <= b else (b, a)
            adjacency.setdefault(key, []).append((face_id, normal))
    threshold = math.cos(math.radians(sharp_angle_deg))
    sharp_keys: set[tuple[int, int]] = set()
    for key, entries in adjacency.items():
        if len(entries) != 2:
            continue
        (face_a, normal_a), (face_b, normal_b) = entries
        if face_a == face_b or normal_a is None or normal_b is None:
            continue
        try:
            dot = float(normal_a.dot(normal_b))
        except Exception:  # noqa: BLE001
            dot = 1.0
        if dot < threshold:
            sharp_keys.add(key)
    sharp_attr = None
    try:
        sharp_attr = new_mesh.attributes.get("sharp_edge")
        if sharp_attr is None:
            sharp_attr = new_mesh.attributes.new("sharp_edge", "BOOLEAN", "EDGE")
    except Exception:  # noqa: BLE001
        sharp_attr = None
    for edge_index, edge in enumerate(new_mesh.edges):
        a, b = int(edge.vertices[0]), int(edge.vertices[1])
        key = (a, b) if a <= b else (b, a)
        if key in sharp_keys:
            try:
                edge.use_edge_sharp = True
            except Exception:  # noqa: BLE001
                pass
            if sharp_attr is not None:
                try:
                    sharp_attr.data[edge_index].value = True
                except Exception:  # noqa: BLE001
                    pass
    return new_mesh


def _weld_imported_meshes(imported_objects: list[Any]) -> None:
    old_meshes: list[Any] = []
    seen: dict[int, Any] = {}
    for obj in imported_objects:
        if getattr(obj, "type", "") != "MESH" or obj.data is None:
            continue
        pointer = obj.data.as_pointer()
        merged = seen.get(pointer)
        if merged is None:
            old_mesh = obj.data
            merged = _weld_mesh(old_mesh)
            seen[pointer] = merged
            old_meshes.append(old_mesh)
        obj.data = merged
    for old_mesh in old_meshes:
        try:
            if getattr(old_mesh, "users", 0) == 0:
                bpy.data.meshes.remove(old_mesh)
        except Exception:  # noqa: BLE001
            pass


def _imported_mesh_bounds(objects: list[Any]) -> tuple[Vector, Vector] | None:
    points: list[Vector] = []
    for obj in objects:
        if getattr(obj, "type", "") != "MESH":
            continue
        try:
            for corner in obj.bound_box:
                points.append(obj.matrix_world @ Vector(corner))
        except Exception:  # noqa: BLE001
            continue
    if not points:
        return None
    low = Vector(
        (
            min(point.x for point in points),
            min(point.y for point in points),
            min(point.z for point in points),
        )
    )
    high = Vector(
        (
            max(point.x for point in points),
            max(point.y for point in points),
            max(point.z for point in points),
        )
    )
    return low, high


def _place_imported_objects(imported_objects: list[Any]) -> Vector:
    """Offset top-level roots so bbox min Z is 0 and XY is centred; store originals."""
    try:
        bpy.context.view_layer.update()
    except Exception:  # noqa: BLE001
        pass
    bounds = _imported_mesh_bounds(imported_objects)
    offset = Vector((0.0, 0.0, 0.0))
    if bounds is not None:
        low, high = bounds
        offset = Vector((-(low.x + high.x) / 2.0, -(low.y + high.y) / 2.0, -low.z))
    imported_set = set(imported_objects)
    roots: list[Any] = []
    for obj in imported_objects:
        parent = getattr(obj, "parent", None)
        if parent is None or parent not in imported_set:
            roots.append(obj)
    for root in roots:
        try:
            matrix = root.matrix_world.copy()
            flat = [float(matrix[row][col]) for row in range(4) for col in range(4)]
            root["plinth_original_matrix"] = flat
            matrix.translation = matrix.translation + offset
            root.matrix_world = matrix
        except Exception:  # noqa: BLE001
            continue
    try:
        bpy.context.view_layer.update()
    except Exception:  # noqa: BLE001
        pass
    return offset


def _import_glb_and_finalize(
    context,
    response: dict[str, Any],
    *,
    source: str,
    quality: str,
    before_objects: set[Any],
    before_materials: list[Any],
    apply_rules: bool = False,
    rule_set: str = "",
) -> dict[str, Any]:
    glb_path = str(response.get("glb_path") or "")
    if not glb_path or not Path(glb_path).is_file():
        raise import_client.WorkerError("Importer worker did not return a GLB file")
    result = bpy.ops.import_scene.gltf(filepath=glb_path)
    if result != {"FINISHED"}:
        raise import_client.WorkerError("Blender's glTF importer could not import the worker GLB")
    try:
        scene = getattr(context, "scene", None) or bpy.context.scene
        imported = [obj for obj in list(scene.objects) if obj not in before_objects]
    except Exception:  # noqa: BLE001
        imported = [obj for obj in bpy.data.objects if obj not in before_objects]
    try:
        # Layout-spec §2.3: imported parts go into the Model collection (first import
        # creates it; opening a file never does).
        scene_collections.place_imported(scene, imported)
    except Exception:  # noqa: BLE001 - never fail an import over collection placement
        pass
    _apply_sidecar_fallback(response, imported)
    _mark_and_reuse_materials(imported, before_materials)
    _weld_imported_meshes(imported)
    # Repeated parts share one mesh: give each its own finish slots.
    part_slots.own_slots(imported)
    offset = _place_imported_objects(imported)
    mesh_objects = [obj for obj in imported if getattr(obj, "type", "") == "MESH"]
    cache_core.install_brep_for_objects(mesh_objects, response, source_path=source)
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
    response["placed_offset"] = [float(offset.x), float(offset.y), float(offset.z)]
    if mesh_objects:
        _replace_sample_product(context, scene)
        _activate_first_part(context, mesh_objects)
    _record_cad_colours(mesh_objects)
    if apply_rules:
        response["finish_rules"] = _apply_finish_rules_after_import(
            context, mesh_objects, rule_set_name=rule_set
        )
    return response


def _replace_sample_product(context, scene) -> None:
    """Swap the startup file's sample speaker for the imported model and re-fit the studio.

    Only the first import into the sample scene does this: its lights, ground and camera were
    sized for the speaker that is now gone. Later imports leave the user's scene alone.
    """
    if not sample_scene.remove_product(scene):
        return
    from . import camera_builder, lighting_builder, studio_shell

    lighting_builder.refit_studio(context, scene)
    if scene.camera is None:
        return
    framed = camera_builder.frame_camera(scene.camera, scene, context=context)
    if framed is not None:
        # The default 100 mm near clip would cut into a small product framed close up.
        data = scene.camera.data
        data.clip_start = min(float(data.clip_start), float(framed["distance"]) * 0.01)
    studio_shell.pivot_studio_views(context)


def _activate_first_part(context, mesh_objects) -> None:
    """Make an imported part active.

    The glTF importer leaves an assembly Empty active, and the Scene and Material tabs show
    nothing for an Empty.
    """
    try:
        layer = context.view_layer
        part = next(obj for obj in mesh_objects if obj.name in layer.objects)
        part.select_set(True)
        layer.objects.active = part
    except Exception:  # noqa: BLE001 - a part to look at first is a convenience
        pass


def _record_cad_colours(objects) -> None:
    """Remember each imported part's CAD colour per slot for Finish Rules; never fatal."""
    try:
        from . import finish_rules

        finish_rules.record_cad_colours(objects)
    except Exception:  # noqa: BLE001
        pass


def _apply_finish_rules_after_import(
    context, objects, *, rule_set_name: str = ""
) -> dict[str, Any]:
    """Apply Finish Rules to freshly imported mesh objects; never fails the import."""
    try:
        from . import finish_rules

        return finish_rules.apply_rules_after_import(context, objects, rule_set_name=rule_set_name)
    except Exception as exc:  # noqa: BLE001
        return {
            "rule_set": rule_set_name or "Default",
            "assigned": 0,
            "assignments": [],
            "skipped_locked": [],
            "unlocked": [],
            "unmatched": [],
            "warnings": [f"Finish Rules could not run: {exc}"],
        }


def _worker_python_or_none() -> str | None:
    for env_name in ("PLINTH_WORKER_PYTHON", "PLINTH_IMPORTER_PYTHON"):
        value = os.environ.get(env_name, "").strip()
        if value:
            return str(Path(value).expanduser())
    if bootstrap.worker_venv_exists():
        return str(bootstrap.worker_venv_python())
    return None


def _ensure_worker_for_sync() -> str | None:
    python = _worker_python_or_none()
    if python:
        return python
    wheels = bootstrap.wheels_dir()
    if bootstrap._bundled_wheels(wheels):
        return str(bootstrap.bootstrap_worker(wheels=wheels))
    raise import_client.WorkerError(
        "Plinth's CAD worker is not installed. Click Import to set up CAD import.",
        code="worker_not_installed",
    )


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
    memory_limit_mb: int | None = None,
    apply_rules: bool = False,
    rule_set: str = "",
) -> dict[str, Any]:
    """Synchronous import helper for scripts and tests (runs the worker to completion).

    ``apply_rules`` turns on Finish Rules after the import (the import dialog does this by
    default); the helper defaults to off so Stage 02 CAD tests keep raw ``CAD #RRGGBB``.
    """
    source = str(Path(filepath).expanduser())
    if not Path(source).is_file():
        raise FileNotFoundError(f"CAD file not found: {source}")
    if python is None:
        python = _ensure_worker_for_sync()
    out_dir = Path(output_dir).expanduser() if output_dir else Path(
        tempfile.mkdtemp(prefix="plinth-import-")
    )
    scene = getattr(context, "scene", None) or bpy.context.scene
    before_objects = set(list(scene.objects))
    before_materials = list(bpy.data.materials)
    response = import_client.import_file(
        source,
        output_dir=out_dir,
        quality=quality,
        linear_mm=linear_mm,
        angular_deg=angular_deg,
        python=python,
        timeout=timeout,
        memory_limit_mb=memory_limit_mb,
    )
    return _import_glb_and_finalize(
        context,
        response,
        source=source,
        quality=quality,
        before_objects=before_objects,
        before_materials=before_materials,
        apply_rules=apply_rules,
        rule_set=rule_set,
    )


class ModalImportSession:
    """Non-blocking import worker session driven by a UI timer.

    The worker runs in a subprocess; progress lines are queued by a reader
    thread and drained in :meth:`on_timer` on the main thread. Only the final
    glTF import runs in Blender.
    """

    def __init__(
        self,
        context,
        filepath: str,
        *,
        quality: str = "standard",
        linear_mm: float | None = None,
        angular_deg: float | None = None,
        output_dir: str | None = None,
        python: str | None = None,
        memory_limit_mb: int | None = None,
        env: dict[str, str] | None = None,
        allow_worker_download: bool = False,
        apply_rules: bool = False,
        rule_set: str = "",
    ) -> None:
        self.context = context
        self.apply_rules = bool(apply_rules)
        self.rule_set = str(rule_set or "")
        self.filepath = str(Path(filepath).expanduser())
        self.quality = quality
        self.linear_mm = linear_mm
        self.angular_deg = angular_deg
        self.output_dir = (
            Path(output_dir).expanduser().resolve()
            if output_dir
            else Path(tempfile.mkdtemp(prefix="plinth-import-"))
        )
        self._created_output_dir = output_dir is None
        self.python = python
        self.memory_limit_mb = memory_limit_mb
        self.env = env
        self.allow_worker_download = allow_worker_download
        self.process: import_client.ImportProcess | None = None
        self.bootstrap_thread: Any = None
        self.bootstrap_state: dict[str, Any] = {}
        self.response: dict[str, Any] | None = None
        self.error: BaseException | None = None
        self.done = False
        self.cancelled = False
        self.started_at = time.monotonic()
        self.timer_ticks = 0
        self.timer_handler_calls = 0
        scene = getattr(context, "scene", None) or bpy.context.scene
        self.before_objects = set(list(scene.objects))
        self.before_materials = list(bpy.data.materials)
        _reset_progress()
        try:
            wm = getattr(context, "window_manager", None) or bpy.context.window_manager
            if wm is not None:
                wm.progress_begin(0, 100)
        except Exception:  # noqa: BLE001
            pass
        worker_python = python or _worker_python_or_none()
        if worker_python is None:
            self.bootstrap_thread, self.bootstrap_state = bootstrap.run_bootstrap_in_thread(
                progress=self._bootstrap_progress,
                consent=True if allow_worker_download else None,
                consent_cb=(lambda: bool(allow_worker_download)),
                repair=False,
            )
            _set_progress("worker", 0, 1, "Preparing CAD worker…")
        else:
            self._start_process(worker_python)

    def _bootstrap_progress(self, payload: dict[str, Any]) -> None:
        message = str(payload.get("message") or "Preparing CAD worker…")
        _set_progress("worker", 0, 1, message)

    def _start_process(self, python: str | None = None) -> None:
        request: dict[str, Any] = {
            "command": "import",
            "path": self.filepath,
            "quality": self.quality,
            "include_brep": True,
            "output_dir": str(self.output_dir),
        }
        if self.linear_mm is not None:
            request["linear_mm"] = float(self.linear_mm)
        if self.angular_deg is not None:
            request["angular_deg"] = float(self.angular_deg)
        self.process = import_client.ImportProcess(
            request,
            python=python or self.python,
            env=self.env,
            memory_limit_mb=self.memory_limit_mb,
            output_dir=self.output_dir,
        )
        _set_progress("starting", 0, 1, "Starting CAD worker…")

    def _finish_progress(self, message: str) -> None:
        _IMPORT_PROGRESS.update(active=False, fraction=1.0, message=message, stage="done")
        try:
            wm = getattr(self.context, "window_manager", None) or bpy.context.window_manager
            if wm is not None:
                wm.progress_update(100)
                wm.progress_end()
        except Exception:  # noqa: BLE001
            pass
        _redraw_all()

    def _handle_progress_event(self, event: dict[str, Any]) -> None:
        stage = str(event.get("stage") or "")
        done = int(event.get("done", 0) or 0)
        total = int(event.get("total", 1) or 1)
        label = {
            "read": "Reading CAD file",
            "heal": "Checking geometry",
            "mesh": "Tessellating parts",
            "write": "Writing meshes",
        }.get(stage, stage.title() or "Importing")
        _set_progress(stage, done, total, f"{label} {done}/{total}")
        _redraw_all()


    def _complete(self, response: dict[str, Any]) -> None:
        self.response = _import_glb_and_finalize(
            self.context,
            response,
            source=self.filepath,
            quality=self.quality,
            before_objects=self.before_objects,
            before_materials=self.before_materials,
            apply_rules=self.apply_rules,
            rule_set=self.rule_set,
        )
        self.done = True
        self._finish_progress("Import complete")

    def _fail(self, exc: BaseException) -> None:
        self.error = exc
        self.done = True
        show_import_error(self.context, exc)
        self._finish_progress("Import failed")

    def on_timer(self) -> str:
        """Drain worker events on the main thread; returns running/done/error/cancelled."""
        if self.cancelled:
            return "cancelled"
        self.timer_ticks += 1
        self.timer_handler_calls += 1
        _IMPORT_PROGRESS["timer_ticks"] = self.timer_ticks
        if self.done:
            return "error" if self.error is not None else "done"
        if self.bootstrap_thread is not None:
            if not self.bootstrap_state.get("done"):
                _redraw_all()
                return "running"
            self.bootstrap_thread = None
            bootstrap_error = self.bootstrap_state.get("error")
            if bootstrap_error is not None:
                self._fail(bootstrap_error)
                return "error"
            worker_python = str(self.bootstrap_state.get("python") or "") or None
            try:
                self._start_process(worker_python)
            except BaseException as exc:  # noqa: BLE001
                self._fail(exc)
                return "error"
        process = self.process
        if process is None:
            return "running" if not self.done else "done"
        for _ in range(64):
            event = process.poll_event(timeout=0.0)
            if event is None:
                break
            if event.get("event") == "__eof__":
                if self.done:
                    break
                try:
                    process.process.wait(timeout=2)
                except Exception:  # noqa: BLE001
                    pass
                self._fail(process.classify_eof())
                return "error"
            if event.get("event") == "progress":
                self._handle_progress_event(event)
                continue
            if "ok" in event or "error" in event:
                if not event.get("ok"):
                    error_info = event.get("error") or {}
                    error = import_client.WorkerError(
                        str(error_info.get("message") or event.get("message") or "Import failed"),
                        code=import_client.response_error_code(event),
                        response=event,
                        command=process.command,
                        stderr_tail=process.stderr_tail(),
                    )
                    self._fail(error)
                    return "error"
                try:
                    process.watchdog.stop()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    self._complete(event)
                except BaseException as exc:  # noqa: BLE001
                    self._fail(exc)
                    return "error"
                return "done"
        if process.process.poll() is not None and process.events.empty() and not self.done:
            self._fail(process.classify_eof())
            return "error"
        _redraw_all()
        return "running"

    def cancel(self) -> int | None:
        """Kill the worker process tree, remove the partial output dir and restore UI."""
        pid: int | None = None
        self.cancelled = True
        self.done = True
        process = self.process
        if process is not None:
            pid = process.pid
            try:
                process.cancel()
            except Exception:  # noqa: BLE001
                pass
        self.process = None
        try:
            if self._created_output_dir and self.output_dir.exists():
                shutil.rmtree(self.output_dir, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass
        _IMPORT_PROGRESS.update(
            active=False, fraction=0.0, stage="cancelled", message="Import cancelled"
        )
        try:
            wm = getattr(self.context, "window_manager", None) or bpy.context.window_manager
            if wm is not None:
                wm.progress_end()
        except Exception:  # noqa: BLE001
            pass
        _redraw_all()
        return pid

    def handle_escape(self, event: Any) -> bool:
        if getattr(event, "type", "") == "ESC" and getattr(event, "value", "PRESS") == "PRESS":
            self.cancel()
            return True
        return False


def _quality_items():
    return [
        ("draft", "Draft", "Fastest preview mesh"),
        ("standard", "Standard", "Balanced quality (default)"),
        ("high", "High", "Finer tessellation for close-ups"),
        ("ultra", "Ultra", "Very fine tessellation; larger files"),
    ]


def _rule_set_choices() -> list[str]:
    """Names of the Finish Rule sets offered in the import dialog (Default first)."""
    try:
        from . import finish_rules

        names = finish_rules.rule_set_names()
    except Exception:  # noqa: BLE001
        names = []
    if "Default" not in names:
        names = ["Default"] + list(names)
    return names


def _rule_set_items(self, context):
    names = _rule_set_choices()
    return [
        (f"RULESET_{index}", name, f"Apply the {name} Finish Rule set")
        for index, name in enumerate(names)
    ]


def _rule_set_name(identifier: str) -> str:
    """Map an import dialog rule-set identifier back to the rule set name."""
    names = _rule_set_choices()
    text = str(identifier or "")
    if text.startswith("RULESET_"):
        try:
            index = int(text.split("_", 1)[1])
        except ValueError:
            index = 0
        if 0 <= index < len(names):
            return names[index]
    if text in names:
        return text
    return names[0] if names else "Default"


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
    # SKIP_SAVE so the button never reuses the file from an earlier run; drag and drop sets it.
    filepath: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="File Path",
        description="STEP or IGES file to import",
        subtype="FILE_PATH",
        options={"SKIP_SAVE"},
    )
    quality: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Quality Preset",
        description="Tessellation quality preset",
        items=_quality_items(),
        default="standard",
        options={"HIDDEN"},
    )
    quality_level: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Quality",
        description="Draft, Standard, High or Ultra tessellation quality",
        default=1,
        min=0,
        max=3,
    )
    advanced: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Advanced",
        description="Show manual linear and angular deflection overrides",
        default=False,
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
    apply_finish_rules: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Apply Finish Rules",
        description="Assign finishes to the imported parts with the chosen Finish Rule set",
        default=True,
    )
    rule_set: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Rule Set",
        description="Finish Rule set applied to the imported parts",
        items=_rule_set_items,
        default=0,
    )

    def draw(self, context):
        layout = self.layout
        if self.filepath:
            layout.label(text=f"File: {Path(self.filepath).name}", icon="FILE")
        level = max(0, min(3, int(self.quality_level)))
        col = layout.column(align=True)
        col.label(text=f"Quality: {QUALITY_LABELS[level]}")
        col.prop(self, "quality_level", text="", slider=True)
        row = col.row(align=True)
        for label in QUALITY_LABELS:
            row.label(text=label)
        rules_row = layout.row(align=True)
        rules_row.prop(self, "apply_finish_rules", text="Apply Finish Rules")
        rules_row.enabled = True
        sub = rules_row.row(align=True)
        sub.enabled = bool(self.apply_finish_rules)
        sub.prop(self, "rule_set", text="")
        layout.prop(self, "advanced", icon="PREFERENCES")
        if self.advanced:
            box = layout.box()
            box.prop(self, "linear_mm")
            box.prop(self, "angular_deg")

    def _resolved_quality(self) -> str:
        if str(self.quality) != "standard":
            return str(self.quality)
        return QUALITY_PRESETS[max(0, min(3, int(self.quality_level)))]

    def invoke(self, context, event):
        # The button starts with nothing set; only drag and drop sets filepath explicitly.
        if not self.properties.is_property_set("filepath"):
            self.filepath = ""
        filepath = str(self.filepath or "")
        action = choose_import_action(
            worker_installed=_worker_python_or_none() is not None,
            filepath=filepath,
        )
        if action == IMPORT_ACTION_SETUP:
            return _open_setup_dialog(context, filepath)
        if action == IMPORT_ACTION_FILES:
            context.window_manager.fileselect_add(self)
            return {"RUNNING_MODAL"}
        return context.window_manager.invoke_props_dialog(
            self, width=380, confirm_text="Import"
        )

    def _finish_cleanup(self, context) -> None:
        global _IMPORT_PROGRESS
        try:
            wm = context.window_manager
            timer = getattr(self, "_timer_handle", None)
            if timer is not None:
                wm.event_timer_remove(timer)
        except Exception:  # noqa: BLE001
            pass
        self._timer_handle = None
        self._session = None
        _IMPORT_PROGRESS["active"] = False
        _schedule_restore_tooltips()
        try:
            context.window_manager.progress_end()
        except Exception:  # noqa: BLE001
            pass


    def cancel(self, context):
        _schedule_restore_tooltips()
        return {"CANCELLED"}

    def execute(self, context):
        filepath = str(self.filepath or "")
        problem = import_path_problem(filepath)
        if problem is not None:
            code, message = problem
            exc = import_client.WorkerError(
                message, code=code, response={"error": {"message": message}}
            )
            show_import_error(context, exc)
            self.report({"ERROR"}, message)
            _restore_tooltips()
            return {"CANCELLED"}
        quality = self._resolved_quality()
        linear = self.linear_mm if self.linear_mm > 0.0 else None
        angular = self.angular_deg if self.angular_deg > 0.0 else None
        force_modal = os.environ.get("PLINTH_FORCE_MODAL", "").strip() not in ("", "0", "false")
        if bpy.app.background and not force_modal:
            try:
                response = import_cad_into_scene(
                    context,
                    filepath,
                    quality=quality,
                    linear_mm=linear,
                    angular_deg=angular,
                    apply_rules=bool(self.apply_finish_rules),
                    rule_set=_rule_set_name(self.rule_set),
                )
            except Exception as exc:  # noqa: BLE001
                show_import_error(context, exc)
                self.report({"ERROR"}, f"CAD import failed: {exc}")
                _restore_tooltips()
                return {"CANCELLED"}
            counts = response.get("counts") or {}
            message = (
                f"Imported {Path(filepath).name}: {counts.get('part_count', 0)} parts, "
                f"{counts.get('empty_count', 0)} assemblies"
            )
            rules_summary = response.get("finish_rules")
            if isinstance(rules_summary, dict):
                from . import finish_rules

                self._rules_line = finish_rules.rule_summary_text(rules_summary)
                message += f"; {self._rules_line}"
            self.report({"INFO"}, message)
            _restore_tooltips()
            return {"FINISHED"}
        try:
            session = ModalImportSession(
                context,
                filepath,
                quality=quality,
                linear_mm=linear,
                angular_deg=angular,
                apply_rules=bool(self.apply_finish_rules),
                rule_set=_rule_set_name(self.rule_set),
            )
        except Exception as exc:  # noqa: BLE001
            show_import_error(context, exc)
            self.report({"ERROR"}, f"CAD import failed: {exc}")
            _restore_tooltips()
            return {"CANCELLED"}
        self._session: Any = session
        self._timer_handle: Any = None
        try:
            window = context.window
            if window is not None:
                self._timer_handle = context.window_manager.event_timer_add(0.1, window=window)
                context.window_manager.modal_handler_add(self)
                return {"RUNNING_MODAL"}
        except Exception:  # noqa: BLE001
            pass

        def _poll() -> float | None:
            status = session.on_timer()
            if status in ("done", "error", "cancelled"):
                self._finish_cleanup(context)
                return None
            return 0.1

        try:
            bpy.app.timers.register(_poll, first_interval=0.1, persistent=True)
        except Exception:  # noqa: BLE001
            pass
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        session = getattr(self, "_session", None)
        if session is None:
            self._finish_cleanup(context)
            return {"CANCELLED"}
        if event.type == "ESC" and event.value == "PRESS":
            session.cancel()
            self._finish_cleanup(context)
            self.report({"WARNING"}, "Import cancelled")
            return {"CANCELLED"}
        if event.type == "TIMER":
            if session.handle_escape(event):
                self._finish_cleanup(context)
                self.report({"WARNING"}, "Import cancelled")
                return {"CANCELLED"}
            status = session.on_timer()
            if status == "done":
                counts = (session.response or {}).get("counts") or {}
                self._finish_cleanup(context)
                self.report(
                    {"INFO"},
                    f"Imported {Path(session.filepath).name}: {counts.get('part_count', 0)} parts, "
                    f"{counts.get('empty_count', 0)} assemblies",
                )
                return {"FINISHED"}
            if status == "error":
                self._finish_cleanup(context)
                self.report({"ERROR"}, f"CAD import failed: {session.error}")
                return {"CANCELLED"}
            if status == "cancelled":
                self._finish_cleanup(context)
                self.report({"WARNING"}, "Import cancelled")
                return {"CANCELLED"}
        return {"RUNNING_MODAL"}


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
    PLINTH_OT_cad_setup,
    PLINTH_OT_cad_setup_retry,
    PLINTH_FH_cad,
    PLINTH_OT_copy_worker_error,
    PLINTH_OT_dismiss_worker_error,
)


def _import_menu_callback(self, _context) -> None:
    layout = self.layout
    layout.operator("plinth.import_cad", text=IMPORT_LABEL, icon="IMPORT")


def register_menu() -> None:
    global _IMPORT_MENU_FUNC
    if _IMPORT_MENU_FUNC is not None and draw_hooks.is_attached(
        bpy.types.TOPBAR_MT_file_import, _IMPORT_MENU_FUNC
    ):
        return
    if draw_hooks.append_draw(bpy.types.TOPBAR_MT_file_import, _import_menu_callback):
        _IMPORT_MENU_FUNC = _import_menu_callback


def unregister_menu() -> None:
    global _IMPORT_MENU_FUNC
    func = _IMPORT_MENU_FUNC
    _IMPORT_MENU_FUNC = None
    if func is not None:
        draw_hooks.remove_draw(bpy.types.TOPBAR_MT_file_import, func)


def import_menu_labels() -> tuple[str, ...]:
    return (IMPORT_LABEL,)











# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Two-way .blend compatibility: save/load hooks, metadata guard and external file checks."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import bpy

from ..core import compat as compat_core
from ..core import migrations
from ..core import studio as studio_core
from ..importers import cache as cache_core
from . import ground_view, plinth_props


def brep_cache_available(obj) -> bool:
    """Whether an object's B-rep cache is present; never raises."""
    return cache_core.brep_cache_available(obj)

ASSET_LAYOUT = Path(__file__).resolve().parents[1] / "assets" / "factory_layout.blend"

_ID_COLLECTIONS = (
    "actions",
    "armatures",
    "brushes",
    "cache_files",
    "cameras",
    "collections",
    "curves",
    "fonts",
    "grease_pencils",
    "images",
    "lattices",
    "lights",
    "lightprobes",
    "linestyles",
    "masks",
    "materials",
    "meshes",
    "movieclips",
    "node_groups",
    "objects",
    "paint_curves",
    "palettes",
    "particles",
    "pointclouds",
    "scenes",
    "sounds",
    "speakers",
    "texts",
    "textures",
    "volumes",
    "window_managers",
    "workspaces",
    "worlds",
)

_LAST_MISSING_EXTERNALS: list[str] = []
ACTIVE_WARNINGS: list[str] = []
_POPUP_TIMER_PENDING = False


def active_warnings() -> list[str]:
    """Return a copy of the active file warnings for the current file."""
    return list(ACTIVE_WARNINGS)


def get_warnings() -> list[str]:
    """Alias used by tests and UI probes for :func:`active_warnings`."""
    return active_warnings()


def clear_warnings() -> None:
    """Clear the active warning list (a new file load starts a fresh list)."""
    ACTIVE_WARNINGS.clear()


def add_warning(message: str) -> None:
    """Record a warning message once (deduplicated) and refresh Studio UI if possible."""
    text = str(message or "").strip()
    if not text or text in ACTIVE_WARNINGS:
        return
    ACTIVE_WARNINGS.append(text)
    try:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


def _iter_id_blocks():
    seen: set[int] = set()
    for attr in _ID_COLLECTIONS:
        collection = getattr(bpy.data, attr, None)
        if collection is None:
            continue
        try:
            blocks = list(collection)
        except Exception:  # noqa: BLE001
            continue
        for block in blocks:
            if block is None or id(block) in seen:
                continue
            seen.add(id(block))
            yield block


def python_driver_report() -> list[dict[str, str]]:
    """Return every Python (``SCRIPTED``) driver found on any ID in the current file."""
    report: list[dict[str, str]] = []
    seen_anim: set[int] = set()
    for block in _iter_id_blocks():
        block_name = str(getattr(block, "name", "?"))
        block_type = str(getattr(block, "id_type", type(block).__name__))
        owners: list[tuple[Any, str, str]] = [(block, block_name, block_type)]
        node_tree = getattr(block, "node_tree", None)
        if node_tree is not None:
            owners.append((node_tree, f"{block_name}.node_tree", "NodeTree"))
        shape_keys = getattr(block, "shape_keys", None)
        if shape_keys is not None:
            owners.append((shape_keys, f"{block_name}.shape_keys", "ShapeKey"))
        for owner, label, kind in owners:
            anim = getattr(owner, "animation_data", None)
            if anim is None or id(anim) in seen_anim:
                continue
            seen_anim.add(id(anim))
            try:
                fcurves = list(anim.drivers)
            except Exception:  # noqa: BLE001
                continue
            for fcurve in fcurves:
                try:
                    driver = fcurve.driver
                except Exception:  # noqa: BLE001
                    continue
                if driver is None:
                    continue
                driver_type = str(getattr(driver, "type", ""))
                expression = str(getattr(driver, "expression", "") or "")
                is_simple = bool(getattr(driver, "is_simple_expression", False))
                if compat_core.is_python_driver(driver_type, expression, is_simple):
                    report.append(
                        {
                            "id": label,
                            "id_type": kind,
                            "data_path": str(getattr(fcurve, "data_path", "")),
                            "expression": expression,
                        }
                    )
    return report


def verify_no_python_drivers() -> None:
    """Raise when the current file contains a Python driver that is not a simple expression."""
    offenders = python_driver_report()
    if offenders:
        raise RuntimeError(compat_core.python_driver_message(offenders))


def report_python_drivers() -> list[dict[str, str]]:
    """Flag Python drivers without changing any data, print and record the warning."""
    try:
        offenders = python_driver_report()
    except Exception:  # noqa: BLE001
        offenders = []
    if offenders:
        message = compat_core.python_driver_warning(offenders)
        print(message, flush=True)
        add_warning(message)
    return offenders


def ensure_layout_workspace() -> bool:
    """Ensure the file has a standard ``Layout`` workspace copied from factory settings."""
    if bpy.data.workspaces.get("Layout") is not None:
        return False
    if not ASSET_LAYOUT.is_file():
        return False
    try:
        with bpy.data.libraries.load(str(ASSET_LAYOUT), link=False) as (data_from, data_to):
            available = list(data_from.workspaces)
            if "Layout" not in available:
                return False
            data_to.workspaces = ["Layout"]
    except Exception:  # noqa: BLE001
        return False
    return bpy.data.workspaces.get("Layout") is not None


def _brep_cache_paths() -> list[str]:
    paths: list[str] = []
    owners: list[Any] = []
    for attr in ("scenes", "objects", "meshes"):
        try:
            owners.extend(list(getattr(bpy.data, attr, []) or []))
        except Exception:  # noqa: BLE001
            pass
    for owner in owners:
        try:
            if plinth_props.stored_plinth_group(owner) is not None:
                group = getattr(owner, "plinth", None)
                if group is not None:
                    value = str(getattr(group, "brep_cache", "") or "")
                    if value:
                        paths.append(value)
        except Exception:  # noqa: BLE001
            pass
        try:
            for key, value in owner.items():
                if "brep_cache" in str(key).lower() and isinstance(value, str) and value:
                    paths.append(value)
        except Exception:  # noqa: BLE001
            pass
    return paths


def missing_externals() -> list[str]:
    """Return unique missing external file paths referenced by images or B-rep caches."""
    pairs: list[tuple[str, bool]] = []
    try:
        images = list(bpy.data.images)
    except Exception:  # noqa: BLE001
        images = []
    for image in images:
        try:
            if image.source != "FILE" or image.packed_file is not None:
                continue
            path = str(image.filepath or "")
            if not path:
                continue
            pairs.append((path, os.path.isfile(bpy.path.abspath(path))))
        except Exception:  # noqa: BLE001
            pass
    for path in _brep_cache_paths():
        try:
            pairs.append((path, os.path.isfile(bpy.path.abspath(path))))
        except Exception:  # noqa: BLE001
            pass
    return compat_core.missing_external_paths(pairs)


def last_missing_externals() -> list[str]:
    """Return the missing external paths found by the most recent load."""
    return list(_LAST_MISSING_EXTERNALS)


def report_missing_externals() -> list[str]:
    """Scan for missing externals, print one warning line and remember the result."""
    global _LAST_MISSING_EXTERNALS
    try:
        paths = missing_externals()
    except Exception:  # noqa: BLE001
        paths = []
    _LAST_MISSING_EXTERNALS = list(paths)
    if paths:
        message = compat_core.missing_external_message(paths)
        print(message, flush=True)
        add_warning(message)
    return list(paths)


def pack_external_images() -> list[str]:
    """Pack all existing external images/HDRIs into the .blend; return packed filepaths."""
    packed: list[str] = []
    for image in list(bpy.data.images):
        try:
            if image.source != "FILE" or image.packed_file is not None:
                continue
            path = str(image.filepath or "")
            if not path:
                continue
            absolute = bpy.path.abspath(path)
            if not os.path.isfile(absolute):
                continue
            image.pack()
            packed.append(path)
        except Exception:  # noqa: BLE001
            continue
    return packed


def _relative_blend_path(absolute: str, base_dir: str) -> str:
    """Return a Blender ``//`` path relative to ``base_dir``, robust across symlinked temp dirs."""
    try:
        relative = os.path.relpath(os.path.realpath(absolute), os.path.realpath(base_dir))
    except Exception:  # noqa: BLE001
        return ""
    if not relative or relative == ".":
        return ""
    return "//" + relative.replace(os.sep, "/")


def relativize_external_paths(base_dir: str | None = None) -> list[str]:
    """Make existing absolute external image and B-rep cache paths relative to the project."""
    if base_dir is None:
        if not bpy.data.filepath:
            return []
        base_dir = os.path.dirname(bpy.data.filepath)
    changed: list[str] = []
    try:
        images = list(bpy.data.images)
    except Exception:  # noqa: BLE001
        images = []
    for image in images:
        try:
            if image.source != "FILE" or image.packed_file is not None:
                continue
            path = str(image.filepath or "")
            if not path or compat_core.is_relative_blend_path(path):
                continue
            absolute = bpy.path.abspath(path)
            if not os.path.isfile(absolute):
                continue
            relative = _relative_blend_path(absolute, base_dir)
            if relative:
                image.filepath = relative
                changed.append(relative)
        except Exception:  # noqa: BLE001
            pass
    for obj in list(getattr(bpy.data, "objects", []) or []):
        try:
            if plinth_props.stored_plinth_group(obj) is None:
                continue
            group = obj.plinth
            path = str(getattr(group, "brep_cache", "") or "")
            if not path or compat_core.is_relative_blend_path(path):
                continue
            absolute = bpy.path.abspath(path)
            if not os.path.isfile(absolute):
                continue
            relative = _relative_blend_path(absolute, base_dir)
            if relative:
                group.brep_cache = relative
                changed.append(relative)
        except Exception:  # noqa: BLE001
            pass
    return changed


def _handle_scene_schema(scene) -> str:
    version = plinth_props.scene_schema_version(scene)
    has_metadata = plinth_props.scene_has_metadata(scene)
    state = migrations.classify_schema(version, has_metadata=has_metadata)
    if state == migrations.SCHEMA_NEWER:
        plinth_props.set_scene_read_only(scene, True)
        try:
            filepath = bpy.data.filepath
        except Exception:  # noqa: BLE001
            filepath = ""
        message = compat_core.newer_schema_message(
            version, migrations.CURRENT_SCHEMA_VERSION, path=filepath
        )
        print(message, flush=True)
        add_warning(message)
    elif state == migrations.SCHEMA_OLDER:
        plinth_props.set_scene_read_only(scene, False)
        migrated = migrations.migrate_metadata({"schema_version": version})
        plinth_props.set_scene_schema_version(scene, int(migrated["schema_version"]))
        if migrations.normalize_version(version) < migrations.STAGE05C_SCHEMA_VERSION:
            # Stage 05c: replace a Stage 05 cyclorama Ground with the world
            # camera backdrop and three flat Ground planes. Idempotent.
            try:
                from . import lighting_builder

                lighting_builder.migrate_stage05_backdrop(scene)
            except Exception:  # noqa: BLE001 - never block opening a file
                pass
    elif plinth_props.scene_is_read_only(scene):
        plinth_props.set_scene_read_only(scene, False)
    if state != migrations.SCHEMA_NEWER:
        ground_view.upgrade_scene(scene)
    return state


def sync_saved_state(_scene) -> None:
    """Hook for later stages: make saved state equal the active Shot and Variant.

    Stage 01c has no Shots or Variants yet; later stages replace this no-op with native data
    updates (scene camera, applied Finish assignments) so stock Blender needs no load hook.
    """
    return None


def _has_studio_workspace() -> bool:
    try:
        return bpy.data.workspaces.get(studio_core.STUDIO_NAME) is not None
    except Exception:  # noqa: BLE001
        return False


def _draw_warning_popup(menu, _context) -> None:
    """Draw every active file warning with full paths in a popup menu."""
    layout = menu.layout
    warnings = active_warnings()
    if not warnings:
        layout.label(text="No active file warnings")
        return
    column = layout.column(align=True)
    for message in warnings:
        column.label(text=message)


def _stock_warning_popup_timer():
    """Delayed timer callback for the stock-UI warning popup (handlers cannot draw)."""
    global _POPUP_TIMER_PENDING
    _POPUP_TIMER_PENDING = False
    if bpy.app.background:
        return None
    shell = sys.modules.get(f"{__package__}.studio_shell")
    try:
        if shell is not None and shell.is_studio_mode():
            return None
    except Exception:  # noqa: BLE001
        pass
    if not active_warnings():
        return None
    try:
        window_manager = bpy.context.window_manager
        if window_manager is None:
            return None
        window_manager.popup_menu(
            _draw_warning_popup, title="Plinth file warnings", icon="ERROR"
        )
    except Exception:  # noqa: BLE001
        pass
    return None


def _schedule_stock_warning_popup() -> None:
    """Show the same active warning list once in stock Blender after a load."""
    global _POPUP_TIMER_PENDING
    if bpy.app.background or _POPUP_TIMER_PENDING:
        return
    try:
        bpy.app.timers.register(_stock_warning_popup_timer, first_interval=0.5, persistent=True)
        _POPUP_TIMER_PENDING = True
    except Exception:  # noqa: BLE001
        _POPUP_TIMER_PENDING = False


@bpy.app.handlers.persistent
def on_load_post(*_args) -> None:
    """Load hook: migrate/guard metadata, warn about missing externals and Python drivers.

    Ordinary .blends with no Plinth metadata are left untouched here: no scene, object,
    material or metadata changes are made on open.
    """
    clear_warnings()
    try:
        scenes = list(bpy.data.scenes)
    except Exception:  # noqa: BLE001
        scenes = []
    for scene in scenes:
        try:
            _handle_scene_schema(scene)
        except Exception:  # noqa: BLE001
            pass
    report_missing_externals()
    report_python_drivers()
    _schedule_stock_warning_popup()


@bpy.app.handlers.persistent
def on_save_pre(*args) -> None:
    """Save hook: never rewrite ordinary files; add Layout fallback and Plinth metadata.

    Ordinary files: do nothing except adding the Layout fallback when the Studio workspace is
    present. Never write a schema version, rewrite paths or modify drivers in an ordinary file.
    Plinth projects: update schema (unless read-only), sync saved state and relativize external
    paths. Python drivers are always flagged, never removed.
    """
    report_python_drivers()
    if not plinth_props.is_plinth_project():
        if _has_studio_workspace():
            ensure_layout_workspace()
        return
    ensure_layout_workspace()
    for scene in list(bpy.data.scenes):
        try:
            sync_saved_state(scene)
        except Exception:  # noqa: BLE001
            pass
        try:
            if not plinth_props.scene_is_read_only(scene):
                plinth_props.set_scene_schema_version(scene, migrations.CURRENT_SCHEMA_VERSION)
        except Exception:  # noqa: BLE001
            pass
    target_dir: str | None = None
    for argument in args:
        if isinstance(argument, str) and argument.lower().endswith(".blend"):
            target_dir = str(Path(argument).expanduser().resolve().parent)
            break
    try:
        cache_core.migrate_cache_to_saved_blend(target_dir)
    except Exception:  # noqa: BLE001
        pass
    try:
        relativize_external_paths(target_dir)
    except Exception:  # noqa: BLE001
        pass
    from . import lighting_builder

    lighting_builder.use_project_lightmix_dir()


@bpy.app.handlers.persistent
def on_save_post(*_args) -> None:
    """Save hook: move an unsaved import's B-rep cache next to the saved .blend."""
    try:
        cache_core.migrate_cache_to_saved_blend()
    except Exception:  # noqa: BLE001
        pass


def register_hooks() -> None:
    """Install the persistent save_pre/save_post/load_post hooks (idempotent)."""
    try:
        if on_save_pre not in bpy.app.handlers.save_pre:
            bpy.app.handlers.save_pre.append(on_save_pre)
    except Exception:  # noqa: BLE001
        pass
    try:
        if on_save_post not in bpy.app.handlers.save_post:
            bpy.app.handlers.save_post.append(on_save_post)
    except Exception:  # noqa: BLE001
        pass
    try:
        if on_load_post not in bpy.app.handlers.load_post:
            bpy.app.handlers.load_post.append(on_load_post)
    except Exception:  # noqa: BLE001
        pass


def unregister_hooks() -> None:
    """Remove the save_pre/save_post/load_post hooks (idempotent)."""
    for handler, collection in (
        (on_save_pre, bpy.app.handlers.save_pre),
        (on_save_post, bpy.app.handlers.save_post),
        (on_load_post, bpy.app.handlers.load_post),
    ):
        try:
            if handler in collection:
                collection.remove(handler)
        except Exception:  # noqa: BLE001
            pass

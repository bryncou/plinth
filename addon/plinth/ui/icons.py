# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""One place for every icon choice in Plinth (Stage 01b requirement 1).

Every ``icon=`` in the add-on goes through :func:`icon`. The table maps a Plinth concept
(snake_case) to either a Blender 5.2 built-in icon name or a custom icon id prefixed with
``custom:``. Custom icons are loaded from ``assets/icons/`` with ``bpy.utils.previews`` and are
listed in ``docs/DESIGN.md``. This module is pure Python so the unit tests can import it
without Blender.
"""

from __future__ import annotations

CUSTOM_PREFIX = "custom:"

# concept -> Blender built-in icon name, or "custom:<id>" for a Plinth-drawn icon.
ICONS: dict[str, str] = {
    # --- Application, project and escape hatch ---------------------------------------
    "app": "FILE_NEW",
    "wordmark": "custom:wordmark",
    "open_in_blender": "BLENDER",
    "back_to_studio": "HOME",
    "open_studio": "FILE_NEW",
    "open_blend": "FILE_FOLDER",
    "open_blend_label": "FILE",
    "save": "FILE_TICK",
    "save_as": "FILE_TICK",
    "save_package": "FILE_TICK",
    "import": "IMPORT",
    "render": "RENDER_STILL",
    "search": "VIEWZOOM",
    "warning": "ERROR",
    "switch_to_cycles": "ERROR",
    "info": "INFO",
    "none": "NONE",
    # --- Viewport tools ---------------------------------------------------------------
    "select": "RESTRICT_SELECT_OFF",
    "move": "OBJECT_ORIGIN",
    "place_highlight": "LIGHT_SUN",
    "frame_all": "ZOOM_ALL",
    "frame": "HOME",
    "zoom_in": "ZOOM_IN",
    "zoom_out": "ZOOM_OUT",
    "undo": "LOOP_BACK",
    "redo": "LOOP_FORWARDS",
    "toggle_callouts": "HIDE_ON",
    "open_graph": "NODETREE",
    "add_light": "LIGHT",
    "apply_preset": "PRESET",
    # --- Task workspaces --------------------------------------------------------------
    "workspace": "WORKSPACE",
    "workspace_setup": "IMPORT",
    "workspace_finishes": "MATERIAL",
    "workspace_lighting": "LIGHT_SUN",
    "workspace_output": "RENDER_STILL",
    "workspace_graph": "NODETREE",
    "workspace_save_layout": "DUPLICATE",
    "workspace_update_layout": "FILE_REFRESH",
    "toolbar_options": "TOOL_SETTINGS",
    # --- Library rail -----------------------------------------------------------------
    "rail_finishes": "MATERIAL",
    "rail_lighting": "LIGHT_SUN",
    "rail_backdrops": "WORLD",
    "rail_textures": "TEXTURE",
    "rail_scene": "OUTLINER",
    "library": "ASSET_MANAGER",
    # --- Finish families (Blender colour tags) -----------------------------------------
    "family_plastic": "COLORSET_03_VEC",
    "family_metal": "COLORSET_02_VEC",
    "family_paint": "COLORSET_01_VEC",
    "family_glass": "COLORSET_05_VEC",
    "family_wood": "COLORSET_08_VEC",
    "family_fabric": "COLORSET_06_VEC",
    "family_rubber": "COLORSET_04_VEC",
    "family_emissive": "COLORSET_07_VEC",
    "family_other": "COLORSET_09_VEC",
    # --- Inspector / Properties --------------------------------------------------------
    "part": "MESH_CUBE",
    "light": "LIGHT",
    "scene": "SCENE",
    "advanced": "PREFERENCES",
    "finished": "CHECKMARK",
    # --- Finish Rules ------------------------------------------------------------------
    "rule_set_active": "CHECKMARK",
    "rule_set_inactive": "NONE",
    "preset": "PRESET",
    "preset_new": "PRESET_NEW",
    "export": "EXPORT",
    "rule_enabled": "CHECKBOX_HLT",
    "rule_disabled": "CHECKBOX_DEHLT",
    "remove": "X",
    "add": "ADD",
    "apply_rules": "FILE_REFRESH",
    "locked": "LOCKED",
    "unlocked": "UNLOCKED",
    # --- Preferences / worker ----------------------------------------------------------
    "worker": "IMPORT",
    "worker_ready": "CHECKMARK",
    "worker_missing": "ERROR",
    "install_worker": "FILE_REFRESH",
    # --- Overlay buttons (gizmos) ------------------------------------------------------
    "gizmo_undo": "LOOP_BACK",
    "gizmo_redo": "LOOP_FORWARDS",
    "gizmo_zoom_in": "ZOOM_IN",
    "gizmo_zoom_out": "ZOOM_OUT",
    "gizmo_frame_all": "HOME",
}

CUSTOM_ICONS: tuple[str, ...] = ("wordmark",)


def icon(concept: str) -> str:
    """Return the icon name for a Plinth concept (built-in name or ``custom:<id>``)."""
    try:
        return ICONS[concept]
    except KeyError as exc:  # pragma: no cover - programming error
        raise KeyError(f"unknown Plinth icon concept: {concept!r}") from exc


def is_custom(name: str) -> bool:
    """True when ``name`` is one of Plinth's own drawn icons."""
    return name.startswith(CUSTOM_PREFIX)


def custom_id(name: str) -> str:
    """Strip the ``custom:`` prefix from a custom icon name."""
    return name[len(CUSTOM_PREFIX) :] if is_custom(name) else name


def used_names() -> list[str]:
    """Every icon name the add-on can use, sorted and de-duplicated."""
    return sorted(set(ICONS.values()))


def preview_icon(name: str):
    """Return a ``bpy.utils.previews`` icon id for a custom icon, loading it on demand.

    Raises ``KeyError`` for built-in names; callers check :func:`is_custom` first.
    """
    from pathlib import Path

    icon_id = custom_id(name)
    store = _previews()
    if icon_id not in store:
        path = Path(__file__).resolve().parents[1] / "assets" / "icons" / f"{icon_id}.png"
        store.load(icon_id, str(path), "IMAGE")
    return store[icon_id].icon_id


_PREVIEWS = None


def _previews():
    global _PREVIEWS
    if _PREVIEWS is None:
        import bpy.utils.previews

        _PREVIEWS = bpy.utils.previews.new()
    return _PREVIEWS


def unload_previews() -> None:
    """Free the custom icon previews (called on unregister)."""
    global _PREVIEWS
    if _PREVIEWS is not None:
        try:
            import bpy.utils.previews

            bpy.utils.previews.remove(_PREVIEWS)
        except Exception:  # noqa: BLE001
            pass
        _PREVIEWS = None

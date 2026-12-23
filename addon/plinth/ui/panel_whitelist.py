# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Panel whitelist for the Studio Properties editor (layout-spec §2.4, §3 rule 4).

While Studio is active, ``bl_app_override``'s class filter unregisters every Blender panel
that is not in this whitelist (and every stock 3D Viewport sidebar panel), keeping Plinth's
own panels and the native panels listed in the spec. Everything is re-registered on Open in
Blender / Back to Studio teardown.
"""

from __future__ import annotations

# Layout-spec §2.4 table: Blender's own panels kept per Properties context.
WHITELIST: dict[str, tuple[str, ...]] = {
    "object": ("OBJECT_PT_transform", "OBJECT_PT_visibility"),
    "scene": (),
    # Plinth's Material panel shows the slots itself, below the tab buttons.
    "material": (),
    # Plinth's own Lens settings and Stereo panels replace Blender's Lens and Stereoscopy.
    "data": (
        "DATA_PT_camera_dof",
        "DATA_PT_camera_dof_aperture",
        # Under Cycles Blender's own Depth of Field panel is CYCLES_CAMERA_PT_dof
        # (DATA_PT_camera_dof polls false for the CYCLES engine).
        "CYCLES_CAMERA_PT_dof",
        "CYCLES_CAMERA_PT_dof_aperture",
        "DATA_PT_camera",
        "DATA_PT_camera_safe_areas",
    ),
    # Environment tab (G6): Blender's raw World Surface node panel and world Settings are
    # hidden in Studio; the Environment tab shows only the Plinth panels on the real data.
    # They come back on Open in Blender like every other non-whitelisted panel.
    "world": (),
    "render": (
        "CYCLES_RENDER_PT_light_paths",
        "CYCLES_RENDER_PT_light_paths_max_bounces",
        "CYCLES_RENDER_PT_light_paths_clamping",
        "CYCLES_RENDER_PT_light_paths_caustics",
        "CYCLES_RENDER_PT_light_paths_fast_gi",
        # The Sampling panel itself draws nothing: its settings live in these sub-panels.
        "CYCLES_RENDER_PT_sampling",
        "CYCLES_RENDER_PT_sampling_viewport",
        "CYCLES_RENDER_PT_sampling_viewport_denoise",
        "CYCLES_RENDER_PT_sampling_render",
        "CYCLES_RENDER_PT_sampling_render_denoise",
    ),
    # Plinth's Resolution panel replaces Blender's Format panel in Studio; Format comes back
    # on Open in Blender like every other non-whitelisted panel.
    "output": ("RENDER_PT_output",),
}

_WHITELIST_NAMES: frozenset[str] = frozenset(
    name for names in WHITELIST.values() for name in names
)


def is_plinth_class(cls) -> bool:
    """Whether a panel class belongs to Plinth."""
    name = getattr(cls, "__name__", "")
    module = str(getattr(cls, "__module__", "") or "")
    if name.startswith("PLINTH_"):
        return True
    parts = module.split(".")
    return "plinth" in parts


def is_whitelisted(cls) -> bool:
    """Whether a Blender panel class is kept in the Studio Properties editor."""
    return getattr(cls, "__name__", "") in _WHITELIST_NAMES


def _properties_panels() -> list[type]:
    try:
        import bl_app_override
    except Exception:  # noqa: BLE001
        return []
    classes: list[type] = []
    for cls in bl_app_override.class_filter(bpy_panel_type()):
        if getattr(cls, "bl_space_type", "") != "PROPERTIES":
            continue
        if getattr(cls, "bl_region_type", "") != "WINDOW":
            continue
        if is_plinth_class(cls) or is_whitelisted(cls):
            continue
        classes.append(cls)
    return classes


def _viewport_sidebar_panels() -> list[type]:
    try:
        import bl_app_override
    except Exception:  # noqa: BLE001
        return []
    classes: list[type] = []
    for cls in bl_app_override.class_filter(bpy_panel_type()):
        if getattr(cls, "bl_space_type", "") != "VIEW_3D":
            continue
        if getattr(cls, "bl_region_type", "") != "UI":
            continue
        if is_plinth_class(cls):
            continue
        classes.append(cls)
    return classes


def bpy_panel_type():
    import bpy

    return bpy.types.Panel


def _sort_parents_first(classes: list[type]) -> list[type]:
    """Order classes so a child's ``bl_parent_id`` parent is registered before it."""
    remaining = list(classes)
    ordered: list[type] = []
    while remaining:
        remaining_ids = {
            getattr(cls, "bl_idname", cls.__name__) for cls in remaining
        } | {cls.__name__ for cls in remaining}
        ready = [
            cls
            for cls in remaining
            if not getattr(cls, "bl_parent_id", "")
            or getattr(cls, "bl_parent_id", "") not in remaining_ids
        ]
        if not ready:
            ordered.extend(remaining)
            break
        ordered.extend(ready)
        ready_set = set(ready)
        remaining = [cls for cls in remaining if cls not in ready_set]
    return ordered


def ignored_panel_classes() -> list[type]:
    """Registered stock/add-on panel classes to unregister while Studio is active."""
    classes = _properties_panels() + _viewport_sidebar_panels()
    return _sort_parents_first(classes)


def registered_whitelisted_names(classes: list[type] | None = None) -> set[str]:
    """Names of the whitelisted panels currently registered (used by tests/tools)."""
    source = classes if classes is not None else _properties_panels_all()
    return {cls.__name__ for cls in source if is_whitelisted(cls)}


def _properties_panels_all() -> list[type]:
    try:
        import bl_app_override
    except Exception:  # noqa: BLE001
        return []
    return [
        cls
        for cls in bl_app_override.class_filter(bpy_panel_type())
        if getattr(cls, "bl_space_type", "") == "PROPERTIES"
        and getattr(cls, "bl_region_type", "") == "WINDOW"
    ]

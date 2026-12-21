# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment tab: Environments list, Brightness and Blender's World Surface.

Layout-spec §2.4 (Environment tab, ``space.context = "WORLD"``, pinned to ``scene.world``)
and Step C item 4. Reuses the reviewed ``staging/panels/environment/environment.py``
prototype for the Environments list (worlds in this file) with New / Duplicate / Remove,
reviewed fix-up applied: list rows use the built-in World icon instead of an empty grey
thumbnail column.

For Stage 01b only Stage 05's Backdrop strength is exposed, as **Brightness (EV)**. It is
bound to the real ``Backdrop Background`` node input Strength in the world (and the
``plinth_backdrop_ev`` / ``plinth_backdrop_on`` metadata Stage 05 writes), never a
placeholder property. Stage 05b builds the rest of the Environment rig (contrast,
rotation, background modes, ground options). Blender's own ``CYCLES_WORLD_PT_surface``
panel is kept by the Studio whitelist.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import lighting as lighting_core
from . import icons

BACKDROP_NODE = "Backdrop Background"

_SYNCING = False


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def _writable(context: Any) -> bool:
    try:
        from . import plinth_props

        scene = getattr(context, "scene", None)
        return scene is not None and not plinth_props.scene_is_read_only(scene)
    except Exception:  # noqa: BLE001
        return True


# ---------------------------------------------------------------------------
# Real Stage 05 backdrop data helpers


def backdrop_node(world: Any) -> Any:
    """Return the Stage 05 ``Backdrop Background`` node of ``world`` (or None)."""
    if world is None:
        return None
    try:
        tree = world.node_tree
        if tree is None:
            return None
        return tree.nodes.get(BACKDROP_NODE)
    except Exception:  # noqa: BLE001
        return None


def is_backdrop_world(world: Any) -> bool:
    """Whether ``world`` is a Stage 05 Backdrop world (has the Background node)."""
    return backdrop_node(world) is not None


def backdrop_ev(world: Any) -> float | None:
    """Return the real Backdrop strength in EV (``log2(strength)``) or None."""
    node = backdrop_node(world)
    if node is None:
        return None
    try:
        strength = float(node.inputs["Strength"].default_value)
    except Exception:  # noqa: BLE001
        return None
    return lighting_core.backdrop_ev(strength)


def get_brightness(world: Any) -> float:
    """Brightness (EV) for the panel, clamped to the property range."""
    ev = backdrop_ev(world)
    if ev is None:
        return 0.0
    return max(-10.0, min(10.0, float(ev)))


def set_brightness(world: Any, ev: float) -> None:
    """Write Brightness (EV) to the real world Background Strength node."""
    node = backdrop_node(world)
    if node is None:
        return
    value = max(-10.0, min(10.0, float(ev)))
    try:
        node.inputs["Strength"].default_value = lighting_core.backdrop_strength_from_ev(value)
    except Exception:  # noqa: BLE001
        return
    try:
        world[lighting_core.KEY_BACKDROP_EV] = float(value)
        world[lighting_core.KEY_BACKDROP_ON] = True
    except Exception:  # noqa: BLE001
        pass


# --- ``wm.plinth_ui`` property callbacks -----------------------------------


def on_index_changed(self: Any, context: Any) -> None:
    """Selecting an Environments row makes that world ``scene.world``."""
    global _SYNCING
    if _SYNCING:
        return
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is None:
        return
    worlds = list(bpy.data.worlds)
    try:
        index = int(self.environment_index)
    except Exception:  # noqa: BLE001
        return
    if 0 <= index < len(worlds) and scene.world != worlds[index]:
        scene.world = worlds[index]


def sync_index(context: Any) -> None:
    """Mirror ``scene.world`` into the Environments list's active row."""
    global _SYNCING
    if _SYNCING:
        return
    try:
        ui = context.window_manager.plinth_ui
        scene = context.scene
        worlds = list(bpy.data.worlds)
        world = scene.world if scene is not None else None
        index = worlds.index(world) if world in worlds else 0
        if int(ui.environment_index) != index:
            _SYNCING = True
            try:
                ui.environment_index = index
            finally:
                _SYNCING = False
    except Exception:  # noqa: BLE001
        _SYNCING = False


def _get_brightness(self: Any) -> float:
    try:
        world = bpy.context.scene.world
    except Exception:  # noqa: BLE001
        world = None
    return get_brightness(world)


def _set_brightness(self: Any, value: float) -> None:
    try:
        world = bpy.context.scene.world
    except Exception:  # noqa: BLE001
        world = None
    set_brightness(world, float(value))


# ---------------------------------------------------------------------------
# UIList and operators


class PLINTH_UL_environments(bpy.types.UIList):
    """One row per world in ``bpy.data.worlds``; active row mirrors ``scene.world``."""

    bl_idname = "PLINTH_UL_environments"

    def draw_item(
        self,
        context: Any,
        layout: Any,
        data: Any,
        item: Any,
        icon: int,
        active_data: Any,
        active_propname: str,
        index: int,
    ) -> None:
        layout.use_property_decorate = False
        row = layout.row(align=True)
        row.use_property_decorate = False
        row.label(text=item.name, icon=icons.WORLD)


class PLINTH_OT_env_add(bpy.types.Operator):
    """Add a world to the file and make it the active environment."""

    bl_idname = "plinth.env_add"
    bl_label = "New Environment"
    bl_description = "Add a new world and make it the active environment"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and _writable(context)

    def execute(self, context: Any):
        scene = context.scene
        world = bpy.data.worlds.new("Environment")
        scene.world = world
        worlds = list(bpy.data.worlds)
        if world in worlds:
            context.window_manager.plinth_ui.environment_index = worlds.index(world)
        return {"FINISHED"}


class PLINTH_OT_env_duplicate(bpy.types.Operator):
    """Duplicate the active environment world."""

    bl_idname = "plinth.env_duplicate"
    bl_label = "Duplicate Environment"
    bl_description = "Duplicate the active world and make the copy the active environment"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        scene = getattr(context, "scene", None)
        return (
            _studio_poll()
            and _writable(context)
            and scene is not None
            and scene.world is not None
        )

    def execute(self, context: Any):
        scene = context.scene
        source = scene.world
        if source is None:
            self.report({"ERROR"}, "No active environment to duplicate")
            return {"CANCELLED"}
        world = source.copy()
        world.name = f"{source.name} Copy"
        scene.world = world
        worlds = list(bpy.data.worlds)
        if world in worlds:
            context.window_manager.plinth_ui.environment_index = worlds.index(world)
        return {"FINISHED"}


class PLINTH_OT_env_remove(bpy.types.Operator):
    """Remove the active environment world from the file."""

    bl_idname = "plinth.env_remove"
    bl_label = "Remove Environment"
    bl_description = "Remove the active world from the file"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return (
            _studio_poll()
            and _writable(context)
            and len(bpy.data.worlds) > 1
            and getattr(context, "scene", None) is not None
            and context.scene.world is not None
        )

    def execute(self, context: Any):
        scene = context.scene
        world = scene.world
        if world is None:
            return {"CANCELLED"}
        if len(bpy.data.worlds) <= 1:
            self.report({"INFO"}, "Keeping the last environment")
            return {"CANCELLED"}
        bpy.data.worlds.remove(world)
        remaining = list(bpy.data.worlds)
        scene.world = remaining[0] if remaining else None
        context.window_manager.plinth_ui.environment_index = 0
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Panels


class PLINTH_PT_environments(bpy.types.Panel):
    """Environments: the worlds in this file, with New / Duplicate / Remove."""

    bl_idname = "PLINTH_PT_environments"
    bl_label = "Environments"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"
    bl_order = 0

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw_header_preset(self, _context: Any) -> None:
        row = self.layout.row(align=True)
        row.use_property_decorate = False
        row.operator("plinth.env_add", text="", icon=icons.ADD)
        row.operator("plinth.env_duplicate", text="", icon=icons.DUPLICATE)
        row.operator("plinth.env_remove", text="", icon=icons.REMOVE)

    def draw(self, context: Any) -> None:
        layout = self.layout
        ui = context.window_manager.plinth_ui
        sync_index(context)
        if len(bpy.data.worlds) == 0:
            layout.label(text="No environments in this file", icon=icons.INFO)
            return
        row = layout.row()
        row.template_list(
            "PLINTH_UL_environments",
            "",
            bpy.data,
            "worlds",
            ui,
            "environment_index",
            rows=2,
            maxrows=3,
        )


class PLINTH_PT_environment_settings(bpy.types.Panel):
    """Backdrop: Stage 05 backdrop strength as Brightness (EV).

    Labelled "Backdrop" (not "Settings") so it is not confused with Blender's own world
    "Settings" panel (``CYCLES_WORLD_PT_settings``).
    """

    bl_idname = "PLINTH_PT_environment_settings"
    bl_label = "Backdrop"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"
    bl_order = 10

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        world = getattr(context, "world", None) or getattr(context.scene, "world", None)
        if world is None:
            layout.label(text="No environment", icon=icons.INFO)
            return
        if not is_backdrop_world(world):
            layout.label(text="No Stage 05 backdrop in this world", icon=icons.INFO)
            return
        ui = context.window_manager.plinth_ui
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        # Signed EV (Stage 05 presets sit below 0 EV): a plain number field, not a slider.
        col.prop(ui, "environment_brightness")


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_UL_environments,
    PLINTH_OT_env_add,
    PLINTH_OT_env_duplicate,
    PLINTH_OT_env_remove,
    PLINTH_PT_environments,
    PLINTH_PT_environment_settings,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


def unregister() -> None:
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass

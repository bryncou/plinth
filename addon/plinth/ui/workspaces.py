# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Task workspaces, the workspace dropdown and the customisable toolbar strip (Stage 01b).

Requirement 10: the template ships the Blender workspaces "Set up", "Finishes", "Lighting",
"Shots & Output" and "Graph" (plus "Studio" from Stage 01 and the factory "Layout" fallback).
The top-bar dropdown switches between them and wraps Blender's own workspace duplicate
(``bpy.ops.workspace.duplicate``) and rename for "Save layout as..." and "Update this layout".

Requirement 11: the toolbar strip is drawn in the centre viewport's header with Blender's own
operator buttons and icons from ``ui/icons.py``. Each task workspace has its own default set of
buttons and the user's ticks are stored in the add-on preferences (never in the .blend).
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import studio as studio_core
from . import icons


def _addon_id() -> str:
    return (__package__ or "plinth").rsplit(".", 1)[0]


def addon_preferences(context: Any = None) -> Any:
    """Return the Plinth add-on preferences, or ``None`` when they are unavailable."""
    try:
        entry = bpy.context.preferences.addons.get(_addon_id())
        if entry is not None and entry.preferences is not None:
            return entry.preferences
    except Exception:  # noqa: BLE001
        pass
    return None


# Per-workspace focuses (review fix 3): task key -> Library tab and Properties section.
TASK_FOCUS: dict[str, dict[str, str]] = {
    studio_core.STUDIO_TASK: {"library_tab": "Finishes", "properties_section": "selection"},
    "setup": {"library_tab": "Finishes", "properties_section": "selection"},
    "finishes": {"library_tab": "Finishes", "properties_section": "finish"},
    "lighting": {"library_tab": "Lighting", "properties_section": "lights"},
    "shots": {"library_tab": "Finishes", "properties_section": "scene"},
    "graph": {"library_tab": "Finishes", "properties_section": "finish"},
}


def focus_for_task(task: str) -> dict[str, str]:
    """The Library tab and Properties section a task workspace focuses."""
    return dict(TASK_FOCUS.get(task, TASK_FOCUS[studio_core.STUDIO_TASK]))


def apply_task_focus(task: str) -> dict[str, str]:
    """Focus the Library card and the Properties panel for a task workspace."""
    focus = focus_for_task(task)
    try:
        from . import library

        library.focus_tab(focus["library_tab"])
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import properties_panel

        properties_panel.set_focused_section(focus["properties_section"])
    except Exception:  # noqa: BLE001
        pass
    return focus


def _apply_workspace_chrome(workspace: Any, context: Any = None) -> None:
    """Apply viewport settings and the task focus after switching workspace."""
    name = str(getattr(workspace, "name", "") or "")
    task = studio_core.task_for_workspace_name(name)
    if task == studio_core.STUDIO_TASK:
        task = saved_layout_tasks().get(name, studio_core.STUDIO_TASK)
    apply_task_focus(task)
    try:
        from . import studio_shell

        studio_shell.apply_workspace_viewports(workspace, context)
    except Exception:  # noqa: BLE001
        pass


def active_task(context: Any = None) -> str:
    """Return the Plinth task key of the active workspace (``studio`` when not a task)."""
    workspace = getattr(context, "workspace", None) if context is not None else None
    if workspace is None:
        try:
            workspace = bpy.context.window.workspace
        except Exception:  # noqa: BLE001
            workspace = None
    if workspace is None:
        return studio_core.STUDIO_TASK
    name = getattr(workspace, "name", None)
    # No custom properties are stored on workspaces: stock Blender does not keep unknown ID
    # properties on workspaces through an open/save round trip. Built-in workspaces map by
    # name; layouts saved with Save layout as... record their task in the add-on preferences.
    task = studio_core.task_for_workspace_name(name)
    if task != studio_core.STUDIO_TASK:
        return task
    return saved_layout_tasks().get(str(name or ""), studio_core.STUDIO_TASK)


def toolbar_setting(task: str) -> str:
    """The toolbar preference string for a task key (falls back to the task default)."""
    prefs = addon_preferences()
    attribute = f"plinth_toolbar_{task}"
    if prefs is not None and hasattr(prefs, attribute):
        return str(getattr(prefs, attribute))
    return studio_core.default_toolbar_string(task)


def toolbar_tools(task: str) -> list[str]:
    """Tool keys currently ticked for a task key, in display order."""
    return studio_core.toolbar_from_string(toolbar_setting(task))


def set_toolbar_tool(task: str, tool_key: str, enabled: bool | None = None) -> str:
    """Tick or untick a toolbar tool for a task; returns the new preference string."""
    keys = studio_core.toolbar_from_string(toolbar_setting(task))
    if enabled is None:
        enabled = tool_key not in keys
    if enabled and tool_key not in keys and tool_key in studio_core.TOOLBAR_TOOL_KEYS:
        keys.append(tool_key)
    elif not enabled and tool_key in keys:
        keys.remove(tool_key)
    text = studio_core.toolbar_to_string(keys)
    prefs = addon_preferences()
    attribute = f"plinth_toolbar_{task}"
    if prefs is not None and hasattr(prefs, attribute):
        try:
            setattr(prefs, attribute, text)
        except Exception:  # noqa: BLE001
            pass
    return text


def saved_layout_entries() -> dict[str, str]:
    """Saved layouts as ``{name: task}`` from the add-on preference string."""
    prefs = addon_preferences()
    raw = str(getattr(prefs, "plinth_saved_layouts", "")) if prefs is not None else ""
    entries: dict[str, str] = {}
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        name, _sep, task = item.partition("|")
        name = name.strip()
        if name:
            entries[name] = task.strip() or studio_core.STUDIO_TASK
    return entries


def saved_layouts() -> list[str]:
    """Workspace layouts saved with Save layout as... (stored in add-on preferences)."""
    return list(saved_layout_entries())


def saved_layout_tasks() -> dict[str, str]:
    """The task key recorded for each saved layout."""
    return saved_layout_entries()


def _store_saved_layouts(entries: dict[str, str]) -> None:
    prefs = addon_preferences()
    if prefs is not None and hasattr(prefs, "plinth_saved_layouts"):
        try:
            prefs.plinth_saved_layouts = ",".join(
                f"{name}|{task}" for name, task in entries.items()
            )
        except Exception:  # noqa: BLE001
            pass


def active_material(context: Any) -> Any:
    """The active object's finish (material), or the first material of the selection."""
    try:
        view_layer = context.view_layer
    except Exception:  # noqa: BLE001
        view_layer = getattr(bpy.context, "view_layer", None)
    try:
        active = view_layer.objects.active
    except Exception:  # noqa: BLE001
        active = None
    if active is None:
        return None
    material = getattr(active, "active_material", None)
    if material is not None:
        return material
    for item in list(getattr(getattr(active, "data", None), "materials", []) or []):
        if item is not None:
            return item
    return None


def sync_graph_editor(context: Any, workspace: Any = None) -> bool:
    """Point the Graph workspace's Shader Editor at the active part's finish material."""
    material = active_material(context)
    if material is None or getattr(material, "node_tree", None) is None:
        return False
    if workspace is None:
        workspace = bpy.data.workspaces.get("Graph")
    if workspace is None:
        return False
    updated = 0
    for screen in workspace.screens:
        for area in screen.areas:
            if area.type != "NODE_EDITOR":
                continue
            space = next((item for item in area.spaces if item.type == "NODE_EDITOR"), None)
            if space is None:
                continue
            try:
                space.tree_type = "ShaderNodeTree"
                space.shader_type = "OBJECT"
                space.pin = True
                space.node_tree = material.node_tree
                updated += 1
            except Exception:  # noqa: BLE001
                pass
    return updated > 0


# --- Operators -------------------------------------------------------------------------


def _windows(context: Any) -> Any:
    window = getattr(context, "window", None)
    if window is not None:
        return window
    try:
        return context.window_manager.windows[0] if context.window_manager.windows else None
    except Exception:  # noqa: BLE001
        return None


class PLINTH_OT_switch_workspace(bpy.types.Operator):
    """Switch to a Plinth workspace (and focus Graph on the active part's finish)."""

    bl_idname = "plinth.switch_workspace"
    bl_label = "Switch Workspace"
    bl_description = "Switch to this workspace"
    bl_options = {"REGISTER", "UNDO"}

    workspace: bpy.props.StringProperty(name="Workspace", default="")  # type: ignore[valid-type]

    def execute(self, context):
        workspace = bpy.data.workspaces.get(self.workspace)
        if workspace is None:
            self.report({"ERROR"}, f"No workspace named {self.workspace!r}")
            return {"CANCELLED"}
        window = _windows(context)
        if window is None:
            return {"CANCELLED"}
        window.workspace = workspace
        if self.workspace == "Graph":
            sync_graph_editor(context, workspace)
        _apply_workspace_chrome(workspace, context)
        return {"FINISHED"}


def _duplicate_active_workspace(context: Any) -> Any:
    """Duplicate the active workspace with Blender's own operator; returns the copy."""
    window = _windows(context)
    if window is None:
        return None
    before = {workspace.name for workspace in bpy.data.workspaces}
    screen = window.screen
    if screen is None or not screen.areas:
        return None
    area = screen.areas[0]
    region = next((item for item in area.regions if item.type == "WINDOW"), None)
    with bpy.context.temp_override(window=window, screen=screen, area=area, region=region):
        result = bpy.ops.workspace.duplicate()
    if result != {"FINISHED"}:
        return None
    new = [item for item in bpy.data.workspaces if item.name not in before]
    return new[0] if len(new) == 1 else None


class PLINTH_OT_save_workspace_layout(bpy.types.Operator):
    """Save the current layout as a new workspace, wrapping Blender's duplicate and rename."""

    bl_idname = "plinth.save_workspace_layout"
    bl_label = "Save layout as…"
    bl_description = "Duplicate this workspace's layout and name the copy"
    bl_options = {"REGISTER", "UNDO"}

    layout_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Layout name", default="My layout"
    )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=320)

    def execute(self, context):
        name = str(self.layout_name or "").strip()
        if not name:
            self.report({"ERROR"}, "Give the layout a name")
            return {"CANCELLED"}
        task = active_task(context)
        copy = _duplicate_active_workspace(context)
        if copy is None:
            self.report({"ERROR"}, "Could not duplicate the workspace")
            return {"CANCELLED"}
        try:
            copy.name = name
        except Exception:  # noqa: BLE001
            pass
        entries = saved_layout_entries()
        entries[copy.name] = task
        _store_saved_layouts(entries)
        self.report({"INFO"}, f"Saved layout as {copy.name}")
        return {"FINISHED"}


class PLINTH_OT_update_workspace_layout(bpy.types.Operator):
    """Replace a saved layout workspace with the current layout (duplicate + rename)."""

    bl_idname = "plinth.update_workspace_layout"
    bl_label = "Update this layout"
    bl_description = "Overwrite a saved layout with the current layout"
    bl_options = {"REGISTER", "UNDO"}

    layout_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Layout name", default=""
    )

    def execute(self, context):
        target = bpy.data.workspaces.get(self.layout_name)
        if target is None:
            self.report({"ERROR"}, f"No saved layout named {self.layout_name!r}")
            return {"CANCELLED"}
        task = active_task(context)
        copy = _duplicate_active_workspace(context)
        if copy is None:
            self.report({"ERROR"}, "Could not duplicate the workspace")
            return {"CANCELLED"}
        # Blender's Python API cannot delete a workspace, so the previous saved layout is kept
        # under "<name> (previous)" and the new copy takes the saved name.
        try:
            target.name = f"{self.layout_name} (previous)"
        except Exception:  # noqa: BLE001
            pass
        try:
            copy.name = self.layout_name
        except Exception:  # noqa: BLE001
            pass
        entries = saved_layout_entries()
        entries.pop(self.layout_name, None)
        entries[copy.name] = task
        _store_saved_layouts(entries)
        self.report({"INFO"}, f"Updated layout {copy.name}")
        return {"FINISHED"}


class PLINTH_OT_toggle_toolbar_tool(bpy.types.Operator):
    """Tick or untick a task button in the toolbar strip for a workspace."""

    bl_idname = "plinth.toggle_toolbar_tool"
    bl_label = "Toggle Toolbar Button"
    bl_description = "Show or hide this button in the workspace's toolbar strip"
    bl_options = {"REGISTER", "UNDO"}

    workspace_task: bpy.props.StringProperty(default="studio")  # type: ignore[valid-type]
    tool: bpy.props.StringProperty(default="")  # type: ignore[valid-type]

    def execute(self, context):
        if self.tool not in studio_core.TOOLBAR_TOOL_KEYS:
            self.report({"ERROR"}, f"Unknown toolbar tool {self.tool!r}")
            return {"CANCELLED"}
        set_toolbar_tool(self.workspace_task, self.tool)
        tag_redraw()
        return {"FINISHED"}


class PLINTH_OT_open_graph_workspace(bpy.types.Operator):
    """Open the selected finish in the Graph workspace's Shader Editor."""

    bl_idname = "plinth.open_graph_workspace"
    bl_label = "Open graph"
    bl_description = "Switch to the Graph workspace with this finish's node tree"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        workspace = bpy.data.workspaces.get("Graph")
        window = _windows(context)
        if workspace is None or window is None:
            self.report({"ERROR"}, "The Graph workspace is not available")
            return {"CANCELLED"}
        window.workspace = workspace
        sync_graph_editor(context, workspace)
        _apply_workspace_chrome(workspace, context)
        return {"FINISHED"}


def tag_redraw() -> None:
    """Redraw every area so the toolbar strip reflects the new ticks."""
    try:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


# --- Menus -----------------------------------------------------------------------------


def _workspace_item(layout, name: str, current: str) -> None:
    if bpy.data.workspaces.get(name) is None:
        return
    active = name == current
    row = layout.operator(
        PLINTH_OT_switch_workspace.bl_idname,
        text=name,
        icon=icons.icon("rule_set_active" if active else "rule_set_inactive"),
        depress=active,
    )
    row.workspace = name


class PLINTH_MT_workspaces(bpy.types.Menu):
    """Top-bar workspace dropdown: the task workspaces plus save/update layout."""

    bl_idname = "PLINTH_MT_workspaces"
    bl_label = "Workspaces"

    def draw(self, context):
        layout = self.layout
        current = getattr(getattr(context, "workspace", None), "name", "")
        _workspace_item(layout, studio_core.STUDIO_NAME, current)
        for name, _task in studio_core.TASK_WORKSPACES:
            _workspace_item(layout, name, current)
        for name in saved_layouts():
            _workspace_item(layout, name, current)
        layout.separator()
        layout.operator(
            PLINTH_OT_save_workspace_layout.bl_idname,
            text="Save layout as…",
            icon=icons.icon("workspace_save_layout"),
        )
        if saved_layouts():
            layout.menu(
                PLINTH_MT_update_layout.bl_idname,
                text="Update this layout",
                icon=icons.icon("workspace_update_layout"),
            )


class PLINTH_MT_update_layout(bpy.types.Menu):
    """Sub-menu listing the saved layouts that Update this layout can overwrite."""

    bl_idname = "PLINTH_MT_update_layout"
    bl_label = "Update this layout"

    def draw(self, context):
        layout = self.layout
        for name in saved_layouts():
            row = layout.operator(
                PLINTH_OT_update_workspace_layout.bl_idname,
                text=name,
                icon=icons.icon("workspace_update_layout"),
            )
            row.layout_name = name


class PLINTH_MT_toolbar(bpy.types.Menu):
    """Menu of the toolbar strip: tick which task buttons show in this workspace."""

    bl_idname = "PLINTH_MT_toolbar"
    bl_label = "Toolbar Buttons"

    def draw(self, context):
        layout = self.layout
        task = active_task(context)
        enabled = set(toolbar_tools(task))
        workspace_name = studio_core.workspace_name_for_task(task) or studio_core.STUDIO_NAME
        layout.label(text=f"{workspace_name} toolbar")
        for tool_key, label, _operator, _concept in studio_core.TOOLBAR_TOOLS:
            ticked = tool_key in enabled
            row = layout.operator(
                PLINTH_OT_toggle_toolbar_tool.bl_idname,
                text=label,
                icon=icons.icon("rule_set_active" if ticked else "rule_set_inactive"),
                depress=ticked,
            )
            row.workspace_task = task
            row.tool = tool_key


# --- Toolbar strip drawing -------------------------------------------------------------


def draw_toolbar(context: Any, layout: Any) -> bool:
    """Draw the toolbar strip for the centre viewport of a Plinth task workspace.

    Returns ``True`` when it drew (the header then draws nothing else), ``False`` otherwise.
    """
    area = getattr(context, "area", None)
    if area is None or area.type != "VIEW_3D":
        return False
    screen = getattr(context, "screen", None)
    from . import studio_draw

    try:
        role = studio_draw.area_role(screen, area)
    except Exception:  # noqa: BLE001
        return False
    if role != studio_core.ROLE_CENTER:
        return False
    task = active_task(context)
    if task == studio_core.STUDIO_TASK:
        return False
    row = layout.row(align=True)
    for tool_key in toolbar_tools(task):
        tool = studio_core.toolbar_tool(tool_key)
        if tool is None:
            continue
        _key, label, operator_id, concept = tool
        row.operator(operator_id, text=label, icon=icons.icon(concept))
    row.menu(PLINTH_MT_toolbar.bl_idname, text="", icon=icons.icon("toolbar_options"))
    return True


workspaces_classes: tuple[type[Any], ...] = (
    PLINTH_OT_switch_workspace,
    PLINTH_OT_save_workspace_layout,
    PLINTH_OT_update_workspace_layout,
    PLINTH_OT_toggle_toolbar_tool,
    PLINTH_OT_open_graph_workspace,
    PLINTH_MT_workspaces,
    PLINTH_MT_update_layout,
    PLINTH_MT_toolbar,
)

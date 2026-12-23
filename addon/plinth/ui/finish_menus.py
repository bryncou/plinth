# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Finish right-click menu entries for the Outliner and the 3D Viewport.

Layout-spec §2.3 (Step C item 2): append to ``OUTLINER_MT_object`` and
``VIEW3D_MT_object_context_menu``:

* **Edit Material** — ``plinth.part_edit_finish`` (opens the Material tab)
* **Link finish** — ``plinth.part_finish_link`` (Stage 01b Material tab)
* **Unlink finish** — ``plinth.part_finish_unlink`` (single-user copy)
* **Select parts with this finish** — ``plinth.select_parts_with_finish`` (new operator)
* **Apply finish to all with the same finish** — ``plinth.apply_finish_to_same``: reuses the
  Stage 04 drop plan (``plinth.core.drops.plan_drop`` ``linked`` mode through
  :func:`plinth.ui.drops.perform_drop`) so every part sharing the active finish gets the
  active part's finish; nothing new is reimplemented
* **Save finish to library…** — ``plinth.library_save_finish`` (Stage 03/04)

The menus are appended only while Studio is active and removed on leave / unregister
(:func:`attach`, :func:`detach`, driven by ``studio_shell``).
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import drops as drops_core
from . import draw_hooks, finish_inspector, icons, library
from . import drops as drops_ui

MENU_OWNERS = ("OUTLINER_MT_object", "VIEW3D_MT_object_context_menu")

# (operator idname, label) in the order the spec lists them.
MENU_ENTRIES: tuple[tuple[str, str], ...] = (
    ("plinth.part_edit_finish", "Edit Material"),
    ("plinth.part_finish_link", "Link finish"),
    ("plinth.part_finish_unlink", "Unlink finish"),
    ("plinth.select_parts_with_finish", "Select parts with this finish"),
    ("plinth.apply_finish_to_same", "Apply finish to all with the same finish"),
    ("plinth.library_save_finish", "Save finish to library\u2026"),
)

_MENU_ICONS = {
    "plinth.part_edit_finish": icons.EDIT,
    "plinth.part_finish_link": icons.LINKED,
    "plinth.part_finish_unlink": icons.UNLINK,
    "plinth.select_parts_with_finish": icons.PART,
    "plinth.apply_finish_to_same": icons.APPLY,
    "plinth.library_save_finish": icons.SAVE_TO_LIBRARY,
}


def menu_labels() -> tuple[str, ...]:
    """Return the labels of the finish right-click entries (used by tests)."""
    return tuple(label for _idname, label in MENU_ENTRIES)


def _studio_active() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def _active_mesh(context: Any) -> Any:
    try:
        obj = context.view_layer.objects.active
    except Exception:  # noqa: BLE001
        return None
    if obj is None or getattr(obj, "type", "") != "MESH":
        return None
    return obj


def _material_slot(obj: Any, material: Any) -> int:
    try:
        slots = list(obj.material_slots)
    except Exception:  # noqa: BLE001
        return -1
    index = finish_inspector.material_slot_index(obj)
    if 0 <= index < len(slots) and slots[index].material == material:
        return index
    for position, slot in enumerate(slots):
        if slot.material == material:
            return position
    return -1


class PLINTH_OT_select_parts_with_finish(bpy.types.Operator):
    """Select every part that uses the active part's finish."""

    bl_idname = "plinth.select_parts_with_finish"
    bl_label = "Select Parts with This Finish"
    bl_description = "Select every part in this scene that uses the same finish as the active part"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _active_mesh(context) is not None and (
            finish_inspector.active_material(context) is not None
        )

    def execute(self, context: Any):
        active = _active_mesh(context)
        material = finish_inspector.active_material(context)
        if active is None or material is None:
            return {"CANCELLED"}
        key = library.material_identity(material)
        selected = 0
        try:
            objects = list(context.scene.objects)
        except Exception:  # noqa: BLE001
            objects = []
        for obj in objects:
            if getattr(obj, "type", "") != "MESH":
                continue
            matches = any(
                slot.material is not None and library.material_identity(slot.material) == key
                for slot in getattr(obj, "material_slots", ())
            )
            try:
                obj.select_set(matches)
            except Exception:  # noqa: BLE001 - object not in this view layer
                continue
            if matches:
                selected += 1
        try:
            context.view_layer.objects.active = active
        except Exception:  # noqa: BLE001
            pass
        if not selected:
            self.report({"INFO"}, "No parts use this finish")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Selected {selected} part{'s' if selected != 1 else ''}")
        return {"FINISHED"}


class PLINTH_OT_apply_finish_to_same(bpy.types.Operator):
    """Apply the active part's finish to every part that has the same finish."""

    bl_idname = "plinth.apply_finish_to_same"
    bl_label = "Apply Finish to All with the Same Finish"
    bl_description = (
        "Use the active part's finish on every part that has the same finish (all parts "
        "sharing it)"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _active_mesh(context) is not None and (
            finish_inspector.active_material(context) is not None
        )

    def execute(self, context: Any):
        active = _active_mesh(context)
        material = finish_inspector.active_material(context)
        if active is None or material is None:
            return {"CANCELLED"}
        slot = _material_slot(active, material)
        if slot < 0:
            self.report({"INFO"}, "The active part has no finish in that slot")
            return {"CANCELLED"}
        source = library.source_from_material(material)
        try:
            summary = drops_ui.perform_drop(
                context,
                source,
                drops_core.MODE_LINKED,
                object_name=str(active.name),
                slot=int(slot),
                action="Applied finish",
            )
        except drops_core.DropError as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, str(summary.get("toast", "Applied finish")))
        return {"FINISHED"}


finish_menu_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_select_parts_with_finish,
    PLINTH_OT_apply_finish_to_same,
)


def draw_finish_menu(self: Any, context: Any) -> None:
    """Append the Plinth finish entries to an object context menu (Studio only)."""
    if not _studio_active():
        return
    layout = self.layout
    layout.separator()
    for idname, label in MENU_ENTRIES:
        layout.operator(idname, text=label, icon=_MENU_ICONS.get(idname, "NONE"))


def _menu_types() -> list[type[Any]]:
    owners: list[type[Any]] = []
    for name in MENU_OWNERS:
        owner = getattr(bpy.types, name, None)
        if owner is not None:
            owners.append(owner)
    return owners


def is_attached() -> bool:
    """Whether the finish menu callback is attached to every target menu."""
    owners = _menu_types()
    if not owners:
        return False
    return all(draw_hooks.is_attached(owner, draw_finish_menu) for owner in owners)


def attach() -> bool:
    """Append the finish entries to the Outliner and viewport object menus once."""
    attached = False
    for owner in _menu_types():
        if draw_hooks.append_draw(owner, draw_finish_menu):
            attached = True
    return attached


def detach() -> bool:
    """Remove the finish entries from the Outliner and viewport object menus (idempotent)."""
    removed = False
    for owner in _menu_types():
        if draw_hooks.remove_draw(owner, draw_finish_menu):
            removed = True
    return removed

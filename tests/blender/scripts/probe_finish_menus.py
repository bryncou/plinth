# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the Step C item 2 finish right-click menu entries.

Run as: blender -b --factory-startup --python probe_finish_menus.py -- <extension module>
Asserts the five entries are appended to ``OUTLINER_MT_object`` and
``VIEW3D_MT_object_context_menu`` while Studio is active, that they are removed on leaving
Studio and when the add-on unregisters, that each entry maps to a registered operator with
the spec's label, and that the two new operators behave on real parts. Prints
``FINISH_MENUS_OK``.
"""

from __future__ import annotations

import importlib
import sys

import bpy


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


class _FakeLayout:
    def __init__(self) -> None:
        self.separators = 0
        self.operators: list[tuple[str, str, str]] = []

    def separator(self) -> None:
        self.separators += 1

    def operator(self, idname: str, text: str = "", icon: str = "NONE", **_kwargs):
        self.operators.append((idname, text, icon))
        return None


class _FakeMenu:
    def __init__(self) -> None:
        self.layout = _FakeLayout()


def _draw_count(menu_type, func) -> int:
    funcs = getattr(menu_type.draw, "_draw_funcs", None) or []
    return list(funcs).count(func)


def _make_part(name: str, material):
    mesh = bpy.data.meshes.new(f"{name} Mesh")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(material)
    return obj


def _check_operators(finishes) -> None:
    finish_id_key = finishes.KEY_FINISH_ID
    material_a = bpy.data.materials.new("Probe Finish A")
    material_a[finish_id_key] = "probe_finish_id"
    material_b = bpy.data.materials.new("Probe Finish B")
    material_b[finish_id_key] = "other_finish_id"
    material_copy = material_a.copy()
    material_copy.name = "Probe Finish A Copy"
    material_copy[finish_id_key] = "probe_finish_id"
    part_a = _make_part("Probe A", material_a)
    part_copy = _make_part("Probe A Copy", material_copy)
    part_b = _make_part("Probe B", material_b)
    view_layer = bpy.context.view_layer
    for obj in view_layer.objects:
        obj.select_set(False)
    part_a.select_set(True)
    view_layer.objects.active = part_a

    result = bpy.ops.plinth.select_parts_with_finish()
    assert result == {"FINISHED"}, result
    selected = {obj.name for obj in bpy.context.selected_objects}
    assert selected == {"Probe A", "Probe A Copy"}, selected
    assert view_layer.objects.active == part_a

    result = bpy.ops.plinth.apply_finish_to_same()
    assert result == {"FINISHED"}, result
    assert part_a.material_slots[0].material == material_a
    assert part_copy.material_slots[0].material == material_a, part_copy.material_slots[0].material
    assert part_b.material_slots[0].material == material_b, part_b.material_slots[0].material
    print("FINISH_MENU_OPERATORS_OK", sorted(selected))


def main() -> None:
    module_name = _module_arg()
    assert bpy.ops.preferences.addon_enable(module=module_name) == {"FINISHED"}
    finish_menus = importlib.import_module(f"{module_name}.ui.finish_menus")
    draw_hooks = importlib.import_module(f"{module_name}.ui.draw_hooks")
    finishes = importlib.import_module(f"{module_name}.core.finishes")

    expected = [
        ("plinth.part_edit_finish", "Edit Material"),
        ("plinth.part_finish_link", "Link finish"),
        ("plinth.part_finish_unlink", "Unlink finish"),
        ("plinth.select_parts_with_finish", "Select parts with this finish"),
        ("plinth.apply_finish_to_same", "Apply finish to all with the same finish"),
        ("plinth.library_save_finish", "Save finish to library\u2026"),
    ]
    assert list(finish_menus.MENU_ENTRIES) == expected, finish_menus.MENU_ENTRIES
    owners = [getattr(bpy.types, name) for name in finish_menus.MENU_OWNERS]
    assert [owner.__name__ for owner in owners] == [
        "OUTLINER_MT_object",
        "VIEW3D_MT_object_context_menu",
    ]

    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    assert finish_menus.is_attached() is True
    for owner in owners:
        assert _draw_count(owner, finish_menus.draw_finish_menu) == 1, owner
        assert draw_hooks.is_attached(owner, finish_menus.draw_finish_menu)
    menu = _FakeMenu()
    finish_menus.draw_finish_menu(menu, bpy.context)
    assert menu.layout.separators == 1
    assert [(idname, text) for idname, text, _icon in menu.layout.operators] == expected
    for idname, _label in expected:
        group, name = idname.split(".")
        assert hasattr(getattr(bpy.ops, group), name), idname

    _check_operators(finishes)

    # Re-attaching is idempotent: still exactly one draw function per menu.
    finish_menus.attach()
    for owner in owners:
        assert _draw_count(owner, finish_menus.draw_finish_menu) == 1

    # Leaving Studio removes the entries; Back to Studio restores them once.
    assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
    assert finish_menus.is_attached() is False
    for owner in owners:
        assert _draw_count(owner, finish_menus.draw_finish_menu) == 0, owner
    menu = _FakeMenu()
    finish_menus.draw_finish_menu(menu, bpy.context)
    assert menu.layout.operators == [], menu.layout.operators
    assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
    assert finish_menus.is_attached() is True
    for owner in owners:
        assert _draw_count(owner, finish_menus.draw_finish_menu) == 1, owner

    # Unregistering the add-on removes the entries and the two new operators.
    assert bpy.ops.preferences.addon_disable(module=module_name) == {"FINISHED"}
    for owner in owners:
        assert _draw_count(owner, finish_menus.draw_finish_menu) == 0, owner
    assert draw_hooks.is_attached(owners[0], finish_menus.draw_finish_menu) is False
    assert draw_hooks.is_attached(owners[1], finish_menus.draw_finish_menu) is False
    menu = _FakeMenu()
    finish_menus.draw_finish_menu(menu, bpy.context)
    assert menu.layout.operators == [], menu.layout.operators
    assert not hasattr(bpy.types, "PLINTH_OT_select_parts_with_finish")
    assert not hasattr(bpy.types, "PLINTH_OT_apply_finish_to_same")
    print("FINISH_MENUS_OK")


if __name__ == "__main__":
    main()

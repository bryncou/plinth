# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender UI for Plinth: operators, panels and (later) gizmos.

Stage 01 registers the placeholder plus the Studio operators; the template-only Studio shell
classes are registered by ``plinth.ui.studio_shell`` when the app template activates.
"""

from __future__ import annotations

from typing import Any

import bpy

from . import (
    camera_inspector,
    camera_ops,
    drops,
    file_compat,
    file_ops,
    finish_inspector,
    finish_rules,
    image_rig,
    import_ops,
    library,
    lighting_inspector,
    lighting_ops,
    plinth_props,
    preferences,
    rounded_edges,
)
from .studio_ops import studio_operator_classes


class PLINTH_OT_hello(bpy.types.Operator):
    """Placeholder operator proving that registration works."""

    bl_idname = "plinth.hello"
    bl_label = "Hello Plinth"
    bl_description = "Placeholder operator: confirms the Plinth extension is registered"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        self.report({"INFO"}, "Hello from Plinth")
        return {"FINISHED"}


class PLINTH_PT_hello(bpy.types.Panel):
    """Placeholder N-panel proving that a panel registers."""

    bl_label = "Plinth"
    bl_idname = "PLINTH_PT_hello"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Plinth"

    def draw(self, context):
        self.layout.operator(PLINTH_OT_hello.bl_idname)


classes: tuple[type[Any], ...] = (
    PLINTH_OT_hello,
    PLINTH_PT_hello,
    *studio_operator_classes,
    *lighting_ops.lighting_operator_classes,
    *image_rig.image_operator_classes,
    *rounded_edges.rounded_edges_operator_classes,
    *camera_ops.camera_operator_classes,
    *finish_inspector.inspector_operator_classes,
    *finish_rules.finish_rules_operator_classes,
    *drops.drops_operator_classes,
    *library.asset_shelf_classes,
    *file_ops.file_operator_classes,
    *import_ops.import_operator_classes,
    *preferences.preferences_classes,
)


def register() -> None:
    """Register UI classes and file-compat hooks. Idempotent."""
    plinth_props.register()
    finish_rules.register()
    for cls in classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    file_compat.register_hooks()
    file_ops.register_menu()
    import_ops.register_menu()
    library.register_asset_libraries()
    library.invalidate_index()
    drops.register_keymaps()
    lighting_ops.register()
    lighting_inspector.register()
    camera_ops.register()
    camera_inspector.register()


def unregister() -> None:
    """Unregister UI classes and restore stock Blender UI if Studio is active."""
    import sys

    drops.unregister_keymaps()
    library.unregister_asset_libraries()
    library.invalidate_index()
    import_ops.unregister_menu()
    file_ops.unregister_menu()
    file_compat.unregister_hooks()
    camera_inspector.unregister()
    camera_ops.unregister()
    lighting_inspector.unregister()
    lighting_ops.unregister()
    shell = sys.modules.get(f"{__name__}.studio_shell")
    if shell is not None:
        try:
            shell.unregister_template_ui()
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
    finish_rules.unregister()
    plinth_props.unregister()

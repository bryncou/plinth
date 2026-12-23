# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender UI for Plinth: operators, panels and (later) gizmos.

Stage 01 registers the placeholder plus the Studio operators; the template-only Studio shell
classes are registered by ``plinth.ui.studio_shell`` when the app template activates.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..render_queue import runner
from . import (
    asset_browser,
    camera_inspector,
    camera_ops,
    camera_settings,
    camera_tab,
    drop_adapter,
    drops,
    environment_tab,
    favourites,
    file_compat,
    file_ops,
    finish_inspector,
    finish_menus,
    finish_rules,
    finish_textures,
    image_rig,
    image_styles,
    image_tab,
    import_ops,
    library,
    light_settings,
    lighting_inspector,
    lighting_ops,
    lighting_tab,
    material_tab,
    model_sets,
    multi_material,
    plinth_props,
    preferences,
    project_tabs,
    render_tab,
    rounded_edges,
    scene_tab,
    screen_choices,
    screen_contract,
    setups,
    surround,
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


classes: tuple[type[Any], ...] = (
    PLINTH_OT_hello,
    *asset_browser.asset_browser_operator_classes,
    *asset_browser.asset_browser_menu_classes,
    *asset_browser.asset_browser_panel_classes,
    *studio_operator_classes,
    *lighting_ops.lighting_operator_classes,
    *image_rig.image_operator_classes,
    *rounded_edges.rounded_edges_operator_classes,
    *camera_ops.camera_operator_classes,
    *finish_inspector.inspector_operator_classes,
    *finish_menus.finish_menu_operator_classes,
    *finish_rules.finish_rules_operator_classes,
    *drops.drops_operator_classes,
    *library.asset_shelf_classes,
    library.PLINTH_OT_library_message,
    *favourites.favourites_operator_classes,
    *file_ops.file_operator_classes,
    *import_ops.import_operator_classes,
    *preferences.preferences_classes,
    *surround.surround_classes,
)


def register() -> None:
    """Register UI classes and file-compat hooks. Idempotent."""
    plinth_props.register()
    # Blender keeps panels of equal order as registered, and Setups comes first in its tab.
    setups.register()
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
    drop_adapter.register()
    favourites.register()
    lighting_ops.register()
    lighting_inspector.register()
    camera_ops.register()
    camera_inspector.register()
    material_tab.register()
    multi_material.register()
    finish_textures.register()
    camera_settings.register()
    camera_tab.register()
    model_sets.register()
    scene_tab.register()
    rounded_edges.register()
    environment_tab.register()
    light_settings.register()
    lighting_tab.register()
    image_styles.register()
    image_tab.register()
    runner.register()
    render_tab.register()
    screen_choices.register()
    project_tabs.register()
    screen_contract.register()
    from . import studio_shell

    studio_shell.resume_studio_later()


def unregister() -> None:
    """Unregister UI classes and restore stock Blender UI if Studio is active."""
    import sys

    screen_contract.unregister()
    finish_menus.detach()
    drop_adapter.unregister()
    favourites.unregister()
    project_tabs.unregister()
    screen_choices.unregister()
    render_tab.unregister()
    runner.unregister()
    rounded_edges.unregister()
    scene_tab.unregister()
    model_sets.unregister()
    camera_tab.unregister()
    camera_settings.unregister()
    finish_textures.unregister()
    multi_material.unregister()
    material_tab.unregister()
    environment_tab.unregister()
    lighting_tab.unregister()
    light_settings.unregister()
    image_tab.unregister()
    image_styles.unregister()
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
    setups.unregister()
    plinth_props.unregister()

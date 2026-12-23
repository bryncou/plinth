# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless fresh-user probe for the Stage 01 Studio shell.

Run as: blender -b --factory-startup --python probe_studio.py -- <extension module>
Prints STUDIO_PROBE_OK on success; any failed assertion exits non-zero.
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


def _studio_modules(module_name: str):
    installer = importlib.import_module(f"{module_name}.template_installer")
    core = importlib.import_module(f"{module_name}.core.studio")
    defaults = importlib.import_module(f"{module_name}.ui.defaults")
    ops = importlib.import_module(f"{module_name}.ui.studio_ops")
    shell = importlib.import_module(f"{module_name}.ui.studio_shell")
    return installer, core, defaults, ops, shell


def _check_template_installation(module_name: str, installer) -> None:
    destination = installer.installed_template_dir()
    for name in ("__init__.py", "startup.blend", "VERSION"):
        assert (destination / name).is_file(), f"missing installed template file {name}"
    assert installer.installed_version(destination) == installer.bundled_version()
    assert installer.ensure_template_installed() == "unchanged"

    (destination / "VERSION").write_text("0.0.0", encoding="utf-8")
    assert installer.ensure_template_installed() == "updated"
    assert installer.installed_version(destination) == installer.bundled_version()

    (destination / "VERSION").write_text("999.0.0", encoding="utf-8")
    assert installer.ensure_template_installed() == "unchanged"
    assert installer.installed_version(destination) == "999.0.0"
    (destination / "VERSION").write_text("0.0.0", encoding="utf-8")
    assert installer.ensure_template_installed() == "updated"


def _check_studio_layout(core, shell) -> None:
    contract = shell.screen_contract
    window = bpy.context.window_manager.windows[0]
    screen = window.screen
    assert screen.name == core.STUDIO_NAME
    assert window.workspace.name == core.STUDIO_NAME
    workspace_names = {ws.name for ws in bpy.data.workspaces}
    assert workspace_names == {core.STUDIO_NAME, "Layout"}, workspace_names
    screen_names = {sc.name for sc in bpy.data.screens}
    assert {core.STUDIO_NAME, "Layout"} <= screen_names, screen_names
    layout_workspace = bpy.data.workspaces.get("Layout")
    assert layout_workspace is not None
    layout_areas = [
        area.type for layout_screen in layout_workspace.screens for area in layout_screen.areas
    ]
    assert "VIEW_3D" in layout_areas
    assert [area.type for area in bpy.data.screens["Layout"].areas][3] == "VIEW_3D"
    assert screen.show_fullscreen is False
    assert screen.show_statusbar is False
    areas = list(screen.areas)
    assert len(areas) == 4
    roles = [contract.area_role(screen, area) for area in areas]
    assert sorted(role for role in roles if role) == sorted(
        [
            contract.ROLE_LIBRARY,
            contract.ROLE_CENTRE,
            contract.ROLE_SCENE,
            contract.ROLE_PROJECT,
        ]
    ), roles
    assert sum(1 for area in areas if area.type == "VIEW_3D") == 1
    assert sum(1 for area in areas if area.ui_type == "ASSETS") == 1
    assert all(area.type != "DOPESHEET_EDITOR" for area in areas)
    centre = next(area for area in areas if area.type == "VIEW_3D")
    library = contract.library_area(screen)
    assert library is not None and library.ui_type == "ASSETS"
    assert library.type == "FILE_BROWSER"
    library_space = library.spaces.active
    assert library_space.browse_mode == "ASSETS"
    assert library_space.show_region_header is True
    # KeyShot gap G4: the catalog tree is shown so asset families are browsable.
    assert library_space.show_region_toolbar is True
    assert library_space.show_region_ui is False
    assert library_space.show_region_tool_props is False
    for area in areas:
        assert area.ui_type == contract.expected_area_type(contract.area_role(screen, area))
        visibility = contract.region_visibility(area)
        expected = contract.AREA_TABLE[contract.area_role(screen, area)]["regions"]
        for region_type, visible in visibility.items():
            if region_type in expected:
                assert visible is bool(expected[region_type]), (area.ui_type, region_type)
    centre_space = centre.spaces.active
    assert centre_space.shading.type == "RENDERED"
    assert centre_space.region_3d.view_perspective == "CAMERA"
    assert centre_space.show_region_header is True
    assert centre_space.show_region_hud is True
    assert centre_space.show_region_tool_header is False
    assert centre_space.show_region_toolbar is False
    assert centre_space.show_region_ui is False
    assert centre_space.show_region_asset_shelf is False
    assert centre_space.overlay.show_overlays is True
    assert centre_space.overlay.show_text is True
    assert centre_space.overlay.show_ortho_grid is False
    assert centre_space.overlay.show_floor is False
    assert centre_space.overlay.show_cursor is False
    assert centre_space.overlay.show_outline_selected is True, "the picked part has no outline"
    assert centre_space.show_gizmo is True

    # Stock header draw methods are replaced while Studio is active; classes stay registered.
    for cls in (
        bpy.types.TOPBAR_HT_upper_bar,
        bpy.types.VIEW3D_HT_header,
        bpy.types.VIEW3D_HT_tool_header,
        bpy.types.STATUSBAR_HT_header,
    ):
        assert hasattr(bpy.types, cls.__name__)
    assert bpy.types.TOPBAR_HT_upper_bar.draw is shell.PLINTH_HT_topbar.draw
    assert bpy.types.VIEW3D_HT_header.draw is shell.PLINTH_HT_view3d_header.draw
    assert bpy.types.VIEW3D_HT_tool_header.draw is shell.PLINTH_HT_view3d_header.draw
    assert bpy.types.STATUSBAR_HT_header.draw is shell.PLINTH_HT_view3d_header.draw
    # Zoom buttons dolly the shot camera: in then out lands back where it started.
    start = 1.0
    nav = sys.modules[shell.__name__.rsplit(".", 1)[0] + ".studio_ops"]
    moved_in = nav.dolly_distance(start, 1.0)
    moved_out = nav.dolly_distance(start - moved_in, -1.0)
    assert 0.0 < moved_in < start
    assert abs(moved_in + moved_out) < 1e-9, (moved_in, moved_out)
    # Blender's own navigation gizmo replaces Plinth's painted buttons (Step D item 3).
    assert not hasattr(shell, "PLINTH_GGT_navigation")
    assert shell._DRAW_HANDLE is None
    assert bpy.context.preferences.view.show_view_name is False
    assert bpy.context.preferences.view.show_object_info is False


def _check_defaults_and_inspector(core, defaults, ops, shell) -> None:
    scene = bpy.context.scene
    view_layer = bpy.context.view_layer
    active = view_layer.objects.active
    assert active is None, f"startup should have no active object, got {active.name}"
    assert not any(obj.select_get() for obj in view_layer.objects), (
        "startup should have no selected objects"
    )
    assert scene.camera is not None and scene.camera.name == "Free Camera", scene.camera
    assert scene.objects["Plinth Ground"].get("plinth_ground"), "Clean white ground missing"
    assert core.inspector_heading(
        active.name if active else None, active.type if active else None
    ) == "Scene"
    expected_device = defaults.detect_cycles_device(bpy.context)
    assert expected_device in {"GPU", "CPU"}
    assert scene.render.engine == "CYCLES"
    assert scene.cycles.device == expected_device
    assert scene.cycles.use_denoising is True
    assert scene.cycles.denoiser == "OPENIMAGEDENOISE"
    assert scene.cycles.use_preview_denoising is True
    assert scene.cycles.preview_denoiser == "OPENIMAGEDENOISE"
    assert scene.cycles.use_adaptive_sampling is True
    assert scene.cycles.use_preview_adaptive_sampling is True
    assert scene.cycles.preview_samples == 1024
    assert scene.view_settings.view_transform == "Khronos PBR Neutral"
    # Clean white's own exposure, as saved in the startup file.
    assert abs(scene.view_settings.exposure + 0.25) < 1.0e-6
    assert scene.unit_settings.system == "METRIC"
    assert scene.unit_settings.scale_length == 1.0
    assert scene.unit_settings.length_unit == "MILLIMETERS"
    # Stage 05c: the sample opens on the Clean white preset's designed backdrop world, and
    # Studio defaults keep its camera-ray backdrop nodes (they once flattened it to the HDRI).
    assert scene.world is not None and scene.world.name == "Backdrop – Clean white"
    assert any(node.type == "LIGHT_PATH" for node in scene.world.node_tree.nodes), [
        node.type for node in scene.world.node_tree.nodes
    ]
    image_path = defaults.backdrop_filepath()
    assert image_path.endswith("studiolights/world/studio.exr")
    assert any(node.type == "TEX_ENVIRONMENT" for node in scene.world.node_tree.nodes)
    assert "Speaker Body" in scene.objects and scene.objects["Speaker Body"].type == "MESH"
    assert "Speaker Driver" in scene.objects
    device_label = defaults.device_label(bpy.context, scene)
    assert expected_device in device_label
    assert core.hud_status_text(0.0, "Apple M5 · GPU") == "EV 0.0  ·  Apple M5 · GPU"

    # Contextual Inspector headings: Scene / Part / Light.
    assert core.inspector_heading(None, None) == "Scene"
    speaker = scene.objects["Speaker Body"]
    assert core.inspector_heading(speaker.name, speaker.type) == "Part: Speaker Body"
    light_data = bpy.data.lights.new("Key Light", "AREA")
    light = bpy.data.objects.new("Key Light", light_data)
    scene.collection.objects.link(light)
    view_layer.objects.active = None
    active = view_layer.objects.active
    assert core.inspector_heading(
        active.name if active else None, active.type if active else None
    ) == "Scene"
    view_layer.objects.active = speaker
    assert core.inspector_heading(
        view_layer.objects.active.name, view_layer.objects.active.type
    ) == "Part: Speaker Body"
    view_layer.objects.active = light
    assert core.inspector_heading(
        view_layer.objects.active.name, view_layer.objects.active.type
    ) == "Light: Key Light"
    view_layer.objects.active = None
    bpy.data.objects.remove(light, do_unlink=True)

    # Keymaps: F frames all, Shift+F the selection, a double-click edits the part's material;
    # Ctrl+Z/S/O remain in stock keymaps.
    assert shell._KEYMAP_ITEMS
    assert any(
        item.type == "F" and item.idname == "plinth.frame_all"
        for item in shell._KEYMAP_ITEMS
    )
    assert any(
        item.type == "F" and item.shift and item.idname == "plinth.frame_selected"
        for item in shell._KEYMAP_ITEMS
    )
    assert any(
        item.type == "LEFTMOUSE"
        and item.value == "DOUBLE_CLICK"
        and item.idname == "plinth.material_edit_at"
        for item in shell._KEYMAP_ITEMS
    )
    # The stock keymap table in background mode is lazy, so verify the operators remain
    # available and that Studio only added its own items to the add-on keyconfig.
    for op_name in ("open_mainfile", "save_mainfile"):
        assert hasattr(bpy.ops.wm, op_name)
    assert hasattr(bpy.ops.ed, "undo")

    # Navigation/defaults operators run headlessly.
    assert bpy.ops.plinth.studio_defaults() == {"FINISHED"}
    assert bpy.ops.plinth.select() == {"FINISHED"}
    assert bpy.ops.plinth.move() == {"FINISHED"}
    assert bpy.ops.plinth.studio_locked() == {"FINISHED"}
    # The sample opens on the Clean white preset, so Place Highlight now waits for a click on
    # the model (placement itself is covered by the Stage 05 lighting probe).
    assert bpy.ops.plinth.place_highlight() == {"CANCELLED"}
    assert bpy.ops.plinth.frame_all() == {"FINISHED"}
    assert bpy.ops.plinth.zoom_in() == {"FINISHED"}
    assert bpy.ops.plinth.zoom_out() == {"FINISHED"}
    view_layer.objects.active = speaker
    speaker.select_set(True)
    assert bpy.ops.plinth.frame_selected() == {"FINISHED"}
    speaker.select_set(False)
    view_layer.objects.active = None
    assert bpy.ops.plinth.frame_selected() == {"CANCELLED"}
    for cls in ops.studio_operator_classes:
        assert "UNDO" in cls.bl_options, f"{cls.__name__} is not undoable"


def _check_disabled_template(installer, shell) -> None:
    """Loading the template with the add-on disabled must leave stock Blender untouched."""
    import contextlib
    import importlib.util
    import io

    template_file = installer.installed_template_dir() / "__init__.py"
    spec = importlib.util.spec_from_file_location("plinth_studio_disabled_probe", template_file)
    assert spec is not None and spec.loader is not None
    template = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(template)

    headers = (
        bpy.types.TOPBAR_HT_upper_bar,
        bpy.types.VIEW3D_HT_header,
        bpy.types.VIEW3D_HT_tool_header,
        bpy.types.STATUSBAR_HT_header,
    )
    before = [cls.draw for cls in headers]
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        template.register()
    combined = out.getvalue() + err.getvalue()
    assert [cls.draw for cls in headers] == before, "disabled template changed stock headers"
    assert "Plinth Studio needs the Plinth extension enabled" in out.getvalue()
    assert "Traceback" not in combined, combined
    assert shell.is_studio_mode() is False
    assert shell.is_override_active() is False
    assert shell._DRAW_HANDLE is None
    assert bpy.context.preferences.view.show_view_name is True
    assert bpy.context.preferences.view.show_object_info is True
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        template.unregister()
    assert "Traceback" not in out.getvalue() + err.getvalue()


def _check_fresh_launch_defaults(core, defaults, shell) -> None:
    """Simulate a normal launch from the installed template startup (filepath is empty)."""
    result = bpy.ops.wm.read_homefile(app_template=core.TEMPLATE_ID, load_ui=True)
    assert result == {"FINISHED"}
    assert bpy.data.filepath == ""
    assert shell.is_template_active() and shell.is_studio_mode()
    assert shell._is_template_startup_file() is True
    scene = bpy.context.scene
    assert scene.render.engine == core.ENGINE
    assert scene.cycles.samples == core.PREVIEW_SAMPLES
    assert scene.view_settings.view_transform == core.VIEW_TRANSFORM
    assert scene.unit_settings.system == core.UNIT_SYSTEM
    assert scene.world is not None and scene.world.name == "Backdrop – Clean white"
    assert scene.world.node_tree.nodes.get("Camera Backdrop Mix") is not None

    # Entering the Studio again with unsaved work picks the device and keeps the rest.
    scene.cycles.device = "CPU"
    scene.cycles.samples = 7
    scene.view_settings.exposure = 1.5
    scene.view_settings.view_transform = "Standard"
    scene.world.node_tree.nodes["Backdrop Rotation"].inputs["Rotation"].default_value[2] = 0.5
    assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
    assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
    assert scene.cycles.device == defaults.detect_cycles_device(bpy.context)
    assert scene.cycles.samples == 7
    assert scene.view_settings.exposure == 1.5
    assert scene.view_settings.view_transform == "Standard"
    rotation = scene.world.node_tree.nodes["Backdrop Rotation"].inputs["Rotation"]
    assert abs(rotation.default_value[2] - 0.5) < 1.0e-6


def _check_mode_cycles(module_name: str, shell) -> None:
    import importlib

    file_ops = importlib.import_module(f"{module_name}.ui.file_ops")
    import_ops = importlib.import_module(f"{module_name}.ui.import_ops")
    studio_shell = importlib.import_module(f"{module_name}.ui.studio_shell")

    def _draw_count(owner, func) -> int:
        funcs = getattr(owner.draw, "_draw_funcs", None) or []
        return list(funcs).count(func)

    def _assert_one_plinth_draw() -> None:
        assert _draw_count(bpy.types.TOPBAR_MT_window, studio_shell._menu_back_to_studio) == 1
        assert _draw_count(bpy.types.TOPBAR_MT_file, file_ops._file_menu_callback) == 1
        assert (
            _draw_count(bpy.types.TOPBAR_MT_file_import, import_ops._import_menu_callback) == 1
        )

    screen = bpy.context.window_manager.windows[0].screen
    _assert_one_plinth_draw()
    for _ in range(3):
        assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
        assert shell.is_studio_mode() is False
        assert shell.is_override_active() is False
        assert shell._DRAW_HANDLE is None
        assert bpy.types.TOPBAR_HT_upper_bar.draw is not shell.PLINTH_HT_topbar.draw
        assert bpy.types.VIEW3D_HT_header.draw is not shell.PLINTH_HT_view3d_header.draw
        assert bpy.types.STATUSBAR_HT_header.draw is not shell.PLINTH_HT_view3d_header.draw
        assert bpy.context.preferences.view.show_view_name is True
        assert bpy.context.preferences.view.show_object_info is True
        assert screen.show_statusbar is True
        _assert_one_plinth_draw()
        assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
        assert shell.is_studio_mode() is True
        assert shell.is_override_active() is True
        assert shell._DRAW_HANDLE is None
        assert bpy.types.TOPBAR_HT_upper_bar.draw is shell.PLINTH_HT_topbar.draw
        assert bpy.types.VIEW3D_HT_header.draw is shell.PLINTH_HT_view3d_header.draw
        assert bpy.types.STATUSBAR_HT_header.draw is shell.PLINTH_HT_view3d_header.draw
        assert bpy.context.preferences.view.show_view_name is False
        assert bpy.context.preferences.view.show_object_info is False
        assert screen.show_statusbar is False
        _assert_one_plinth_draw()

    # Re-registering every menu/draw hook is idempotent: still one Plinth callback each.
    studio_shell._append_stock_menu()
    studio_shell._append_stock_menu()
    file_ops.register_menu()
    file_ops.register_menu()
    import_ops.register_menu()
    import_ops.register_menu()
    _assert_one_plinth_draw()

    # Disabling the add-on restores stock Blender UI and preferences.
    assert bpy.ops.preferences.addon_disable(module=module_name) == {"FINISHED"}
    assert shell.is_studio_mode() is False
    assert shell.is_override_active() is False
    assert shell._DRAW_HANDLE is None
    assert bpy.types.TOPBAR_HT_upper_bar.draw is not shell.PLINTH_HT_topbar.draw
    assert bpy.context.preferences.view.show_view_name is True
    assert bpy.context.preferences.view.show_object_info is True
    assert screen.show_statusbar is True
    assert _draw_count(bpy.types.TOPBAR_MT_window, studio_shell._menu_back_to_studio) == 0
    assert _draw_count(bpy.types.TOPBAR_MT_file, file_ops._file_menu_callback) == 0
    assert (
        _draw_count(bpy.types.TOPBAR_MT_file_import, import_ops._import_menu_callback) == 0
    )


def main() -> None:
    module_name = _module_arg()
    result = bpy.ops.preferences.addon_enable(module=module_name)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not enable {module_name}: {result}")
    installer, core, defaults, ops, shell = _studio_modules(module_name)

    _check_template_installation(module_name, installer)
    for op_id in (
        "open_studio",
        "open_in_blender",
        "back_to_studio",
        "studio_defaults",
        "show_warnings",
        "select",
        "move",
        "studio_locked",
        "frame_all",
        "frame_selected",
        "zoom_in",
        "zoom_out",
        "place_highlight",
    ):
        assert hasattr(bpy.ops.plinth, op_id), f"missing plinth.{op_id}"

    # Open the template from a fresh user folder: it must be an untitled file, never the
    # installed startup.blend path (so Ctrl+S cannot overwrite the template).
    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    assert bpy.context.preferences.app_template == core.TEMPLATE_ID
    assert shell.is_template_active() and shell.is_studio_mode() and shell.is_override_active()
    assert bpy.data.filepath == ""
    assert shell._is_template_startup_file() is True
    _check_studio_layout(core, shell)
    _check_defaults_and_inspector(core, defaults, ops, shell)
    _check_fresh_launch_defaults(core, defaults, shell)
    _check_mode_cycles(module_name, shell)
    _check_disabled_template(installer, shell)
    print("STUDIO_PROBE_OK", flush=True)


if __name__ == "__main__":
    main()

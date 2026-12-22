# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe that walks one real job through the Studio.

Run as: blender -b --factory-startup --python probe_first_job.py -- <extension module> <repo root>

Each step checks what the user would see afterwards, not that an operator exists.
"""

from __future__ import annotations

import importlib
import math
import sys
import tempfile
from pathlib import Path

import bpy

MODULE, REPO = sys.argv[sys.argv.index("--") + 1 :][:2]
SPEAKER = ("Speaker Body", "Speaker Driver", "Speaker Tweeter")
CLAMPS = tuple(f"Clamp {number}" for number in range(1, 5))


def _module(name: str):
    return importlib.import_module(f"{MODULE}.{name}")


def _select(*names: str) -> None:
    scene = bpy.context.scene
    for obj in scene.objects:
        obj.select_set(obj.name in names)
    bpy.context.view_layer.objects.active = scene.objects[names[0]]


def _finish(name: str) -> str:
    return str(bpy.context.scene.objects[name].material_slots[0].material.name)


def _check_import(scene) -> None:
    lighting = _module("ui.lighting_builder")
    speaker_scale = lighting.model_bounds(scene)["scale"]
    result = bpy.ops.plinth.import_cad(
        filepath=str(Path(REPO) / "tests" / "data" / "assembly_colours.step")
    )
    assert result == {"FINISHED"}, result
    assert not [name for name in SPEAKER if name in scene.objects], "sample speaker left behind"

    active = bpy.context.view_layer.objects.active
    assert active is not None and active.type == "MESH", active

    # The lights and ground were sized for the speaker; they must now fit the import.
    scale = lighting.model_bounds(scene)["scale"]
    assert abs(scale / speaker_scale - 1.0) > 0.25, "fixture no longer differs in size"
    for softbox in lighting.softbox_objects(scene):
        assert abs(softbox["plinth_rig_scale"] / scale - 1.0) < 0.25, softbox.name

    # Every corner of the product is inside the camera frame and past the near clip.
    from bpy_extras.object_utils import world_to_camera_view

    bpy.context.view_layer.update()
    for point in lighting.model_bounds(scene)["points"]:
        x, y, depth = world_to_camera_view(scene, scene.camera, _vector(point))
        assert 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0, (x, y)
        assert depth > scene.camera.data.clip_start, depth
    print("FIRST_JOB_IMPORT_OK")


def _vector(point):
    from mathutils import Vector

    return Vector(point)


def _check_repeated_parts(scene) -> None:
    """Four clamps share one mesh; a finish given to one stays on that one."""
    assert len({scene.objects[name].data.name for name in CLAMPS}) == 1
    before = _finish("Clamp 2")
    drop = _module("ui.drop_adapter").native_drop_material(
        bpy.context,
        library_path=str(_module("ui.library").finishes_library_file()),
        material_name="Red Gloss Plastic",
        object_name="Clamp 1",
        slot=0,
    )
    assert drop, drop
    assert _finish("Clamp 1") == "Red Gloss Plastic", _finish("Clamp 1")
    assert [_finish(name) for name in CLAMPS[1:]] == [before] * 3

    _select("Clamp 3")
    assert bpy.ops.plinth.part_finish_unlink() == {"FINISHED"}
    assert _finish("Clamp 3") != before
    assert (_finish("Clamp 2"), _finish("Clamp 4")) == (before, before)
    print("FIRST_JOB_REPEATED_PARTS_OK")


def _mix() -> dict[str, float]:
    _module("ui.lighting_tab").sync_lightmix(bpy.context)
    proxy = bpy.context.window_manager.plinth_ui.lightmix_proxy
    return {item.group: round(float(item.mix_ev), 2) for item in proxy}


def _check_lightmix(scene) -> None:
    image_rig = _module("ui.image_rig")
    scene.plinth_image.saturation = 0.5
    _mix()
    proxy = bpy.context.window_manager.plinth_ui.lightmix_proxy
    first, second = proxy[0].group, proxy[1].group
    proxy[0].mix_ev = 1.0
    proxy[1].mix_ev = 2.0
    mix = _mix()
    assert (mix[first], mix[second]) == (1.0, 2.0), mix
    assert abs(image_rig.image_controls(scene)["saturation"] - 0.5) < 1.0e-6

    _select("Clamp 3")
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    active = bpy.context.view_layer.objects.active
    assert active is not None and active.name == "Clamp 3", "a preset must keep the picked part"
    assert abs(image_rig.image_controls(scene)["saturation"] - 0.5) < 1.0e-6

    writer = scene.compositing_node_group.nodes["LightMix passes"]
    assert not str(writer.directory).startswith("//"), writer.directory
    print("FIRST_JOB_LIGHTMIX_OK")


def _check_image_tab(scene) -> None:
    for name in ("PLINTH_PT_image_look", "PLINTH_PT_image_bloom"):
        panel = getattr(bpy.types, name)
        assert panel.is_registered and panel.poll(bpy.context), name
    image = scene.plinth_image
    controls = _module("ui.image_rig").image_controls
    image.contrast = 0.25
    image.bloom = True
    image.bloom_intensity = 1.5
    values = controls(scene)
    assert (values["contrast"], values["contrast_on"]) == (0.25, 1.0), values
    assert (values["bloom_on"], values["bloom_intensity"]) == (1.0, 1.5), values

    image.shadows = 0.4
    assert scene.view_settings.use_curve_mapping and abs(image.shadows - 0.4) < 1.0e-4
    assert abs(image.midtones) < 1.0e-4
    assert bpy.ops.plinth.curve_shortcut_reset() == {"FINISHED"}
    assert abs(image.shadows) < 1.0e-4

    image.response = "HIGH_CONTRAST"
    assert image.response == "HIGH_CONTRAST"
    scene.view_settings.look = "None"
    assert image.response == "LINEAR", "Response must follow the Look menu"
    assert bpy.ops.plinth.image_reset() == {"FINISHED"}
    assert not image.bloom and image.contrast == 0.0
    print("FIRST_JOB_IMAGE_TAB_OK")


def _check_cameras(scene) -> None:
    # One class owns the operator: a second one replaces it and drops the camera's keys.
    assert not hasattr(_module("ui.camera_tab"), "PLINTH_OT_cam_add")
    source = scene.camera
    for operator in (bpy.ops.plinth.cam_add, bpy.ops.plinth.cam_add_from_view):
        assert operator() == {"FINISHED"}
        camera = scene.camera
        assert camera is not source and camera["plinth_named_camera"], camera
        assert camera["plinth_target_distance"] > 0.0
    print("FIRST_JOB_CAMERA_OK")


def _viewport_flags() -> dict[str, bool]:
    space = next(
        area.spaces.active
        for screen in bpy.data.workspaces["Studio"].screens
        for area in screen.areas
        if area.type == "VIEW_3D"
    )
    names = ("show_outline_selected", "show_extras", "show_floor", "show_cursor")
    flags = {name: bool(getattr(space.overlay, name)) for name in names}
    flags["show_gizmo_context"] = bool(space.show_gizmo_context)
    return flags


def _check_leave_studio() -> None:
    assert not any(_viewport_flags().values()), _viewport_flags()
    assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
    assert all(_viewport_flags().values()), _viewport_flags()
    assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
    print("FIRST_JOB_LEAVE_STUDIO_OK")


def _check_save(scene) -> None:
    whitelist = _module("ui.panel_whitelist").WHITELIST["render"]
    assert "CYCLES_RENDER_PT_sampling_viewport" in whitelist
    assert "CYCLES_RENDER_PT_sampling_render" in whitelist
    with tempfile.TemporaryDirectory() as folder:
        target = str(Path(folder) / "job.blend")
        assert bpy.ops.wm.save_as_mainfile(filepath=target) == {"FINISHED"}
        writer = bpy.context.scene.compositing_node_group.nodes["LightMix passes"]
        assert str(writer.directory).startswith("//lightmix"), writer.directory
    print("FIRST_JOB_SAVE_OK")


def _check_subscriptions_survive_a_load() -> None:
    """Blender drops msgbus subscriptions on every file load, so Studio must subscribe again."""
    tabs = _module("ui.project_tabs")
    calls: list[str] = []
    original = tabs.resubscribe_msgbus
    tabs.resubscribe_msgbus = lambda: calls.append("tabs")
    startup = _module("template_installer").installed_template_dir() / "startup.blend"
    try:
        # What the operator runs from a timer: a load frees the operator that asked for it.
        assert _module("ui.studio_ops")._load_studio_startup(str(startup))
    finally:
        tabs.resubscribe_msgbus = original
    assert calls, "the Scene tab no longer follows the selection after a file load"
    shell = _module("ui.studio_shell")
    assert shell.is_studio_mode() and shell.is_override_active()
    # The Project tab buttons stay above Blender's headerless slot list on the Material tab.
    slots = bpy.types.CYCLES_PT_context_material.bl_order
    assert tabs.PLINTH_PT_project_tabs_material.bl_order < slots
    print("FIRST_JOB_SUBSCRIPTIONS_OK")


def main() -> None:
    assert bpy.ops.preferences.addon_enable(module=MODULE) == {"FINISHED"}
    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    scene = bpy.context.scene
    writer = scene.compositing_node_group.nodes["LightMix passes"]
    assert not str(writer.directory).startswith("//"), "an unsaved file has no project folder"
    assert math.isfinite(scene.view_settings.exposure)
    _check_import(scene)
    _check_repeated_parts(scene)
    _check_lightmix(scene)
    _check_image_tab(scene)
    _check_cameras(scene)
    _check_leave_studio()
    _check_save(scene)
    _check_subscriptions_survive_a_load()


main()

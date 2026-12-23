# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe that walks one real job through the Studio.

Run as: blender -b --factory-startup --python probe_first_job.py -- <extension module> <repo root>

Each step checks what the user would see afterwards, not that an operator exists.
"""

from __future__ import annotations

import importlib
import math
import shutil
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


def _viewport_space():
    return next(
        area.spaces.active
        for screen in bpy.data.workspaces["Studio"].screens
        for area in screen.areas
        if area.type == "VIEW_3D"
    )


def _viewport_flags() -> dict[str, bool]:
    space = _viewport_space()
    names = ("show_extras", "show_floor", "show_cursor")
    flags = {name: bool(getattr(space.overlay, name)) for name in names}
    flags["show_gizmo_context"] = bool(space.show_gizmo_context)
    return flags


def _ground_locks(objects) -> list[bool]:
    return [obj.hide_select for obj in objects if obj.get("plinth_ground")]


def _check_ground_is_not_a_part(scene) -> None:
    """A click on the background must not pick a Ground plane, whichever preset built it."""
    assert _ground_locks(scene.objects) == [True] * 3
    assert bpy.ops.plinth.apply_studio_preset(preset_id="soft_grey") == {"FINISHED"}
    assert _ground_locks(scene.objects) == [True] * 3, "the new preset's Ground can be picked"

    # Unlocking a plane with the arrow in the Scene tree is the user's choice, so it holds.
    ground = scene.objects["Plinth Ground"]
    ground.hide_select = False
    _module("ui.ground_lock").refresh()
    assert not ground.hide_select
    ground.hide_select = True
    print("FIRST_JOB_GROUND_LOCK_OK")


def _drop_preset_like_blender(name: str, preset_id: str) -> None:
    """Blender's half of a preset drop: link the collection and deselect everything else."""
    adapter = _module("ui.drop_adapter")
    adapter.sync_snapshot(bpy.context)
    scene = bpy.context.scene
    dropped = bpy.data.collections.new(name)
    dropped[adapter.KEY_ASSET_KIND] = adapter.KIND_LIGHTING_PRESET
    dropped[adapter.KEY_PRESET_ID] = preset_id
    scene.collection.children.link(dropped)
    for obj in scene.objects:
        obj.select_set(False)
    bpy.context.view_layer.objects.active = None


def _check_preset_drop_keeps_the_pick() -> None:
    adapter = _module("ui.drop_adapter")
    lighting = _module("ui.lighting_builder")
    _select("Clamp 2", "Clamp 4")
    _drop_preset_like_blender("Dark dramatic", "dark_dramatic")

    result = adapter.adopt_native_drops(bpy.context, force=True)
    assert result["presets"] == [{"preset_id": "dark_dramatic", "applied": True}], result
    assert lighting.picked_parts(bpy.context) == ("Clamp 2", ["Clamp 2", "Clamp 4"])
    print("FIRST_JOB_PRESET_DROP_OK")


def _check_undo_steps_over_a_preset_drop() -> None:
    """Undo and redo must not stop at Blender's half of the drop, where both rigs are lit."""
    adapter = _module("ui.drop_adapter")

    def rigs() -> list[str]:
        return [
            collection[adapter.KEY_PRESET_ID]
            for collection in bpy.data.collections
            if collection.get(adapter.KEY_ASSET_KIND)
        ]

    # Plinth pushes no undo steps in headless Blender, so stand in for that one call.
    original_push = adapter.drops_ui.push_undo
    adapter.drops_ui.push_undo = lambda _context, message: bpy.ops.ed.undo_push(message=message)
    try:
        bpy.ops.ed.undo_push(message="Before the drop")
        _drop_preset_like_blender("Clean white", "clean_white")
        bpy.ops.ed.undo_push(message="Add Collection")
        adapter.adopt_native_drops(bpy.context, force=True)
    finally:
        adapter.drops_ui.push_undo = original_push
    assert rigs() == ["clean_white"]

    for step, carry_on, far_side in (
        (bpy.ops.ed.undo, adapter._undo_past_drop, ["dark_dramatic"]),
        (bpy.ops.ed.redo, adapter._redo_past_drop, ["clean_white"]),
    ):
        assert step() == {"FINISHED"}
        assert len(rigs()) == 2, "this check no longer stops at Blender's half of the drop"
        assert bpy.app.timers.is_registered(carry_on)
        bpy.app.timers.unregister(carry_on)  # headless Blender runs no timers
        carry_on()
        assert rigs() == far_side, rigs()
    print("FIRST_JOB_PRESET_UNDO_OK")


def _check_place_highlight(scene) -> None:
    """The tool waits for a click, moves the light, and Esc puts it back."""
    from types import SimpleNamespace

    ops = _module("ui.lighting_ops")
    builder = _module("ui.lighting_builder")
    tool_class = ops.PLINTH_OT_place_highlight
    light = builder.softbox_objects(scene)[0]
    ops._picked_softbox, original_pick = lambda _context: light, ops._picked_softbox
    centre = _vector(builder.model_bounds(scene)["centre"])
    eye = scene.camera.matrix_world.translation

    # Headless Blender has no viewport to click in: "on" and "off" stand for the two places.
    window = SimpleNamespace(
        cursor_modal_set=lambda _shape: None, cursor_modal_restore=lambda: None
    )
    context = SimpleNamespace(
        scene=scene,
        view_layer=bpy.context.view_layer,
        window=window,
        window_manager=SimpleNamespace(modal_handler_add=lambda _tool: True),
        evaluated_depsgraph_get=bpy.context.evaluated_depsgraph_get,
    )
    space = SimpleNamespace(show_gizmo=False, show_gizmo_navigate=False)
    area = SimpleNamespace(spaces=SimpleNamespace(active=space))
    original_find, original_place = builder.view3d_under_pointer, builder.place_highlight_at

    def find(_context, x=None, _y=None):
        return None if x == "panel" else (window, area, None, None)

    def place(_context, x, _y, **options):
        if x != "part":
            return None
        return builder.place_highlight_ray(
            context, eye, centre - eye, clear_ground=True, **options
        )

    def event(kind, value="PRESS", x="part"):
        return SimpleNamespace(type=kind, value=value, mouse_x=x, mouse_y=0, alt=False)

    def armed():
        tool = SimpleNamespace(illuminate=False)
        for name in ("_light", "_place", "_stop", "_restore"):
            setattr(tool, name, getattr(tool_class, name).__get__(tool))
        assert tool_class.invoke(tool, context, event("H")) == {"RUNNING_MODAL"}
        return tool

    builder.view3d_under_pointer, builder.place_highlight_at = find, place
    try:
        start = light.location.copy()
        tool = armed()
        assert tool_class.modal(tool, context, event("MIDDLEMOUSE")) == {"PASS_THROUGH"}
        missed = tool_class.modal(tool, context, event("LEFTMOUSE", x="background"))
        assert missed == {"RUNNING_MODAL"} and light.location == start
        assert tool_class.modal(tool, context, event("LEFTMOUSE")) == {"RUNNING_MODAL"}
        assert (light.location - start).length > 1.0e-3, "the light did not move"
        assert tool_class.modal(tool, context, event("ESC")) == {"CANCELLED"}
        assert (light.location - start).length < 1.0e-6, "Esc must put the light back"

        tool = armed()
        tool_class.modal(tool, context, event("LEFTMOUSE"))
        assert tool_class.modal(tool, context, event("LEFTMOUSE", "RELEASE")) == {"FINISHED"}
        assert (light.location - start).length > 1.0e-3
        ground = scene.objects["Plinth Ground"].matrix_world.translation.z
        assert light.location.z > ground, "a light under the Ground is lost"

        tool = armed()
        leaving = tool_class.modal(tool, context, event("LEFTMOUSE", x="panel"))
        assert leaving == {"CANCELLED", "PASS_THROUGH"}
    finally:
        builder.view3d_under_pointer, builder.place_highlight_at = original_find, original_place
        ops._picked_softbox = original_pick
    print("FIRST_JOB_PLACE_HIGHLIGHT_OK")


def _check_highlight_skips_hidden_parts(scene) -> None:
    builder = _module("ui.lighting_builder")
    bpy.context.view_layer.update()
    eye = scene.camera.matrix_world.translation
    ray = _vector(builder.model_bounds(scene)["centre"]) - eye
    front = builder.raycast_model(bpy.context, eye, ray)
    assert front is not None
    front["object"].hide_set(True)
    behind = builder.raycast_model(bpy.context, eye, ray)
    front["object"].hide_set(False)
    assert behind is None or behind["object"] != front["object"], "clicked a hidden part"
    print("FIRST_JOB_HIDDEN_PARTS_OK")


def _check_shortcuts() -> None:
    """H and Tab must sit in the keymaps Blender asks first, or Blender's own keys win."""
    keymaps = bpy.context.window_manager.keyconfigs.addon.keymaps
    for keymap, key, idname in (
        ("Object Mode", "H", "plinth.place_highlight"),
        ("Object Non-modal", "TAB", "plinth.studio_locked"),
    ):
        items = [(item.type, item.idname) for item in keymaps[keymap].keymap_items]
        assert (key, idname) in items, (keymap, items)
    print("FIRST_JOB_SHORTCUTS_OK")


def _check_leave_studio(scene) -> None:
    assert not any(_viewport_flags().values()), _viewport_flags()
    assert _viewport_space().overlay.show_outline_selected, "the picked part has no outline"
    assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
    assert all(_viewport_flags().values()), _viewport_flags()
    assert _ground_locks(scene.objects) == [False] * 3, "plain Blender gets its Ground back"
    keymaps = bpy.context.window_manager.keyconfigs.addon.keymaps
    left = [
        item.idname
        for keymap in keymaps
        for item in keymap.keymap_items
        if item.idname in {"plinth.place_highlight", "plinth.studio_locked"}
    ]
    assert not left, left
    # The eyedropper shares the "3D View" keymap and is not Studio's to remove.
    assert any(item.idname == "plinth.pick_finish" for item in keymaps["3D View"].keymap_items)
    assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
    assert _ground_locks(scene.objects) == [True] * 3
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
        # The file itself holds a Ground that can be clicked; the open Studio keeps its lock.
        assert _ground_locks(scene.objects) == [True] * 3
        copy = shutil.copy(target, str(Path(folder) / "copy.blend"))
        with bpy.data.libraries.load(copy) as (stored, wanted):
            wanted.objects = [name for name in stored.objects if name.startswith("Plinth Ground")]
        assert _ground_locks(wanted.objects) == [False] * 3
        for obj in wanted.objects:
            bpy.data.objects.remove(obj)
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
    # Blender's headerless slot list never pushes the Project tab buttons down.
    slots = getattr(bpy.types, "CYCLES_PT_context_material", None)
    assert slots is None or not slots.is_registered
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
    _check_ground_is_not_a_part(scene)
    _check_preset_drop_keeps_the_pick()
    _check_place_highlight(scene)
    _check_highlight_skips_hidden_parts(scene)
    _check_shortcuts()
    _check_leave_studio(scene)
    _check_save(scene)
    _check_undo_steps_over_a_preset_drop()
    _check_subscriptions_survive_a_load()


main()

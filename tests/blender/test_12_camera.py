# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 05c Part B: Studio camera navigation, cameras, keymap, panel and compatibility."""

from __future__ import annotations

import importlib
import math
import shutil
import sys
import tempfile
from types import SimpleNamespace

import bmesh
import bpy
from bl_helpers import ADDON_TEMPLATE, blender_binary, extension_module, repo_root
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

_TESTS_DIR = str(repo_root() / "tests")
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from compat import harness as compat  # noqa: E402

MODULE = extension_module()


def _mod(name: str):
    return importlib.import_module(f"{MODULE}.{name}")


def _core():
    return _mod("core.camera")


def _fresh_studio():
    """Open the Studio startup file (for the Studio workspace) and clear the sample scene."""
    result = bpy.ops.wm.open_mainfile(filepath=str(ADDON_TEMPLATE / "startup.blend"))
    assert result == {"FINISHED"}
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    scene.camera = None
    return scene


def _add_box(scene, name="Box", size=0.2, location=(0.0, 0.0, 0.0), collection=None):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    target = collection if collection is not None else scene.collection
    target.objects.link(obj)
    obj.location = location
    bpy.context.view_layer.update()
    return obj


def _override_for_workspace(workspace_name: str):
    window = bpy.context.window
    workspace = bpy.data.workspaces[workspace_name]
    screens = list(getattr(workspace, "screens", ()) or ())
    screen = screens[0] if screens else window.screen
    areas = [item for item in screen.areas if item.type == "VIEW_3D"]
    if not areas:
        screen = window.screen
        areas = [item for item in screen.areas if item.type == "VIEW_3D"]
    area = areas[0]
    region = next(item for item in area.regions if item.type == "WINDOW")
    return bpy.context.temp_override(
        window=window, screen=screen, area=area, region=region, workspace=workspace
    )


def _studio_override():
    return _override_for_workspace("Studio")


def _camera_view(perspective: str = "CAMERA") -> None:
    window = bpy.context.window
    area = next(item for item in window.screen.areas if item.type == "VIEW_3D")
    area.spaces.active.region_3d.view_perspective = perspective


def _assert_matrix_close(a, b, tol=1e-6):
    for row_a, row_b in zip(a, b, strict=True):
        for value_a, value_b in zip(row_a, row_b, strict=True):
            assert abs(float(value_a) - float(value_b)) <= tol


def _length(vector) -> float:
    return float(Vector(vector).length)


def _angle_deg(a, b) -> float:
    va = Vector(a).normalized()
    vb = Vector(b).normalized()
    return math.degrees(va.angle(vb))


def _poll_messages(cls):
    """Call ``cls.poll`` while capturing ``poll_message_set`` messages."""
    messages: list[str] = []
    had = "poll_message_set" in cls.__dict__
    original = cls.__dict__.get("poll_message_set")
    cls.poll_message_set = staticmethod(messages.append)  # type: ignore[assignment]
    return messages, had, original


def _restore_poll_messages(cls, had, original) -> None:
    if had:
        cls.poll_message_set = original  # type: ignore[assignment]
    else:
        delattr(cls, "poll_message_set")


def _target(builder, camera, scene) -> tuple[float, float, float]:
    return tuple(float(v) for v in builder.target_world(camera, scene))


def _close(actual, expected, tolerance: float = 1e-6) -> None:
    assert abs(float(actual) - float(expected)) <= tolerance, (actual, expected)


def test_criterion_1_navigation_maths_through_blender_camera_data() -> None:
    scene = _fresh_studio()
    box = _add_box(scene, "Box", 0.2, (0.05, 0.02, 0.1))
    _ = box
    core = _core()
    builder = _mod("ui.camera_builder")
    free = builder.ensure_free_camera(scene, context=bpy.context)
    assert builder.is_camera(free) and builder.is_free_camera(free)
    assert free.name == core.FREE_CAMERA_NAME
    assert free.name in bpy.data.collections[core.CAMERAS_COLLECTION].objects
    assert scene.camera == free
    assert not free.parent and len(free.constraints) == 0
    matrix = builder.matrix_of(free)
    distance = builder.get_distance(free, scene)
    target = _target(builder, free, scene)

    # Tumble keeps distance and target fixed.
    tumbled = builder.tumble_camera(free, scene, 25.0, 12.0)
    assert tumbled
    assert abs(builder.get_distance(free, scene) - distance) <= 1e-6
    assert _length(Vector(_target(builder, free, scene)) - Vector(target)) <= 1e-6
    assert abs(builder.matrix_of(free)[0][0] - matrix[0][0]) > 1e-6

    # Pan moves camera and target by the same vector.
    before_matrix = builder.matrix_of(free)
    before_pos = tuple(before_matrix[i][3] for i in range(3))
    before_target = _target(builder, free, scene)
    assert builder.pan_camera(free, scene, 0.12, -0.07)
    after_matrix = builder.matrix_of(free)
    after_pos = tuple(after_matrix[i][3] for i in range(3))
    after_target = _target(builder, free, scene)
    cam_delta = Vector(after_pos) - Vector(before_pos)
    target_delta = Vector(after_target) - Vector(before_target)
    assert (cam_delta - target_delta).length <= 1e-6
    assert cam_delta.length > 1e-6

    # Dolly keeps the view direction and the target.
    forward_before = core.forward_from_matrix(builder.matrix_of(free))
    target_before = _target(builder, free, scene)
    distance_before = builder.get_distance(free, scene)
    assert builder.dolly_camera(free, scene, 0.8)
    forward_after = core.forward_from_matrix(builder.matrix_of(free))
    assert _length(Vector(forward_after) - Vector(forward_before)) <= 1e-6
    assert _length(Vector(_target(builder, free, scene)) - Vector(target_before)) <= 1e-6
    _close(builder.get_distance(free, scene), distance_before * 0.8)

    # FOV keeps the camera position.
    position_before = builder.matrix_of(free)
    position_before = tuple(position_before[i][3] for i in range(3))
    lens_before = float(free.data.lens)
    assert builder.fov_camera(free, scene, 2.0)
    assert float(free.data.lens) > lens_before
    position_after = tuple(builder.matrix_of(free)[i][3] for i in range(3))
    assert _length(Vector(position_after) - Vector(position_before)) <= 1e-6

    # Twist keeps position and view direction.
    forward_before = core.forward_from_matrix(builder.matrix_of(free))
    twist_before = builder.spherical_values(free, scene)["twist"]
    assert builder.twist_camera(free, scene, 20.0)
    assert _length(
        Vector(core.forward_from_matrix(builder.matrix_of(free))) - Vector(forward_before)
    ) <= 1e-6
    assert _length(
        Vector(tuple(builder.matrix_of(free)[i][3] for i in range(3)))
        - Vector(position_after)
    ) <= 1e-6
    twist_after = builder.spherical_values(free, scene)["twist"]
    assert abs(core.wrap_angle(twist_after - twist_before - 20.0)) <= 1e-5

    # Standard views set azimuth/inclination around the target and leave the lens alone.
    lens_before = float(free.data.lens)
    target_before = _target(builder, free, scene)
    distance_before = builder.get_distance(free, scene)
    for key, _label, azimuth, inclination in core.VIEWS:
        assert builder.set_view(free, scene, key)
        values = builder.spherical_values(free, scene)
        _close(values["inclination"], inclination, 1e-5)
        if abs(inclination) < 90.0:
            assert abs(core.wrap_angle(values["azimuth"] - azimuth)) <= 1e-5
        assert _length(Vector(_target(builder, free, scene)) - Vector(target_before)) <= 1e-6
        _close(builder.get_distance(free, scene), distance_before, 1e-9)
        _close(float(free.data.lens), lens_before, 1e-9)

    # Frame fits the model into the rendered camera frame and the current FOV.
    lens = float(free.data.lens)
    result = builder.frame_camera(free, scene, context=bpy.context)
    assert result is not None
    lighting_builder = _mod("ui.lighting_builder")
    centre = tuple(lighting_builder.model_bounds(scene)["centre"])
    assert _length(Vector(_target(builder, free, scene)) - Vector(centre)) <= 1e-6
    frame_right, frame_up, frame_back = core.axes_from_matrix(builder.matrix_of(free))
    expected_distance = core.frame_fit_distance(
        result["dims"],
        frame_right,
        frame_up,
        (-frame_back[0], -frame_back[1], -frame_back[2]),
        lens_mm=lens,
        aspect=float(scene.render.resolution_x) / float(scene.render.resolution_y),
    )
    assert expected_distance >= core.frame_distance(result["dims"], lens)
    assert abs(builder.get_distance(free, scene) - expected_distance) <= 1e-6

    # Stay above ground clamps inclination to >= 0.
    free["plinth_stay_above_ground"] = True
    assert builder.tumble_camera(free, scene, 0.0, -80.0)
    assert builder.spherical_values(free, scene)["inclination"] >= -1e-4
    free["plinth_stay_above_ground"] = False
    assert builder.tumble_camera(free, scene, 0.0, -30.0)
    assert builder.spherical_values(free, scene)["inclination"] < 0.0

    # Orthographic dolly scales ortho_scale and leaves the camera matrix alone.
    builder.set_camera_type(free, "ORTHO")
    free.data.ortho_scale = 1.0
    ortho_matrix = builder.matrix_of(free)
    assert builder.dolly_camera(free, scene, 0.5)
    _close(free.data.ortho_scale, 0.5)
    _assert_matrix_close(builder.matrix_of(free), ortho_matrix)


def test_criterion_2_set_target_point_part_model() -> None:
    scene = _fresh_studio()
    core = _core()
    builder = _mod("ui.camera_builder")
    collection = bpy.data.collections.new("Widget")
    scene.collection.children.link(collection)
    box = _add_box(scene, "Box", 0.2, (0.05, 0.02, 0.1), collection=collection)
    other = _add_box(scene, "Other", 0.1, (-0.3, 0.1, 0.05), collection=collection)
    bpy.context.view_layer.update()
    free = builder.ensure_free_camera(scene, context=bpy.context)
    target_before = _target(builder, free, scene)
    _ = target_before

    def _check_aim(expected, tolerance=1e-6):
        position = tuple(builder.matrix_of(free)[i][3] for i in range(3))
        target = _target(builder, free, scene)
        assert _length(Vector(target) - Vector(expected)) <= tolerance, (target, expected)
        forward = core.forward_from_matrix(builder.matrix_of(free))
        assert _angle_deg(forward, Vector(expected) - Vector(position)) < 0.01

    # Part = the hit object's world bounding-box centre.
    box_centre = builder.object_bbox_centre(box)
    other_centre = builder.object_bbox_centre(other)
    position_before = tuple(builder.matrix_of(free)[i][3] for i in range(3))
    resolved = builder.resolve_target(scene, "PART", object_name="Box")
    assert resolved is not None
    assert _length(Vector(resolved[0]) - Vector(box_centre)) <= 1e-6
    assert builder.set_camera_target(free, scene, resolved[0]) is not None
    assert _length(
        Vector(tuple(builder.matrix_of(free)[i][3] for i in range(3))) - Vector(position_before)
    ) <= 1e-6
    _check_aim(box_centre)

    # Point = the raycast hit location (top face of Box at z = location_z + size/2).
    origin = (0.05, 0.02, 0.8)
    direction = (0.0, 0.0, -1.0)
    resolved = builder.resolve_target(
        scene, "POINT", ray_origin=origin, ray_direction=direction
    )
    assert resolved is not None
    expected_hit = (0.05, 0.02, 0.2)
    assert _length(Vector(resolved[0]) - Vector(expected_hit)) <= 1e-5, resolved
    assert builder.set_camera_target(free, scene, resolved[0]) is not None
    _check_aim(expected_hit, tolerance=1e-5)

    # Part via raycast: ray at Other gives Other's centre.
    origin_other = (-0.3, 0.1, 0.8)
    resolved = builder.resolve_target(
        scene, "PART", ray_origin=origin_other, ray_direction=direction
    )
    assert resolved is not None
    assert _length(Vector(resolved[0]) - Vector(other_centre)) <= 1e-6

    # Model = the bounding-box centre of its top-level Model collection.
    resolved = builder.resolve_target(scene, "MODEL", object_name="Box")
    assert resolved is not None
    points = []
    for obj in (box, other):
        for corner in obj.bound_box:
            points.append(obj.matrix_world @ Vector(corner))
    minimum = [min(point[i] for point in points) for i in range(3)]
    maximum = [max(point[i] for point in points) for i in range(3)]
    expected_model = tuple((minimum[i] + maximum[i]) * 0.5 for i in range(3))
    assert _length(Vector(resolved[0]) - Vector(expected_model)) <= 1e-6
    assert builder.set_camera_target(free, scene, resolved[0]) is not None
    _check_aim(expected_model)
    assert builder.top_level_collection_for(scene, box) == collection

    # Without a model collection, Model falls back to the model bounding box.
    for obj in (box, other):
        scene.collection.objects.link(obj)
        collection.objects.unlink(obj)
    resolved = builder.resolve_target(scene, "MODEL")
    assert resolved is not None
    lighting_builder = _mod("ui.lighting_builder")
    fallback_centre = tuple(lighting_builder.model_bounds(scene)["centre"])
    assert _length(Vector(resolved[0]) - Vector(fallback_centre)) <= 1e-6

    # The operator runs in the Studio camera view with the same result.
    _camera_view("CAMERA")
    with _studio_override():
        result = bpy.ops.plinth.cam_set_target(mode="PART", object_name="Box")
    assert result == {"FINISHED"}
    _check_aim(box_centre)
    _ = free


def test_criterion_3_cameras_add_save_reset_lock_round_trip() -> None:
    scene = _fresh_studio()
    core = _core()
    builder = _mod("ui.camera_builder")
    camera_inspector = _mod("ui.camera_inspector")
    _add_box(scene, "Box", 0.2, (0.0, 0.0, 0.1))

    # Free Camera is created with the Studio rig (only when Plinth applies a preset/imports),
    # lives in the Cameras collection and cannot be locked or deleted.
    assert bpy.data.objects.get(core.FREE_CAMERA_NAME) is None
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    free = bpy.data.objects.get(core.FREE_CAMERA_NAME)
    assert builder.is_camera(free) and builder.is_free_camera(free)
    assert free.name in bpy.data.collections[core.CAMERAS_COLLECTION].objects
    assert scene.camera == free
    assert builder.is_camera(free) and not builder.lock_camera(free, scene)
    assert not builder.is_locked(free)
    assert not builder.delete_camera(free, scene)
    assert bpy.data.objects.get(core.FREE_CAMERA_NAME) is not None

    # Inspector lock row is read-only for the Free camera.
    model = camera_inspector.build_model(bpy.context, free)
    lock_control = next(c for c in model.controls if c.key == "camera:locked")
    assert lock_control.read_only and lock_control.note == "Free camera can't be locked"
    assert not camera_inspector.apply_key(bpy.context, "camera:locked", value=1.0)

    # Add camera duplicates the active camera's object and data and makes it active.
    free_matrix = builder.matrix_of(free)
    free_lens = float(free.data.lens)
    added = builder.add_camera(scene, context=bpy.context)
    assert added is not None and added.name == "Camera 1"
    assert added.data is not free.data
    _close(float(added.data.lens), free_lens)
    assert builder.is_camera(added) and not builder.is_free_camera(added)
    assert added.name in bpy.data.collections[core.CAMERAS_COLLECTION].objects
    assert scene.camera == added and bpy.context.view_layer.objects.active == added
    _assert_matrix_close(builder.matrix_of(added), free_matrix)
    assert not builder.is_unsaved(added, scene)

    # Save writes the snapshot; a tumble makes it unsaved; Reset restores it exactly.
    _camera_view("CAMERA")
    with _studio_override():
        assert bpy.ops.plinth.cam_save() == {"FINISHED"}
    saved = builder.camera_state(added, scene)
    assert builder.read_saved(added) == saved
    assert not builder.is_unsaved(added, scene)
    assert builder.tumble_camera(added, scene, 17.0, 9.0)
    assert builder.is_unsaved(added, scene)
    entries = builder.camera_list(scene, context=bpy.context)
    assert entries[0].name == core.FREE_CAMERA_NAME and entries[0].is_free
    entry = next(item for item in entries if item.name == "Camera 1")
    assert entry.unsaved and entry.label == "Camera 1 (unsaved)"
    model = camera_inspector.build_model(bpy.context, added)
    select_control = next(c for c in model.controls if c.key == "camera:select")
    assert "(unsaved)" in select_control.text
    assert control_choices(model)["camera:select"][0][0] == core.FREE_CAMERA_NAME

    # Change more live values, then Reset brings every saved field back.
    builder.set_lens(added, 85.0)
    builder.set_camera_type(added, "ORTHO")
    added.data.ortho_scale = 2.0
    added.data.shift_x = 0.12
    added.data.shift_y = -0.08
    added.data.dof.use_dof = True
    added.data.dof.aperture_fstop = 4.0
    assert builder.reset_camera(added, scene)
    restored = builder.camera_state(added, scene)
    assert core.snapshot_matches(restored, saved), (saved, restored)
    assert not builder.is_unsaved(added, scene)
    _camera_view("CAMERA")
    with _studio_override():
        assert bpy.ops.plinth.cam_reset() == {"FINISHED"}
    assert not builder.reset_camera(free, scene)

    # Lock: flag + object flags on, nav operators refuse with the status message, matrix stays.
    assert builder.lock_camera(added, scene, context=bpy.context)
    assert builder.is_locked(added) and bool(added.get(core.KEY_LOCKED))
    assert tuple(added.lock_location) == (True, True, True)
    assert tuple(added.lock_rotation) == (True, True, True)
    assert added.lock_rotation_w is True
    locked_matrix = builder.matrix_of(added)
    locked_lens = float(added.data.lens)
    for nav_class in (
        bpy.types.PLINTH_OT_cam_tumble,
        bpy.types.PLINTH_OT_cam_pan,
        bpy.types.PLINTH_OT_cam_dolly,
        bpy.types.PLINTH_OT_cam_fov,
        bpy.types.PLINTH_OT_cam_twist,
        bpy.types.PLINTH_OT_cam_view,
        bpy.types.PLINTH_OT_cam_frame,
        bpy.types.PLINTH_OT_cam_set_target,
        bpy.types.PLINTH_OT_cam_walk,
    ):
        messages, had, original = _poll_messages(nav_class)
        try:
            _camera_view("CAMERA")
            with _studio_override():
                assert nav_class.poll(bpy.context) is False, nav_class.__name__
        finally:
            _restore_poll_messages(nav_class, had, original)
        assert messages == ["Camera is locked"], (nav_class.__name__, messages)
    assert not builder.tumble_camera(added, scene, 10.0, 5.0)
    assert not builder.pan_camera(added, scene, 0.1, 0.0)
    assert not builder.dolly_camera(added, scene, 0.8)
    assert not builder.fov_camera(added, scene, 1.0)
    assert not builder.twist_camera(added, scene, 15.0)
    assert not builder.set_view(added, scene, "front")
    assert builder.set_camera_target(added, scene, (0.0, 0.0, 0.0)) is None
    assert builder.frame_camera(added, scene) is None
    _assert_matrix_close(builder.matrix_of(added), locked_matrix)
    _close(added.data.lens, locked_lens)

    # Locked camera is hidden from Blender's Studio navigation gizmo.
    window = bpy.context.window
    area = next(item for item in window.screen.areas if item.type == "VIEW_3D")
    area.spaces.active.show_gizmo_navigate = True
    builder.sync_lock_gizmo(bpy.context)
    assert area.spaces.active.show_gizmo_navigate is False

    # Another camera is still navigable; unlock restores navigation.
    other = builder.add_camera(scene, context=bpy.context)
    assert other.name == "Camera 2" and not builder.is_locked(other)
    assert builder.tumble_camera(other, scene, 5.0, 0.0)
    builder.select_camera(scene, "Camera 1", context=bpy.context)
    assert builder.unlock_camera(added, scene)
    assert not builder.is_locked(added)
    assert tuple(added.lock_location) == (False, False, False)
    assert area.spaces.active.show_gizmo_navigate is True
    assert builder.tumble_camera(added, scene, 5.0, 0.0)

    # Shift+N cycles scene.camera through the list (Free Camera first).
    builder.select_camera(scene, "Camera 1", context=bpy.context)
    _camera_view("CAMERA")
    with _studio_override():
        assert bpy.ops.plinth.cam_cycle() == {"FINISHED"}
        assert scene.camera.name == "Camera 2"
        assert bpy.ops.plinth.cam_cycle() == {"FINISHED"}
        assert scene.camera.name == core.FREE_CAMERA_NAME

    # Delete removes a named camera and falls back to Free Camera.
    builder.select_camera(scene, "Camera 2", context=bpy.context)
    _camera_view("CAMERA")
    with _studio_override():
        assert bpy.ops.plinth.cam_delete() == {"FINISHED"}
    assert bpy.data.objects.get("Camera 2") is None
    assert scene.camera == free
    messages = []
    _camera_view("CAMERA")
    with _studio_override():
        for cls, expected in (
            (bpy.types.PLINTH_OT_cam_delete, "Free camera can't be deleted"),
            (bpy.types.PLINTH_OT_cam_lock, "Free camera can't be locked"),
        ):
            recorded, had, original = _poll_messages(cls)
            try:
                assert cls.poll(bpy.context) is False
            finally:
                _restore_poll_messages(cls, had, original)
            assert recorded == [expected], (cls.__name__, recorded)

    # No parents, constraints, modifiers or drivers are added to any camera.
    for obj in bpy.data.objects:
        if obj.type != "CAMERA":
            continue
        assert obj.parent is None
        assert len(obj.constraints) == 0
        assert len(obj.modifiers) == 0
        assert obj.animation_data is None


def control_choices(model):
    return {str(c.key): tuple(c.choices) for c in model.controls if c.choices}


NAV_CLASSES = (
    "PLINTH_OT_cam_tumble",
    "PLINTH_OT_cam_pan",
    "PLINTH_OT_cam_dolly",
    "PLINTH_OT_cam_fov",
    "PLINTH_OT_cam_twist",
    "PLINTH_OT_cam_view",
    "PLINTH_OT_cam_frame",
    "PLINTH_OT_cam_set_target",
    "PLINTH_OT_cam_walk",
)


def _camera_keymap_state(drops):
    idnames = {idname for idname, _spec in drops.camera_keymap_bindings()}
    keyconfig = bpy.context.window_manager.keyconfigs.addon
    keymap = keyconfig.keymaps.get("3D View") if keyconfig is not None else None
    items = [] if keymap is None else [
        item for item in keymap.keymap_items if item.idname in idnames
    ]
    signatures = [
        (
            item.idname,
            item.type,
            item.value,
            bool(item.any),
            bool(item.shift),
            bool(item.ctrl),
            bool(item.alt),
            bool(item.oskey),
        )
        for item in items
    ]
    return items, signatures


def test_criterion_4_keymap_tool_poll_and_layout_untouched() -> None:
    scene = _fresh_studio()
    builder = _mod("ui.camera_builder")
    drops = _mod("ui.drops")
    camera_ops = _mod("ui.camera_ops")
    shell = _mod("ui.studio_shell")
    _add_box(scene, "Box", 0.2, (0.0, 0.0, 0.1))
    free = builder.ensure_free_camera(scene, context=bpy.context)
    scene.camera = free

    # Every navigation operator is grouped-undo with one shared undo group.
    # Walkthrough delegates to Blender's modal view3d.walk (it does not edit the camera
    # object), so only the camera-editing navigation operators carry the shared undo group.
    for name in NAV_CLASSES:
        if name == "PLINTH_OT_cam_walk":
            continue
        cls = getattr(bpy.types, name)
        assert "UNDO_GROUPED" in cls.bl_options and "UNDO" in cls.bl_options, name
        assert cls.bl_undo_group == "Plinth camera", name

    # One add-on 3D View keymap: the camera items exist once after 3 cycles, no duplicates.
    expected_bindings = len(drops.camera_keymap_bindings())
    assert expected_bindings == 34, expected_bindings
    # Viewport navigation is Blender's own: no Plinth binding on orbit, pan, zoom or trackpad.
    blender_nav = {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM"}
    for idname, spec in drops.camera_keymap_bindings():
        assert spec["type"] not in blender_nav, (idname, spec)
    for _cycle in range(3):
        drops.unregister_keymaps()
        drops.register_keymaps()
        items, signatures = _camera_keymap_state(drops)
        assert len(items) == expected_bindings, (len(items), expected_bindings)
        assert len(signatures) == len(set(signatures)), "duplicate camera keymap items"
    drops.register_keymaps()
    items, signatures = _camera_keymap_state(drops)
    assert len(items) == expected_bindings

    # The Layout workspace LMB is untouched: no plain LEFTMOUSE PRESS binding in our keymap.
    for item in items:
        plain_left = (
            item.type == "LEFTMOUSE"
            and item.value == "PRESS"
            and all(
                int(getattr(item, flag, 0) or 0) <= 0
                for flag in ("any", "shift", "ctrl", "alt", "oskey")
            )
        )
        assert not plain_left, item.idname

    # Navigate workspace tool: Studio's default, LMB drag tumbles, LMB click selects.
    tool_class = camera_ops.PLINTH_TOOL_navigate
    tool_entries = {
        entry[0]: entry[1] for entry in tool_class.bl_keymap
    }
    assert tool_entries["plinth.cam_tumble"]["type"] == "LEFTMOUSE"
    assert tool_entries["plinth.cam_tumble"]["value"] == "CLICK_DRAG"
    assert tool_entries["view3d.select"]["type"] == "LEFTMOUSE"
    assert tool_entries["view3d.select"]["value"] == "CLICK"
    for _cycle in range(3):
        camera_ops.unregister()
        camera_ops.register()
        assert camera_ops.navigate_tool_present()
    assert camera_ops.activate_navigate_tool()
    studio_ws = bpy.data.workspaces["Studio"]
    layout_ws = bpy.data.workspaces["Layout"]
    studio_tool = studio_ws.tools.from_space_view3d_mode("OBJECT", create=False)
    assert studio_tool is not None and studio_tool.idname == "plinth.navigate"
    layout_tool = layout_ws.tools.from_space_view3d_mode("OBJECT", create=False)
    assert layout_tool is None or layout_tool.idname != "plinth.navigate"

    # Layout uses the stock keyconfigs: the add-on keymap lives only in keyconfigs.addon
    # and no plinth.* binding is written to the default or user 3D View keymaps.
    for keymap_name in ("default", "user"):
        config = getattr(bpy.context.window_manager.keyconfigs, keymap_name, None)
        keymap = None if config is None else config.keymaps.get("3D View")
        stock_items = [] if keymap is None else list(keymap.keymap_items)
        assert not any(item.idname.startswith("plinth.") for item in stock_items), keymap_name
        before = [
            (item.idname, item.type, item.value, int(item.any), int(item.shift), int(item.ctrl))
            for item in stock_items
        ]
        drops.unregister_keymaps()
        drops.register_keymaps()
        after_keymap = config.keymaps.get("3D View") if config is not None else None
        after = [] if after_keymap is None else [
            (item.idname, item.type, item.value, int(item.any), int(item.shift), int(item.ctrl))
            for item in after_keymap.keymap_items
        ]
        assert after == before, keymap_name

    nav_classes = [getattr(bpy.types, name) for name in NAV_CLASSES]
    _camera_view("CAMERA")
    with _studio_override():
        for cls in nav_classes:
            assert cls.poll(bpy.context) is True, cls.__name__
    # Outside Studio (Layout workspace) every nav operator passes through: poll False.
    with _override_for_workspace("Layout"):
        for cls in nav_classes:
            assert cls.poll(bpy.context) is False, cls.__name__
    # In Studio but not camera view: poll False as well.
    _camera_view("PERSP")
    with _studio_override():
        for cls in nav_classes:
            assert cls.poll(bpy.context) is False, cls.__name__
    _camera_view("CAMERA")

    # The Studio camera operators run end to end in the Studio camera view.
    with _studio_override():
        assert bpy.ops.plinth.cam_tumble(delta_az=10.0, delta_inc=5.0) == {"FINISHED"}
        assert bpy.ops.plinth.cam_pan(delta_x=20.0, delta_y=-10.0) == {"FINISHED"}
        assert bpy.ops.plinth.cam_dolly(steps=1.0) == {"FINISHED"}
        assert bpy.ops.plinth.cam_fov(steps=1.0) == {"FINISHED"}
        assert bpy.ops.plinth.cam_twist(delta_deg=5.0) == {"FINISHED"}
        assert bpy.ops.plinth.cam_view(view="front") == {"FINISHED"}
        assert bpy.ops.plinth.cam_frame() == {"FINISHED"}
        assert bpy.ops.plinth.cam_set_target(mode="MODEL") == {"FINISHED"}
        assert bpy.ops.plinth.cam_add() == {"FINISHED"}
        assert scene.camera.name == "Camera 1"
        assert bpy.ops.plinth.cam_save() == {"FINISHED"}
        assert bpy.ops.plinth.cam_reset() == {"FINISHED"}
        assert bpy.ops.plinth.cam_cycle() == {"FINISHED"}
        assert bpy.ops.plinth.cam_select(name="Camera 1") == {"FINISHED"}
        assert scene.camera.name == "Camera 1"
        assert bpy.ops.plinth.camera_set_control(key="camera:azimuth", value=45.0) == {
            "FINISHED"
        }
        assert bpy.ops.plinth.cam_lock() == {"FINISHED"}
        assert bpy.ops.plinth.cam_lock() == {"FINISHED"}
        assert bpy.ops.plinth.cam_delete() == {"FINISHED"}
        assert scene.camera.name == "Free Camera"

    # Stage 05's Place Highlight stays reachable (H keymap); the tool buttons were
    # trimmed from the Studio top bar.
    class _FakeRow:
        def __init__(self):
            self.operators = []
            self.menus = []

        def menu(self, idname, *args, **kwargs):
            self.menus.append(idname)
            return None

        def separator(self, *args, **kwargs):
            return None

        def operator(self, idname, *args, **kwargs):
            self.operators.append(idname)
            return SimpleNamespace()

    row = _FakeRow()
    shell.PLINTH_HT_topbar._draw_left(
        SimpleNamespace(row=lambda: row), SimpleNamespace(scene=scene)
    )
    for removed in (
        "plinth.select",
        "plinth.move",
        "plinth.place_highlight",
        "plinth.cam_select",
        "plinth.cam_frame",
        "plinth.cam_walk",
    ):
        assert removed not in row.operators, (removed, row.operators)
    assert "PLINTH_MT_camera_target" not in row.menus, row.menus
    right_row = _FakeRow()
    shell.PLINTH_HT_topbar._draw_right(SimpleNamespace(row=lambda: right_row))
    assert "wm.search_menu" not in right_row.operators, right_row.operators
    if not shell._KEYMAP_ITEMS:
        shell._register_keymaps()
    assert any(
        item.type == "H" and item.idname == "plinth.place_highlight"
        for item in shell._KEYMAP_ITEMS
    )


def test_panel_controls_spherical_absolute_lens_shift_and_level() -> None:
    scene = _fresh_studio()
    box = _add_box(scene, "Box", 0.2, (0.0, 0.0, 0.1))
    _ = box
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    core = _core()
    builder = _mod("ui.camera_builder")
    inspector = _mod("core.inspector")
    finish_inspector = _mod("ui.finish_inspector")
    camera_inspector = _mod("ui.camera_inspector")
    free = builder.ensure_free_camera(scene, context=bpy.context)
    scene.camera = free
    bpy.context.view_layer.objects.active = free
    bpy.context.view_layer.update()

    # The current Inspector dispatches an active camera to the Camera panel.
    model = finish_inspector.build_model(bpy.context)
    assert model.object_heading == "Camera: Free Camera"
    assert model.section == "Camera"
    controls = {control.key: control for control in model.controls}
    for key in (
        "camera:select",
        "camera:locked",
        "camera:mode",
        "camera:distance",
        "camera:azimuth",
        "camera:inclination",
        "camera:twist",
        "camera:stay_above_ground",
        "camera:view",
        "camera:lens_type",
        "camera:lens_unit",
        "camera:focal_length",
        "camera:shift_x",
        "camera:shift_y",
    ):
        assert key in controls, (key, sorted(controls))
    labels = {key: control.label for key, control in controls.items()}
    assert labels["camera:select"] == "Camera"
    assert labels["camera:locked"] == "Lock camera"
    assert labels["camera:mode"] == "Mode"
    assert labels["camera:distance"] == "Distance"
    assert labels["camera:azimuth"] == "Azimuth"
    assert labels["camera:inclination"] == "Inclination"
    assert labels["camera:twist"] == "Twist"
    assert labels["camera:stay_above_ground"] == "Stay above ground"
    assert labels["camera:view"] == "Standard view"
    assert labels["camera:lens_type"] == "Lens"
    assert labels["camera:lens_unit"] == "Lens unit"
    assert labels["camera:focal_length"] == "Focal length"
    assert labels["camera:shift_x"] == "Shift X"
    assert labels["camera:shift_y"] == "Shift Y"
    assert tuple(label for _key, label in model.action_buttons) == (
        "Add camera",
        "Save",
        "Reset",
        "Delete camera",
    )
    assert model.full_buttons == (("camera:level_shift", "Level and estimate vertical shift"),)
    items = inspector.layout(model, 340.0, 2400.0, 2.0)
    button_keys = {item.key for item in items if item.kind == inspector.ITEM_BUTTON}
    for key in (
        "camera:add",
        "camera:save",
        "camera:reset",
        "camera:delete",
        "camera:level_shift",
    ):
        assert key in button_keys, (key, sorted(button_keys))
    choices = control_choices(model)
    assert choices["camera:select"][0][0] == "Free Camera"
    assert [item[0] for item in choices["camera:lens_type"]] == ["PERSP", "ORTHO", "PANO"]
    assert [item[0] for item in choices["camera:lens_unit"]] == ["MILLIMETERS", "FOV"]
    assert [item[0] for item in choices["camera:view"]] == [
        "front",
        "back",
        "right",
        "left",
        "top",
        "bottom",
        "iso",
    ]

    # Spherical controls write the camera matrix.
    lens_before = float(free.data.lens)
    assert camera_inspector.apply_key(bpy.context, "camera:azimuth", value=-45.0)
    assert camera_inspector.apply_key(bpy.context, "camera:inclination", value=30.0)
    assert camera_inspector.apply_key(bpy.context, "camera:twist", value=15.0)
    assert camera_inspector.apply_key(bpy.context, "camera:distance", value=1200.0)
    values = builder.spherical_values(free, scene)
    _close(values["azimuth"], -45.0, 1e-3)
    _close(values["inclination"], 30.0, 1e-3)
    _close(values["twist"], 15.0, 1e-3)
    _close(values["distance"], 1.2, 1e-6)
    _close(free.data.lens, lens_before, 1e-9)

    # Stay above ground clamps negative inclination and changes the slider range.
    assert camera_inspector.apply_key(bpy.context, "camera:stay_above_ground", value=1.0)
    assert builder.stay_above_ground(free)
    assert camera_inspector.apply_key(bpy.context, "camera:inclination", value=-25.0)
    _close(builder.spherical_values(free, scene)["inclination"], 0.0, 1e-3)
    model = finish_inspector.build_model(bpy.context)
    inclination_control = next(c for c in model.controls if c.key == "camera:inclination")
    assert inclination_control.minimum == 0.0
    assert camera_inspector.apply_key(bpy.context, "camera:stay_above_ground", value=0.0)

    # Absolute mode: Position XYZ, Target XYZ and Keep view direction.
    assert camera_inspector.apply_key(bpy.context, "camera:mode", choice="ABSOLUTE")
    model = finish_inspector.build_model(bpy.context)
    absolute_keys = [c.key for c in model.controls]
    for key in (
        "camera:position_x",
        "camera:position_y",
        "camera:position_z",
        "camera:target_x",
        "camera:target_y",
        "camera:target_z",
        "camera:keep_view_direction",
    ):
        assert key in absolute_keys, (key, absolute_keys)
    target_before = _target(builder, free, scene)
    position = list(tuple(builder.matrix_of(free)[i][3] for i in range(3)))
    position[0] += 0.1
    assert camera_inspector.apply_key(bpy.context, "camera:position_x", value=position[0] * 1000.0)
    new_position = tuple(builder.matrix_of(free)[i][3] for i in range(3))
    _close(new_position[0], position[0], 1e-5)
    assert _length(Vector(_target(builder, free, scene)) - Vector(target_before)) <= 1e-5
    forward = core.forward_from_matrix(builder.matrix_of(free))
    assert _angle_deg(forward, Vector(target_before) - Vector(new_position)) < 0.01

    assert camera_inspector.apply_key(bpy.context, "camera:keep_view_direction", value=1.0)
    assert builder.keep_view_direction(free)
    matrix_before = builder.matrix_of(free)
    distance_before = builder.get_distance(free, scene)
    position = list(tuple(matrix_before[i][3] for i in range(3)))
    position[1] += 0.05
    assert camera_inspector.apply_key(bpy.context, "camera:position_y", value=position[1] * 1000.0)
    matrix_after = builder.matrix_of(free)
    for row_before, row_after in zip(
        core.axes_from_matrix(matrix_before), core.axes_from_matrix(matrix_after), strict=True
    ):
        _assert_matrix_close([row_before], [row_after])
    _close(builder.get_distance(free, scene), distance_before, 1e-9)
    _close(builder.matrix_of(free)[1][3], position[1], 1e-5)
    # Editing the target re-aims the camera at it, keeping the position.
    new_target = (0.1, -0.1, 0.15)
    assert camera_inspector.apply_key(bpy.context, "camera:target_x", value=new_target[0] * 1000.0)
    assert camera_inspector.apply_key(bpy.context, "camera:target_y", value=new_target[1] * 1000.0)
    assert camera_inspector.apply_key(bpy.context, "camera:target_z", value=new_target[2] * 1000.0)
    position_after = tuple(builder.matrix_of(free)[i][3] for i in range(3))
    forward = core.forward_from_matrix(builder.matrix_of(free))
    angle = _angle_deg(forward, Vector(new_target) - Vector(position_after))
    assert angle < 0.01, angle
    assert camera_inspector.apply_key(bpy.context, "camera:mode", choice="SPHERICAL")

    # Lens: Perspective / Orthographic / Panoramic with equirectangular Cycles panorama.
    assert camera_inspector.apply_key(bpy.context, "camera:lens_type", choice="ORTHO")
    assert free.data.type == "ORTHO"
    assert camera_inspector.apply_key(bpy.context, "camera:lens_type", choice="PANO")
    assert free.data.type == "PANO" and free.data.panorama_type == "EQUIRECTANGULAR"
    model = finish_inspector.build_model(bpy.context)
    lens_control = next(c for c in model.controls if c.key == "camera:lens_type")
    assert lens_control.text == "Panoramic"
    assert camera_inspector.apply_key(bpy.context, "camera:lens_type", choice="PERSP")
    assert free.data.type == "PERSP"

    # Focal length <-> Field of view via lens_unit, clamped 8-300 mm.
    assert camera_inspector.apply_key(bpy.context, "camera:focal_length", value=50.0)
    assert camera_inspector.apply_key(bpy.context, "camera:lens_unit", choice="FOV")
    assert free.data.lens_unit == "FOV"
    model = finish_inspector.build_model(bpy.context)
    fov_control = next(c for c in model.controls if c.key == "camera:fov")
    assert fov_control.label == "Field of view"
    assert all(c.key != "camera:focal_length" for c in model.controls)
    assert camera_inspector.apply_key(bpy.context, "camera:fov", value=30.0)
    _close(math.degrees(free.data.angle), 30.0, 1e-3)
    assert camera_inspector.apply_key(bpy.context, "camera:fov", value=0.01)
    _close(free.data.lens, 300.0, 1e-4)
    assert camera_inspector.apply_key(bpy.context, "camera:fov", value=179.0)
    _close(free.data.lens, 8.0, 1e-4)
    assert camera_inspector.apply_key(bpy.context, "camera:lens_unit", choice="MILLIMETERS")
    assert camera_inspector.apply_key(bpy.context, "camera:focal_length", value=1000.0)
    _close(free.data.lens, 300.0, 1e-4)
    assert camera_inspector.apply_key(bpy.context, "camera:focal_length", value=1.0)
    _close(free.data.lens, 8.0, 1e-4)
    assert camera_inspector.apply_key(bpy.context, "camera:focal_length", value=50.0)
    assert free.data.lens_unit == "MILLIMETERS"
    _close(free.data.lens, 50.0, 1e-4)

    # Shift X / Shift Y are clamped to [-2, 2] and read back in the panel.
    assert camera_inspector.apply_key(bpy.context, "camera:shift_x", value=9.0)
    assert camera_inspector.apply_key(bpy.context, "camera:shift_y", value=-9.0)
    _close(free.data.shift_x, 2.0)
    _close(free.data.shift_y, -2.0)
    assert camera_inspector.apply_key(bpy.context, "camera:shift_x", value=0.04)
    assert camera_inspector.apply_key(bpy.context, "camera:shift_y", value=-0.05)
    model = finish_inspector.build_model(bpy.context)
    shift_x_control = next(c for c in model.controls if c.key == "camera:shift_x")
    assert shift_x_control.text == "0.040"

    # Level and estimate vertical shift: inclination -> 0, target keeps its screen height.
    centre = (0.0, 0.0, 0.1)
    builder.set_camera_type(free, "PERSP")
    builder.set_lens(free, 55.0)
    builder.write_matrix(free, core.matrix_from_spherical(centre, 1.3, -55.0, 32.0, 12.0))
    builder.set_distance(free, 1.3)
    free.data.shift_x = 0.0
    free.data.shift_y = 0.06
    bpy.context.view_layer.update()
    ndc_before = world_to_camera_view(scene, free, Vector(centre)).y
    position_before = tuple(builder.matrix_of(free)[i][3] for i in range(3))
    assert builder.spherical_values(free, scene)["inclination"] > 20.0
    assert camera_inspector.apply_key(bpy.context, "camera:level_shift")
    values = builder.spherical_values(free, scene)
    _close(values["inclination"], 0.0, 1e-3)
    position_after = tuple(builder.matrix_of(free)[i][3] for i in range(3))
    assert _length(Vector(position_after) - Vector(position_before)) <= 1e-6
    ndc_after = world_to_camera_view(scene, free, Vector(centre)).y
    _close(ndc_after, ndc_before, 1e-4)
    assert abs(float(free.data.shift_y)) > 1e-3

    # The same level + shift works for orthographic cameras.
    builder.set_camera_type(free, "ORTHO")
    free.data.ortho_scale = 1.5
    builder.write_matrix(free, core.matrix_from_spherical(centre, 1.5, -55.0, 24.0, 0.0))
    builder.set_distance(free, 1.5)
    free.data.shift_y = 0.0
    bpy.context.view_layer.update()
    ortho_before = world_to_camera_view(scene, free, Vector(centre)).y
    assert camera_inspector.apply_key(bpy.context, "camera:level_shift")
    _close(builder.spherical_values(free, scene)["inclination"], 0.0, 1e-3)
    ortho_after = world_to_camera_view(scene, free, Vector(centre)).y
    _close(ortho_after, ortho_before, 1e-4)
    builder.set_camera_type(free, "PERSP")

    # Panel buttons: Save, tumble -> (unsaved), Reset restores, Add/Lock/Delete work.
    model = finish_inspector.build_model(bpy.context)
    items = inspector.layout(model, 340.0, 2400.0, 2.0)
    button_items = {item.key: item for item in items if item.kind == inspector.ITEM_BUTTON}
    assert finish_inspector.activate_item(bpy.context, button_items["camera:save"])
    assert not builder.is_unsaved(free, scene)
    assert builder.tumble_camera(free, scene, 9.0, 3.0)
    model = finish_inspector.build_model(bpy.context)
    assert "(unsaved)" in next(c for c in model.controls if c.key == "camera:select").text
    items = inspector.layout(model, 340.0, 2400.0, 2.0)
    button_items = {item.key: item for item in items if item.kind == inspector.ITEM_BUTTON}
    assert finish_inspector.activate_item(bpy.context, button_items["camera:reset"])
    assert not builder.is_unsaved(free, scene)
    assert finish_inspector.activate_item(bpy.context, button_items["camera:add"])
    assert scene.camera.name == "Camera 1"
    model = finish_inspector.build_model(bpy.context)
    lock_control = next(c for c in model.controls if c.key == "camera:locked")
    assert not lock_control.read_only
    items = inspector.layout(model, 340.0, 2400.0, 2.0)
    lock_row = next(item for item in items if item.key == "camera:locked")
    toggle_item = inspector.item_at(
        items, lock_row.rect[0] + 2.0, lock_row.rect[1] + 2.0
    )
    assert toggle_item is not None
    assert finish_inspector.activate_item(bpy.context, toggle_item)
    assert builder.is_locked(scene.camera)
    model = finish_inspector.build_model(bpy.context)
    assert next(c for c in model.controls if c.key == "camera:locked").value is True
    items = inspector.layout(model, 340.0, 2400.0, 2.0)
    button_items = {item.key: item for item in items if item.kind == inspector.ITEM_BUTTON}
    assert finish_inspector.activate_item(bpy.context, button_items["camera:delete"])
    assert scene.camera.name == "Free Camera"


def _projected_bbox(scene, camera, objects):
    points = []
    for obj in objects:
        matrix = obj.matrix_world
        for corner in obj.bound_box:
            points.append(matrix @ Vector(corner))
    xs = []
    ys = []
    for point in points:
        co = world_to_camera_view(scene, camera, point)
        xs.append(float(co.x))
        ys.append(float(co.y))
    return min(xs), max(xs), min(ys), max(ys)


def test_criterion_6_free_camera_and_set_target_part_frame_the_sample_product() -> None:
    """The sample product fills the camera frame after Free camera init and target Part."""
    result = bpy.ops.wm.open_mainfile(filepath=str(ADDON_TEMPLATE / "startup.blend"))
    assert result == {"FINISHED"}
    scene = bpy.context.scene
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    builder = _mod("ui.camera_builder")
    core = _core()
    lighting_builder = _mod("ui.lighting_builder")
    free = bpy.data.objects.get(core.FREE_CAMERA_NAME)
    assert builder.is_camera(free)
    scene.camera = free
    bpy.context.view_layer.update()
    parts = lighting_builder.model_mesh_objects(scene)
    names = sorted(obj.name for obj in parts)
    assert names == ["Speaker Body", "Speaker Driver", "Speaker Tweeter"], names

    # The backdrop floor must not be measured as model geometry.
    bounds = lighting_builder.model_bounds(scene)
    assert max(bounds["dims"]) <= 0.25, bounds["dims"]
    assert builder.get_distance(free, scene) < 2.0, builder.get_distance(free, scene)

    x0, x1, y0, y1 = _projected_bbox(scene, free, parts)
    coverage = y1 - y0
    assert coverage >= 0.25, ("Free camera coverage", coverage, (y0, y1))
    assert y0 >= -1.0e-3 and y1 <= 1.0 + 1.0e-3, ("Free camera clipping", y0, y1)

    # Set camera target -> Part keeps the camera position and the product well framed.
    before_position = tuple(builder.matrix_of(free)[i][3] for i in range(3))
    resolved = builder.resolve_target(scene, "PART", object_name="Speaker Body")
    assert resolved is not None
    assert builder.set_camera_target(free, scene, resolved[0]) is not None
    after_position = tuple(builder.matrix_of(free)[i][3] for i in range(3))
    assert _length(Vector(after_position) - Vector(before_position)) <= 1e-6
    bpy.context.view_layer.update()
    x0, x1, y0, y1 = _projected_bbox(scene, free, parts)
    coverage_part = y1 - y0
    assert coverage_part >= 0.25, ("Set target Part coverage", coverage_part, (y0, y1))
    assert y0 >= -1.0e-3 and y1 <= 1.0 + 1.0e-3, ("Set target Part clipping", y0, y1)

    # Add camera duplicates the active camera's framing.
    added = builder.add_camera(scene, context=bpy.context)
    assert added is not None and added.name == "Camera 1"
    bpy.context.view_layer.update()
    x0, x1, y0, y1 = _projected_bbox(scene, added, parts)
    coverage_added = y1 - y0
    assert coverage_added >= 0.25, ("Add camera coverage", coverage_added, (y0, y1))
    print(
        "[camera] sample product frame coverage:",
        f"free={coverage:.3f}",
        f"part={coverage_part:.3f}",
        f"added={coverage_added:.3f}",
        f"distance={builder.get_distance(free, scene):.3f} m",
    )


def test_criterion_5_stock_compat_named_saved_locked_cameras() -> None:
    core = _core()
    temp = __import__("pathlib").Path(tempfile.mkdtemp(prefix="plinth-camera-compat-"))
    try:
        fixture = temp / "camera_cameras.blend"
        result = compat.run_plinth(
            None,
            "plinth_camera_fixture.py",
            str(fixture),
            module=MODULE,
            blender=blender_binary(),
            timeout=600.0,
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert "Traceback" not in output, output
        data = compat.parse_json(result)
        assert data["scene_camera"] == "Camera 1", data["scene_camera"]
        assert data["free_camera"] == "Free Camera"
        assert data["drivers"] == [], data["drivers"]
        assert "Free Camera" in data["collection_cameras"]
        states = data["cameras"]
        assert states["Camera 1"]["locked"] is True
        assert states["Camera 1"]["saved"] is True and states["Camera 1"]["unsaved"] is False
        assert states["Camera 2"]["locked"] is False
        assert states["Camera 2"]["saved"] is True and states["Camera 2"]["unsaved"] is False
        assert states["Camera 3"]["saved"] is True and states["Camera 3"]["unsaved"] is True
        assert states["Free Camera"]["locked"] is False

        stock_result = compat.run_stock(
            fixture, "stock_camera_check.py", blender=blender_binary(), timeout=300.0
        )
        stock_output = (stock_result.stdout or "") + "\n" + (stock_result.stderr or "")
        assert "Traceback" not in stock_output, stock_output
        stock = compat.parse_json(stock_result)
        assert stock["plinth_loaded"] is False
        assert stock["scene_camera"] == "Camera 1"
        assert stock["drivers"] == []
        assert stock["collection_cameras"] == data["collection_cameras"]
        for name, expected in states.items():
            actual = stock["cameras"][name]
            for key in ("type", "sensor_fit", "lens_unit", "panorama_type"):
                assert actual[key] == expected[key], (name, key, actual[key], expected[key])
            for key in (
                "lens",
                "ortho_scale",
                "shift_x",
                "shift_y",
                "sensor_width",
                "sensor_height",
                "target_distance",
            ):
                _close(actual[key], expected[key], 1e-5)
            _assert_matrix_close(actual["matrix"], expected["matrix"], 1e-5)
            assert actual["plinth_locked"] is expected["locked"], name
            assert actual["lock_location"] == expected["lock_location"], name
            assert actual["lock_rotation"] == expected["lock_rotation"], name
            assert actual["parent"] is None, name
            assert actual["constraints"] == 0, name
            assert actual["modifiers"] == 0, name
            assert actual["animation"] is False, name
            assert (actual["saved_state"] is not None) is expected["saved"], name
            if expected["saved_state"] is not None:
                assert core.snapshot_matches(
                    actual["saved_state"], expected["saved_state"], tolerance=1e-5
                ), name
            for dof_key in ("use_dof", "focus_distance", "aperture_fstop"):
                if dof_key == "use_dof":
                    assert actual["dof"][dof_key] == expected["dof"][dof_key], name
                else:
                    _close(actual["dof"][dof_key], expected["dof"][dof_key], 1e-5)
        metrics = compat.render_compare(
            fixture,
            fixture,
            a_runner="stock",
            b_runner="plinth_studio",
            blender=blender_binary(),
            out_dir=temp / "renders",
        )
        compat.assert_render_match(metrics)
        print(
            "[camera] stock compat: named, saved and locked cameras open with the same "
            "scene.camera, matrices and lens; "
            f"MAE={metrics['mae_percent']:.4f}% p99={metrics['p99_percent']:.4f}%"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)

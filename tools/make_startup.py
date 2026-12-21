#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the Plinth Studio app template's ``startup.blend`` headlessly.

Run inside headless Blender::

    blender -b --factory-startup --python tools/make_startup.py

The generated file is the Stage 01 Studio shell: four 3D Viewport areas built by splitting the
seed's single viewport (centre live Cycles view, left Library, right Inspector, bottom
Shots/Variants strip); one workspace and screen named "Studio"; a generated sample product
(rounded-box speaker with a cylinder driver) and camera; Cycles rendered shading, OIDN
denoising, adaptive sampling, 1024 viewport samples, Khronos PBR Neutral, EV 0, metric
millimetres; and Blender's bundled CC0 ``studiolights/world/studio.exr`` Studio Backdrop.

Why a seed file: in Blender 5.2.6 ``screen.area_close`` and ``screen.area_join`` recurse forever
in background mode (``-b``; the hidden window is 0x0), while ``screen.area_split`` works.
``tools/startup_seed.blend`` is a minimal normal single-viewport screen created once with
Blender 5.2.6 in the GUI. The layout is built only by repeatedly splitting that original
viewport area (newly created areas have zero size in a headless window, so the original area is
split three times); areas are never closed, joined or fullscreened.

Never hand-edit a committed ``startup.blend``. Change this script and run ``make startup``.
"""

from __future__ import annotations

import argparse
import math
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ADDON_DIR = REPO_ROOT / "addon"
ADDON_TEMPLATE_DIR = ADDON_DIR / "plinth" / "app_template" / "plinth_studio"
MIRROR_TEMPLATE_DIR = REPO_ROOT / "app_template" / "plinth_studio"
DEFAULT_OUTPUT = ADDON_TEMPLATE_DIR / "startup.blend"
SEED_FILE = Path(__file__).resolve().parent / "startup_seed.blend"
LAYOUT_ASSET = ADDON_DIR / "plinth" / "assets" / "factory_layout.blend"
TEMPLATE_NAME = "Studio"

# Fractions of the seed viewport. Splitting the original area three times yields
# [centre, bottom, left, right] in the saved screen's areas order.
BOTTOM_FRACTION = 0.13
LEFT_FRACTION = 0.20
RIGHT_FRACTION = 0.20

# Stage 01b task workspaces (requirement 10): name, task key, bottom/left/right fractions and
# the centre editor. Each gets its own panel sizes; Graph swaps the centre viewport for
# Blender's own Shader Editor and turns the left dock into a small live preview.
TASK_WORKSPACES = (
    ("Set up", "setup", 0.13, 0.24, 0.20, "VIEW_3D"),
    ("Finishes", "finishes", 0.12, 0.26, 0.24, "VIEW_3D"),
    ("Lighting", "lighting", 0.12, 0.24, 0.26, "VIEW_3D"),
    ("Shots & Output", "shots", 0.20, 0.20, 0.20, "VIEW_3D"),
    ("Graph", "graph", 0.13, 0.18, 0.20, "NODE_EDITOR"),
)

SAMPLE_BODY_SIZE = (0.12, 0.08, 0.18)
SAMPLE_BODY_CENTRE_Z = SAMPLE_BODY_SIZE[2] / 2.0
SAMPLE_VIEW_TARGET = (0.0, 0.0, 0.095)
SAMPLE_CAMERA_LOCATION = (0.42, -0.72, 0.30)


def _ensure_addon_path() -> None:
    addon_path = str(ADDON_DIR)
    if addon_path not in sys.path:
        sys.path.insert(0, addon_path)


def _studio_defaults_module():
    """Import the add-on's defaults adapter inside Blender."""
    _ensure_addon_path()
    from plinth.ui import defaults

    return defaults


def _studio_core():
    _ensure_addon_path()
    from plinth.core import studio as studio_core

    return studio_core


def _split_area(bpy, screen, window, area, direction: str, factor: float) -> None:
    before = len(screen.areas)
    with bpy.context.temp_override(window=window, screen=screen, area=area):
        result = bpy.ops.screen.area_split(direction=direction, factor=factor)
    if result != {"FINISHED"} or len(screen.areas) != before + 1:
        raise RuntimeError(
            f"screen.area_split({direction!r}, {factor}) did not split: {result}, "
            f"{before} -> {len(screen.areas)} areas"
        )


def _build_studio_layout(
    bpy,
    screen,
    workspace,
    name: str,
    bottom_fraction: float = BOTTOM_FRACTION,
    left_fraction: float = LEFT_FRACTION,
    right_fraction: float = RIGHT_FRACTION,
) -> tuple[object, object]:
    """Split a single-viewport screen into centre, bottom, left and right areas."""
    window = bpy.context.window or bpy.context.window_manager.windows[0]
    original = screen.areas[0]
    _split_area(bpy, screen, window, original, "HORIZONTAL", bottom_fraction)
    _split_area(bpy, screen, window, original, "VERTICAL", left_fraction)
    # The original area keeps the larger side: after the left split it is the remaining
    # (1 - left_fraction) width. Choose the factor so the new right area gets right_fraction.
    remaining = 1.0 - left_fraction
    right_factor = 1.0 - (right_fraction / remaining)
    _split_area(bpy, screen, window, original, "VERTICAL", right_factor)

    areas = list(screen.areas)
    if len(areas) != 4:
        raise RuntimeError(f"{name} layout must have 4 areas, got {len(areas)}")
    # Splitting the original area appends new areas: [centre(original), bottom, left, right].
    center, bottom, left, right = areas
    for area in (center, bottom, left, right):
        area.type = "VIEW_3D"
    screen.name = name
    workspace.name = name
    return screen, workspace


def _duplicate_workspace(bpy, source):
    """Duplicate a workspace (with its screen) using Blender's own workspace operator."""
    window = bpy.context.window or bpy.context.window_manager.windows[0]
    before = {workspace.name for workspace in bpy.data.workspaces}
    window.workspace = source
    screen = source.screens[0]
    area = screen.areas[0]
    with bpy.context.temp_override(window=window, screen=screen, area=area):
        result = bpy.ops.workspace.duplicate()
    if result != {"FINISHED"}:
        raise RuntimeError(f"workspace.duplicate failed for {source.name!r}: {result}")
    # In background mode window.workspace updates lazily; find the copy by name.
    new = [item for item in bpy.data.workspaces if item.name not in before]
    if len(new) != 1:
        raise RuntimeError(f"workspace.duplicate created {len(new)} workspaces")
    return new[0]


def _configure_task_screen(bpy, screen, workspace, task: str, centre_editor: str) -> None:
    """Configure one task workspace screen: editor types, viewport spaces and toolbar strip."""
    center, bottom, left, right = list(screen.areas)
    if centre_editor == "NODE_EDITOR":
        # Graph: Blender's own Shader Editor in the centre, live preview in the left corner.
        # Switch the editor type with a full window/screen/area/region context, exactly as the
        # Open graph escape hatch does, so Blender creates the Shader Editor space immediately.
        window = bpy.context.window or bpy.context.window_manager.windows[0]
        region = next((item for item in center.regions if item.type == "WINDOW"), None)
        with bpy.context.temp_override(window=window, screen=screen, area=center, region=region):
            center.type = "NODE_EDITOR"
        space = next(
            (item for item in center.spaces if item.type == "NODE_EDITOR"),
            center.spaces.active,
        )
        space.tree_type = "ShaderNodeTree"
        space.shader_type = "OBJECT"
        space.show_region_ui = False
        _configure_viewport_space(left.spaces.active, rendered=True)
        _setup_camera_view(left.spaces.active)
        for area in (bottom, right):
            _configure_viewport_space(area.spaces.active, rendered=False)
    else:
        _configure_viewport_space(center.spaces.active, rendered=True)
        _setup_camera_view(center.spaces.active)
        for area in (bottom, left, right):
            _configure_viewport_space(area.spaces.active, rendered=False)
    # The toolbar strip (Stage 01b requirement 11) draws in the centre viewport's header.
    for item in center.spaces:
        if item.type in {"VIEW_3D", "NODE_EDITOR"}:
            try:
                item.show_region_header = True
            except (AttributeError, TypeError):
                pass
    # The right dock shows Blender's own Properties sidebar (Stage 01b requirement 7).
    for item in right.spaces:
        if item.type == "VIEW_3D":
            try:
                item.show_region_ui = True
            except (AttributeError, TypeError):
                pass
    screen.show_statusbar = False


def _configure_viewport_space(space, *, rendered: bool) -> None:
    """Configure a Studio 3D Viewport space: no stock header/toolbar/gizmos/overlays."""
    space.shading.type = "RENDERED" if rendered else "SOLID"
    for flag in (
        "show_region_header",
        "show_region_tool_header",
        "show_region_toolbar",
        "show_region_ui",
        "show_region_asset_shelf",
        "show_region_hud",
    ):
        if hasattr(space, flag):
            try:
                setattr(space, flag, False)
            except (AttributeError, TypeError):
                pass
    overlay = getattr(space, "overlay", None)
    if overlay is not None:
        overlay.show_overlays = False
    space.show_gizmo = bool(rendered)
    if rendered:
        for flag in (
            "show_gizmo_navigate",
            "show_gizmo_context",
            "show_gizmo_tool",
            "show_gizmo_modifier",
            "show_gizmo_empty_image",
            "show_gizmo_empty_force_field",
            "show_gizmo_light_size",
            "show_gizmo_light_look_at",
            "show_gizmo_camera_lens",
            "show_gizmo_camera_dof_distance",
        ):
            if hasattr(space, flag):
                try:
                    setattr(space, flag, False)
                except (AttributeError, TypeError):
                    pass


def _setup_camera_view(space) -> None:
    """Point the centre viewport at the sample product from a three-quarter angle."""
    rv3d = getattr(space, "region_3d", None)
    if rv3d is None:
        return
    from mathutils import Vector

    target = Vector(SAMPLE_VIEW_TARGET)
    eye = Vector(SAMPLE_CAMERA_LOCATION)
    direction = target - eye
    rv3d.view_rotation = direction.to_track_quat("-Z", "Y")
    rv3d.view_location = target
    rv3d.view_distance = direction.length
    rv3d.view_perspective = "PERSP"


def _make_material(bpy, name: str, color: tuple[float, float, float, float], *, roughness: float):
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    tree = material.node_tree
    principled = tree.nodes.get("Principled BSDF") if tree else None
    if principled is not None:
        principled.inputs["Base Color"].default_value = color
        principled.inputs["Roughness"].default_value = roughness
    material.diffuse_color = color
    return material


def _link_mesh_object(bpy, scene, name: str, bm, material):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def _build_speaker(bpy, scene):
    """Create the generated sample product: a rounded-box speaker with cylinder drivers."""
    import bmesh
    from mathutils import Matrix

    shell = _make_material(bpy, "Speaker Shell", (0.52, 0.55, 0.58, 1.0), roughness=0.42)
    driver = _make_material(bpy, "Speaker Driver", (0.035, 0.038, 0.042, 1.0), roughness=0.32)
    floor_mat = _make_material(bpy, "Backdrop Floor", (0.30, 0.31, 0.32, 1.0), roughness=0.75)

    # Rounded box body: 120 x 80 x 180 mm, sitting on Z = 0.
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for vert in bm.verts:
        vert.co.x *= SAMPLE_BODY_SIZE[0]
        vert.co.y *= SAMPLE_BODY_SIZE[1]
        vert.co.z *= SAMPLE_BODY_SIZE[2]
    bmesh.ops.bevel(
        bm,
        geom=list(bm.verts) + list(bm.edges),
        offset=0.012,
        offset_type="OFFSET",
        segments=4,
        profile=0.5,
        affect="EDGES",
    )
    for vert in bm.verts:
        vert.co.z += SAMPLE_BODY_CENTRE_Z
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _link_mesh_object(bpy, scene, "Speaker Body", bm, shell)

    # Main cylinder driver and small tweeter on the front (-Y) face.
    for name, radius, depth, z_centre, y_centre in (
        ("Speaker Driver", 0.032, 0.012, 0.095, -0.044),
        ("Speaker Tweeter", 0.016, 0.006, 0.148, -0.042),
    ):
        bm = bmesh.new()
        bmesh.ops.create_cone(
            bm,
            cap_ends=True,
            cap_tris=False,
            segments=48,
            radius1=radius,
            radius2=radius,
            depth=depth,
        )
        bmesh.ops.rotate(
            bm,
            cent=(0.0, 0.0, 0.0),
            matrix=Matrix.Rotation(math.radians(90.0), 3, "X"),
            verts=bm.verts,
        )
        for vert in bm.verts:
            vert.co.y += y_centre
            vert.co.z += z_centre
        for face in bm.faces:
            face.smooth = len(face.verts) == 4
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        _link_mesh_object(bpy, scene, name, bm, driver)

    # Neutral studio floor so the HDRI produces a soft contact shadow.
    bm = bmesh.new()
    verts = [
        bm.verts.new((-2.5, -2.5, 0.0)),
        bm.verts.new((2.5, -2.5, 0.0)),
        bm.verts.new((2.5, 2.5, 0.0)),
        bm.verts.new((-2.5, 2.5, 0.0)),
    ]
    bm.faces.new(verts)
    floor = _link_mesh_object(bpy, scene, "Backdrop Floor", bm, floor_mat)
    floor.hide_select = True


def _build_camera(bpy, scene):
    from mathutils import Vector

    camera_data = bpy.data.cameras.new("Shot Camera")
    camera_data.lens = 55.0
    camera = bpy.data.objects.new("Shot Camera", camera_data)
    scene.collection.objects.link(camera)
    location = Vector(SAMPLE_CAMERA_LOCATION)
    target = Vector(SAMPLE_VIEW_TARGET)
    camera.location = location
    camera.rotation_euler = (target - location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    return camera


def build_startup(output: Path) -> None:
    """Build and save the startup file. Must be called inside Blender."""
    try:
        import bpy
    except ModuleNotFoundError as exc:  # pragma: no cover - exercised inside Blender only
        raise SystemExit(
            "tools/make_startup.py must run inside Blender, e.g. "
            "blender -b --factory-startup --python tools/make_startup.py"
        ) from exc

    if not SEED_FILE.is_file():
        raise RuntimeError(f"missing startup seed template: {SEED_FILE}")
    result = bpy.ops.wm.open_mainfile(filepath=str(SEED_FILE), load_ui=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open seed template {SEED_FILE}: {result}")

    if bpy.data.objects:
        bpy.data.batch_remove(ids=list(bpy.data.objects))

    workspaces = list(bpy.data.workspaces)
    screens = list(bpy.data.screens)
    if len(workspaces) != 1 or len(screens) != 1:
        raise RuntimeError(
            f"seed must have one workspace and one screen, got {len(workspaces)}/{len(screens)}"
        )
    workspace = workspaces[0]
    screen = screens[0]
    if screen.show_fullscreen or screen.is_temporary:
        raise RuntimeError("seed screen must be a normal (non-fullscreen) screen")
    if [area.type for area in screen.areas] != ["VIEW_3D"]:
        raise RuntimeError("seed screen must contain exactly one 3D Viewport area")
    if not any(region.type == "HEADER" for region in screen.areas[0].regions):
        raise RuntimeError("seed 3D Viewport must have a visible header")

    # Stage 01b task workspaces: each is a copy of the seed workspace's single-viewport screen,
    # split with its own panel fractions and named with Blender's own workspace duplicate.
    task_workspaces = []
    for task_name, task_key, task_bottom, task_left, task_right, centre_editor in TASK_WORKSPACES:
        copy = _duplicate_workspace(bpy, workspace)
        task_screen = copy.screens[0]
        _build_studio_layout(bpy, task_screen, copy, task_name, task_bottom, task_left, task_right)
        _configure_task_screen(bpy, task_screen, copy, task_key, centre_editor)
        task_workspaces.append(copy)

    # Build the Studio screen only by splitting the seed's original viewport.
    _build_studio_layout(bpy, screen, workspace, TEMPLATE_NAME)
    screen = bpy.data.screens[TEMPLATE_NAME]
    workspace = bpy.data.workspaces[TEMPLATE_NAME]
    if [item.name for item in workspace.screens] != [TEMPLATE_NAME]:
        raise RuntimeError("seed workspace must reference only the Studio screen")
    center, bottom, left, right = list(screen.areas)
    _configure_viewport_space(center.spaces.active, rendered=True)
    for area in (bottom, left, right):
        _configure_viewport_space(area.spaces.active, rendered=False)
    screen.show_statusbar = False
    _setup_camera_view(center.spaces.active)

    scene = bpy.context.scene
    defaults = _studio_defaults_module()
    # Bake CPU in the committed file for cross-OS determinism; template runtime detects GPU.
    defaults.apply_studio_defaults(scene, context=bpy.context, detect_gpu=False)
    # Pack the bundled CC0 studio HDRI so the generated file renders identically in stock Blender
    # on every OS (the runtime keeps resolving the installed datafile at open_studio time too).
    for image in bpy.data.images:
        try:
            if image.source == "FILE" and str(image.filepath).endswith("studio.exr"):
                image.pack()
        except Exception:  # noqa: BLE001
            pass
    _build_speaker(bpy, scene)
    _build_camera(bpy, scene)

    # Add the standard factory "Layout" workspace so the file is friendly in stock Blender.
    if not LAYOUT_ASSET.is_file():
        raise RuntimeError(f"missing factory Layout asset: {LAYOUT_ASSET}")
    with bpy.data.libraries.load(str(LAYOUT_ASSET), link=False) as (data_from, data_to):
        if "Layout" not in list(data_from.workspaces):
            raise RuntimeError("factory Layout asset contains no Layout workspace")
        data_to.workspaces = ["Layout"]
    if bpy.data.workspaces.get("Layout") is None:
        raise RuntimeError("could not append the factory Layout workspace")
    if bpy.context.window_manager.windows:
        for window in bpy.context.window_manager.windows:
            try:
                window.workspace = bpy.data.workspaces[TEMPLATE_NAME]
            except Exception:  # noqa: BLE001
                pass

    # Mark the generated startup as a Plinth file with the current schema version.
    from plinth.core import migrations
    from plinth.ui import plinth_props

    plinth_props.register()
    plinth_props.set_scene_schema_version(scene, migrations.CURRENT_SCHEMA_VERSION)

    # Open with nothing selected: the Inspector starts on "Scene", not a part.
    view_layer = bpy.context.view_layer
    for obj in view_layer.objects:
        obj.select_set(False)
    view_layer.objects.active = None

    # Deterministic output: no .blend1 backup files when regenerating in place.
    bpy.context.preferences.filepaths.save_version = 0
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output), check_existing=False)
    backup = output.with_suffix(output.suffix + "1")
    if backup.exists():
        backup.unlink()


def _template_files(template_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in template_dir.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    )


def mirror_template(output: Path, template_dir: Path, mirror_dir: Path) -> None:
    """Copy the template source and generated startup.blend to the dev mirror."""
    mirror_dir.mkdir(parents=True, exist_ok=True)
    template_dir = template_dir.resolve()
    mirror_dir = mirror_dir.resolve()
    source_files = _template_files(template_dir)
    for source in source_files:
        relative = source.relative_to(template_dir)
        destination = mirror_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    # Remove stale mirror files that no longer exist in the canonical template.
    expected = {path.relative_to(template_dir) for path in source_files}
    for stale in _template_files(mirror_dir):
        if stale.relative_to(mirror_dir) not in expected:
            stale.unlink()
    # If the output lives outside the canonical template dir, copy it explicitly.
    resolved_output = output.resolve()
    try:
        resolved_output.relative_to(template_dir)
    except ValueError:
        shutil.copyfile(resolved_output, mirror_dir / resolved_output.name)


def script_args(argv: list[str] | None = None) -> list[str]:
    if argv is not None:
        return argv
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--template-dir", type=Path, default=ADDON_TEMPLATE_DIR)
    parser.add_argument("--mirror-dir", type=Path, default=MIRROR_TEMPLATE_DIR)
    parser.add_argument("--no-mirror", action="store_true", help="do not update app_template/")
    args = parser.parse_args(script_args(argv))

    output = args.output.resolve()
    build_startup(output)
    print(f"Wrote {output}")
    if not args.no_mirror:
        mirror_template(output, args.template_dir, args.mirror_dir)
        print(f"Mirrored template to {args.mirror_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

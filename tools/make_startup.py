#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the Plinth Studio app template's ``startup.blend`` headlessly.

Run inside headless Blender::

    blender -b --factory-startup --python tools/make_startup.py

The generated file is the Stage 01b Studio shell: a top bar plus a left Library area, one
centre 3D Viewport (the only ``VIEW_3D``), a right column with the Scene Outliner on top (30%
height, fixed on every tab) and the Project Properties editor below it; one workspace and
screen named "Studio"; a
generated sample product (rounded-box speaker with a cylinder driver) and camera; Cycles
rendered shading, OIDN denoising, adaptive sampling, 1024 viewport samples, Khronos PBR
Neutral, EV 0, metric millimetres; and Blender's bundled CC0 ``studiolights/world/studio.exr``
Studio Backdrop.

The Library area is saved as an ``OUTLINER`` placeholder here: setting a headless area to the
Asset Browser (``ASSETS``/``FILE_BROWSER``) crashes or leaves its params unset in Blender 5.2.
``plinth.ui.screen_contract`` turns it into the real Asset Browser in the GUI.

Why a seed file: in Blender 5.2.6 ``screen.area_close`` and ``screen.area_join`` recurse forever
in background mode (``-b``; the hidden window is 1x1), while ``screen.area_split`` works.
``tools/startup_seed.blend`` is a minimal normal single-viewport screen created once with
Blender 5.2.6 in the GUI. The layout is built only from splits of the seed's original viewport
area; areas are never closed, joined or fullscreened. Newly created headless areas start with
zero size until a viewport space property is configured, so the split of the right column waits
until the first vertical splits have been materialised.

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

# Default widths at 1440 px: Library 432 px (30% of the window), Project 340 px, centre takes
# the rest. KeyShot gap G4: the Library keeps the Asset Browser catalog tree (~240 pt) plus
# the labelled category grid and at least two thumbnail columns at 1440x900 (smaller
# display_size in the Library contract).
LEFT_FRACTION = 0.30
RIGHT_FRACTION = 340.0 / 1440.0
# KeyShot layout (ui-v3): the Project column's Outliner (Scene tree) keeps a fixed 30% of the
# right column on every Project tab; Properties gets the lower 70%.
OUTLINER_FRACTION = 0.30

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


def _build_studio_layout(bpy) -> tuple[object, object]:
    """Split the seed viewport into centre, left Library, Outliner and Properties areas."""
    window = bpy.context.window
    screen = bpy.data.screens[0]
    original = screen.areas[0]
    _split_area(bpy, screen, window, original, "VERTICAL", LEFT_FRACTION)
    # The original area keeps the larger side: after the left split it is the remaining
    # (1 - LEFT_FRACTION) width. Choose the factor so the new right area gets RIGHT_FRACTION.
    remaining = 1.0 - LEFT_FRACTION
    right_factor = 1.0 - (RIGHT_FRACTION / remaining)
    _split_area(bpy, screen, window, original, "VERTICAL", right_factor)

    areas = list(screen.areas)
    if len(areas) != 3:
        raise RuntimeError(f"Studio layout must have 3 columns, got {len(areas)}")
    # Headless new areas have zero geometry until a viewport space is configured; materialise
    # the columns before splitting the right column horizontally.
    for area in areas:
        space = area.spaces.active
        if space is not None and space.type == "VIEW_3D":
            _configure_viewport_space(space, rendered=area is original)
    # Appended order is [centre (original), left, right].
    center, left, right = areas
    _split_area(bpy, screen, window, right, "HORIZONTAL", 1.0 - OUTLINER_FRACTION)

    areas = list(screen.areas)
    if len(areas) != 4:
        raise RuntimeError(f"Studio layout must have 4 areas, got {len(areas)}")
    for area in areas:
        space = area.spaces.active
        if space is not None and space.type == "VIEW_3D":
            _configure_viewport_space(space, rendered=area is original)
    # Appended order is [centre (original), left, Properties (right, bottom), Outliner (top)].
    center, left, properties, outliner = areas
    center.type = "VIEW_3D"
    left.type = "OUTLINER"  # placeholder until screen_contract turns it into ASSETS in the GUI
    outliner.type = "OUTLINER"
    properties.type = "PROPERTIES"
    screen.name = TEMPLATE_NAME
    workspace = bpy.data.workspaces[0]
    workspace.name = TEMPLATE_NAME
    return screen, workspace


def _configure_viewport_space(space, *, rendered: bool) -> None:
    """Configure a Studio 3D Viewport space per the area contract (layout-spec §1.1)."""
    space.shading.type = "RENDERED" if rendered else "SOLID"
    # Centre view: header (the Plinth toolbar strip) stays; tool header, tool shelf, N-panel
    # sidebar and asset shelf are hidden. The HUD flag is set at the end of build_startup:
    # in headless mode its RNA update callback crashes if set while the seed split is still
    # unlaid-out (without an area window context).
    for flag, value in (
        ("show_region_header", True),
        ("show_region_tool_header", False),
        ("show_region_toolbar", False),
        ("show_region_ui", False),
        ("show_region_asset_shelf", False),
    ):
        if hasattr(space, flag):
            try:
                setattr(space, flag, value)
            except (AttributeError, TypeError):
                pass
    overlay = getattr(space, "overlay", None)
    if overlay is not None:
        overlay.show_overlays = False
    space.show_gizmo = bool(rendered)
    if rendered:
        for flag in (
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


def _configure_outliner_space(space) -> None:
    """Scene Outliner defaults (spec §2.3): View Layer mode, eye and selectable columns."""
    if space is None or getattr(space, "type", None) != "OUTLINER":
        return
    space.display_mode = "VIEW_LAYER"
    for flag, value in (
        ("show_restrict_column_enable", False),
        ("show_restrict_column_select", True),
        ("show_restrict_column_hide", True),
        ("show_restrict_column_viewport", False),
        ("show_restrict_column_render", False),
        ("show_restrict_column_holdout", False),
        ("show_restrict_column_indirect_only", False),
        ("use_filter_object", True),
        ("use_filter_object_content", False),
        ("use_filter_children", False),
        ("use_filter_collection", True),
    ):
        if hasattr(space, flag):
            try:
                setattr(space, flag, value)
            except (AttributeError, TypeError):
                pass


def _configure_properties_space(space) -> None:
    """Project Properties defaults: the Scene tab context (nothing selected), unpinned."""
    if space is None or getattr(space, "type", None) != "PROPERTIES":
        return
    for attr, value in (("context", "SCENE"), ("use_pin_id", False)):
        if hasattr(space, attr):
            try:
                setattr(space, attr, value)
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
    rv3d.view_perspective = "CAMERA"


def _make_material(bpy, name: str, color: tuple[float, float, float, float], *, roughness: float):
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    tree = material.node_tree
    principled = tree.nodes.get("Principled BSDF") if tree else None
    if principled is not None:
        principled.inputs["Base Color"].default_value = color
        principled.inputs["Roughness"].default_value = roughness
    material.diffuse_color = color
    return material


def _ensure_template_collection(bpy, scene, name: str):
    """Top-level collection of the Plinth-created startup file (layout-spec §2.3)."""
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
    if collection.name not in scene.collection.children:
        scene.collection.children.link(collection)
    return collection


def _link_mesh_object(bpy, scene, name: str, bm, material, collection=None):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    target = collection if collection is not None else scene.collection
    target.objects.link(obj)
    return obj


def _build_speaker(bpy, scene):
    """Create the generated sample product: a rounded-box speaker with cylinder drivers."""
    import bmesh
    from mathutils import Matrix

    shell = _make_material(bpy, "Speaker Shell", (0.52, 0.55, 0.58, 1.0), roughness=0.42)
    driver = _make_material(bpy, "Speaker Driver", (0.035, 0.038, 0.042, 1.0), roughness=0.32)
    model = _ensure_template_collection(bpy, scene, "Model")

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
    _link_mesh_object(bpy, scene, "Speaker Body", bm, shell, model)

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
        _link_mesh_object(bpy, scene, name, bm, driver, model)



def _apply_clean_white(bpy, scene):
    """Stage 05c: the sample opens on the Clean white studio (flat ground, Free Camera)."""
    _ensure_addon_path()
    import plinth
    from plinth.ui import screen_contract

    # Registering in background applies the live screen contract to the Studio screen; the
    # committed file must keep the layout make_startup built, so skip that step here.
    apply_screens = screen_contract._apply_to_studio_screens
    screen_contract._apply_to_studio_screens = lambda *args, **kwargs: None
    try:
        plinth.register()
    finally:
        screen_contract._apply_to_studio_screens = apply_screens
    try:
        result = bpy.ops.plinth.apply_studio_preset(preset_id="clean_white")
        if result != {"FINISHED"}:
            raise RuntimeError(f"could not apply the Clean white preset: {result}")
        camera = bpy.data.objects.get("Free Camera")
        if camera is None:
            raise RuntimeError("Clean white preset did not create the Free Camera")
        scene.camera = camera
    finally:
        plinth.unregister()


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

    # Blender 5.2: SpaceProperties initialises its tab-context table from the active object
    # when the space is created. Without an active object the converted Properties area only
    # knows the Scene-level contexts; the saved file then rejects Object, Material and Data
    # in the GUI. Keep a temporary mesh active while the layout creates the Properties space.
    view_layer = bpy.context.view_layer
    anchor_mesh = bpy.data.meshes.new("_PlinthLayoutAnchor")
    anchor = bpy.data.objects.new("_PlinthLayoutAnchor", anchor_mesh)
    bpy.context.scene.collection.objects.link(anchor)
    anchor.select_set(True)
    view_layer.objects.active = anchor

    # Build the Studio screen only by splitting the seed's original viewport.
    _build_studio_layout(bpy)
    screen = bpy.data.screens[0]
    workspace = bpy.data.workspaces[0]
    if [item.name for item in workspace.screens] != [TEMPLATE_NAME]:
        raise RuntimeError("seed workspace must reference only the Studio screen")
    center, left, properties, outliner = list(screen.areas)
    # Contract: the centre view shows its HUD region (Blender's "adjust last operation").
    # Its RNA update re-inits the area in headless mode, so set the viewport settings after.
    try:
        window = bpy.context.window
        with bpy.context.temp_override(window=window, screen=screen, area=center):
            center.spaces.active.show_region_hud = True
    except Exception:  # noqa: BLE001
        pass
    _configure_viewport_space(center.spaces.active, rendered=True)
    _configure_outliner_space(left.spaces.active)
    _configure_outliner_space(outliner.spaces.active)
    _configure_properties_space(properties.spaces.active)
    screen.show_statusbar = False
    _setup_camera_view(center.spaces.active)
    # Blender 5.2: a Properties area converted from a split viewport keeps the old VIEW_3D
    # space in ``area.spaces``; a file saved with that stale space reloads with the
    # Properties ``space.context`` enum restricted to the Scene-level contexts (Object,
    # Material and Data are rejected). ``screen.spacedata_cleanup`` drops the unused spaces
    # from every area so each keeps only its active space; run it before saving.
    if bpy.context.window is not None:
        for area in screen.areas:
            with bpy.context.temp_override(
                window=bpy.context.window, screen=screen, area=area
            ):
                bpy.ops.screen.spacedata_cleanup()
    bpy.data.objects.remove(anchor, do_unlink=True)
    if anchor_mesh.users == 0:
        bpy.data.meshes.remove(anchor_mesh)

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
    _apply_clean_white(bpy, scene)
    # Unregistering the add-on restores stock viewport chrome; re-apply the Studio settings.
    _configure_viewport_space(center.spaces.active, rendered=True)
    _setup_camera_view(center.spaces.active)
    screen.show_statusbar = False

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

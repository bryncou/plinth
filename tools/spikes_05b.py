# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive the real GUI Blender 5.2 through the Stage 05b Step 0 spikes.

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` directory whose
saved ``userpref.blend`` has ``show_splash = False`` (do not pass ``--factory-startup``, which
would ignore those preferences)::

    BLENDER_USER_RESOURCES=<temp user dir> \
        /Applications/Blender.app/Contents/MacOS/Blender --python tools/spikes_05b.py

The three spikes from the Stage 05b prompt:

1. Ground shadows on an opaque background: a shadow-catcher ground with ``film_transparent``
   off against (a) the HDRI, (b) a colour and (c) a backplate, in the live viewport and F12,
   plus a compositor shadow-tint test (Environment pass x tinted Shadow Catcher pass).
2. Viewport compositor with Cycles: Stage 05's LightMix tree plus test Color Balance,
   Hue/Saturation and Glare (Bloom) nodes, with ``shading.use_compositor = 'CAMERA'`` on the
   GPU; screenshots off/on, redraw timings, noise after a fixed settle time and F12 times.
3. Projection dome: a hemisphere with a flat floor (radius = Size, floor at Height) with the
   emission HDRI looked up by direction from the dome centre, visible to camera and glossy
   rays only, compared with the plain world from the same camera.

Screenshots and F12 renders go to ``handback/img/STAGE-05b/`` (override with
``PLINTH_SPIKE_SHOTS``); progress goes to ``/tmp/spikes_05b.log`` (``PLINTH_SPIKE_LOG``).
"""

from __future__ import annotations

import math
import os
import time
import traceback
from pathlib import Path

import bpy

MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
REPO = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd())).resolve()
SHOTS = Path(
    os.environ.get("PLINTH_SPIKE_SHOTS", str(REPO / "handback" / "img" / "STAGE-05b"))
)
LOG = Path(os.environ.get("PLINTH_SPIKE_LOG", "/tmp/spikes_05b.log"))
HDRI = (
    Path(bpy.utils.system_resource("DATAFILES")) / "studiolights" / "world" / "studio.exr"
)


def log(*args) -> None:
    text = " ".join(str(arg) for arg in args)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(text + "\n")


def window():
    return bpy.context.window_manager.windows[0]


def view3d_area():
    areas = [area for area in window().screen.areas if area.type == "VIEW_3D"]
    return max(areas, key=lambda area: area.width * area.height)


class Ctx:
    """temp_override around the window (and optionally an area + its WINDOW region)."""

    def __init__(self, area=None):
        self.area = area

    def __enter__(self):
        win = window()
        overrides = {"window": win, "scene": win.scene, "view_layer": win.view_layer}
        self._cm = bpy.context.temp_override(**overrides)
        self._cm.__enter__()
        self._cm2 = None
        if self.area is not None:
            region = next(r for r in self.area.regions if r.type == "WINDOW")
            self._cm2 = bpy.context.temp_override(
                **overrides, area=self.area, region=region
            )
            self._cm2.__enter__()
        return bpy.context

    def __exit__(self, *exc):
        if self._cm2 is not None:
            self._cm2.__exit__(*exc)
        self._cm.__exit__(*exc)
        return False


def redraw() -> None:
    with Ctx():
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception as exc:  # noqa: BLE001
            log("redraw failed", repr(exc))


def shot(name: str) -> Path:
    redraw()
    redraw()
    path = SHOTS / name
    with Ctx():
        result = bpy.ops.screen.screenshot(filepath=str(path))
    size = path.stat().st_size if path.is_file() else None
    log("SHOT", name, result, size)
    assert path.is_file() and size, path
    return path


# ---------------------------------------------------------------------------
# Scene helpers


def clear_scene() -> None:
    scene = window().scene
    for obj in list(bpy.data.objects):
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except Exception:  # noqa: BLE001
            pass
    for collection in (
        list(bpy.data.meshes),
        list(bpy.data.materials),
        list(bpy.data.lights),
        list(bpy.data.cameras),
        list(bpy.data.worlds),
        list(bpy.data.images),
        list(bpy.data.node_groups),
        list(bpy.data.collections),
    ):
        for item in list(collection):
            if getattr(item, "users", 0) == 0:
                try:
                    collection.remove(item)
                except Exception:  # noqa: BLE001
                    pass
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 320
    scene.render.resolution_y = 240
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.use_compositing = False
    scene.compositing_node_group = None
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.cycles.samples = 64
    scene.cycles.use_denoising = False
    scene.cycles.preview_samples = 48
    scene.cycles.use_preview_denoising = True
    configure_gpu(scene)


def configure_gpu(scene) -> None:
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.refresh_devices()
        devices = list(prefs.devices)
        found = False
        for device in devices:
            device.use = device.type == "METAL"
            found = found or device.type == "METAL"
        scene.cycles.device = "GPU" if found else "CPU"
        log("GPU", found, [(d.name, d.type, d.use) for d in devices])
    except Exception as exc:  # noqa: BLE001
        log("GPU_FAILED", repr(exc))
        scene.cycles.device = "CPU"


def add_cube(size: float = 0.06) -> object:
    bpy.ops.mesh.primitive_cube_add(size=size, location=(0.0, 0.0, size * 0.5))
    obj = bpy.context.active_object
    obj.name = "Product"
    material = bpy.data.materials.new("Product Material")
    material.use_nodes = True
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.7, 0.7, 0.7, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.45
    obj.data.materials.append(material)
    return obj


def add_ground(catcher: bool = True, size: float = 4.0) -> object:
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0.0, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = "Ground"
    obj.is_shadow_catcher = catcher
    if not catcher:
        material = bpy.data.materials.new("Ground Material")
        material.use_nodes = True
        bsdf = material.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.6, 0.6, 0.6, 1.0)
        obj.data.materials.append(material)
    return obj


def add_camera() -> object:
    scene = window().scene
    data = bpy.data.cameras.new("Camera")
    data.lens = 50.0
    cam = bpy.data.objects.new("Camera", data)
    scene.collection.objects.link(cam)
    cam.location = (0.0, -0.55, 0.22)
    cam.rotation_euler = (math.radians(72.0), 0.0, 0.0)
    scene.camera = cam
    return cam


def add_area_light() -> object:
    from mathutils import Vector

    scene = window().scene
    data = bpy.data.lights.new("Key", "AREA")
    data.energy = 30.0
    data.size = 0.3
    light = bpy.data.objects.new("Key", data)
    scene.collection.objects.link(light)
    light.location = (-0.4, -0.4, 0.6)
    light.rotation_euler = (
        Vector((0.0, 0.0, 0.03)) - Vector(light.location)
    ).to_track_quat("-Z", "Y").to_euler()
    return light


def make_world(mode: str) -> object:
    import numpy as np

    world = bpy.data.worlds.new(f"World {mode}")
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputWorld")
    background = tree.nodes.new("ShaderNodeBackground")
    tree.links.new(background.outputs[0], output.inputs["Surface"])
    if mode == "hdri":
        env = tree.nodes.new("ShaderNodeTexEnvironment")
        env.name = "Backdrop HDRI"
        env.image = bpy.data.images.load(str(HDRI))
        background.inputs["Strength"].default_value = 0.6
        tree.links.new(env.outputs[0], background.inputs["Color"])
    elif mode == "colour":
        background.inputs["Color"].default_value = (0.35, 0.5, 0.7, 1.0)
    elif mode == "backplate":
        image = bpy.data.images.new("Backplate", width=64, height=48)
        pixels = np.zeros((48, 64, 4), dtype=np.float32)
        pixels[..., 0] = np.linspace(0.85, 0.2, 64)[None, :]
        pixels[..., 1] = np.linspace(0.35, 0.75, 48)[:, None]
        pixels[..., 2] = 0.4
        pixels[..., 3] = 1.0
        image.pixels.foreach_set(pixels.ravel())
        image.pack()
        coords = tree.nodes.new("ShaderNodeTexCoord")
        texture = tree.nodes.new("ShaderNodeTexImage")
        texture.image = image
        tree.links.new(coords.outputs["Window"], texture.inputs["Vector"])
        tree.links.new(texture.outputs["Color"], background.inputs["Color"])
    else:
        raise ValueError(mode)
    window().scene.world = world
    return world


def viewport_rendered(use_compositor: str = "DISABLED") -> None:
    area = view3d_area()
    space = area.spaces.active
    space.shading.type = "RENDERED"
    try:
        space.shading.use_scene_lights = True
        space.shading.use_scene_world = True
    except Exception:  # noqa: BLE001
        pass
    space.shading.use_compositor = use_compositor
    rv3d = space.region_3d
    rv3d.view_perspective = "CAMERA"
    try:
        space.overlay.show_overlays = False
    except Exception:  # noqa: BLE001
        pass


def render_still(name: str) -> Path:
    scene = window().scene
    path = SHOTS / name
    scene.render.filepath = str(path)
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    started = time.monotonic()
    with Ctx():
        result = bpy.ops.render.render("EXEC_DEFAULT", write_still=True)
    elapsed = time.monotonic() - started
    size = path.stat().st_size if path.is_file() else 0
    log(
        "RENDER", name, result, f"{elapsed:.2f}s", size,
        "samples", scene.cycles.samples, "device", scene.cycles.device,
    )
    assert result == {"FINISHED"} and size, result
    return path


# ---------------------------------------------------------------------------
# Steps


STEPS: list = []
STATE: dict = {}
_INDEX = [0]


def step(func):
    STEPS.append(func)
    return func


def add_settle(name: str, ticks: int):
    """Register a step that redraws ``ticks`` timer rounds, then screenshots."""

    def start():
        STATE["wait_shot"] = [name, ticks]

    start.__name__ = f"settle_{name}"
    STEPS.append(start)


@step
def s_warm_up():
    log("ENABLE", bpy.ops.preferences.addon_enable(module=MODULE))
    try:
        bpy.context.preferences.view.show_splash = False
    except Exception:  # noqa: BLE001
        pass
    log(
        "WINDOWS",
        len(bpy.context.window_manager.windows),
        [win.screen.name for win in bpy.context.window_manager.windows],
        "show_splash",
        bpy.context.preferences.view.show_splash,
    )


# --- Spike 1 ---------------------------------------------------------------


def _spike1_scene(mode: str):
    clear_scene()
    add_cube()
    add_ground(catcher=True)
    add_camera()
    add_area_light()
    make_world(mode)
    viewport_rendered("DISABLED")


for _mode in ("hdri", "colour", "backplate"):

    def _setup(mode=_mode):
        _spike1_scene(mode)
        STATE["spike1_mode"] = mode

    _setup.__name__ = f"spike1_setup_{_mode}"
    STEPS.append(_setup)
    add_settle(f"spike1_live_{_mode}.png", 12)
    STEPS.append(lambda mode=_mode: render_still(f"spike1_f12_{mode}.png"))


@step
def s_spike1_tint_compositor():
    """Shadow colour via the compositor: Environment pass x tinted Shadow Catcher pass."""
    _spike1_scene("colour")
    scene = window().scene
    view_layer = scene.view_layers[0]
    view_layer.cycles.use_pass_shadow_catcher = True
    view_layer.use_pass_environment = True
    tree = bpy.data.node_groups.new("PLINTH Ground Shadow", "CompositorNodeTree")
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    layers = tree.nodes.new("CompositorNodeRLayers")
    layers.name = "Render Layers"
    layers.scene = scene
    output = tree.nodes.new("NodeGroupOutput")
    scene.compositing_node_group = tree
    scene.render.use_compositing = False
    with Ctx():
        bpy.ops.render.render(write_still=False)
    layers.scene = scene
    log("SPIKE1_PASSES", [(o.name, o.type) for o in layers.outputs])
    shadow_pass = layers.outputs["Shadow Catcher"]
    environment = layers.outputs["Environment"]
    # s = 1 - P (shadow amount); tint_factor = 1 - s * (1 - tint)
    invert = tree.nodes.new("CompositorNodeInvert")
    invert.name = "Shadow amount"
    invert.inputs["Invert Color"].default_value = True
    invert.inputs["Invert Alpha"].default_value = False
    tree.links.new(shadow_pass, invert.inputs["Color"])
    tint = (0.45, 0.65, 1.0)
    multiply = tree.nodes.new("ShaderNodeMix")
    multiply.data_type = "RGBA"
    multiply.blend_type = "MULTIPLY"
    multiply.name = "Shadow tint amount"
    factor, a_in, b_in, out = None, None, None, None
    for sock in multiply.inputs:
        if sock.name == "Factor" and sock.type == "VALUE":
            factor = sock
        if sock.name == "A" and sock.type == "RGBA":
            a_in = sock
        if sock.name == "B" and sock.type == "RGBA":
            b_in = sock
    for sock in multiply.outputs:
        if sock.name == "Result" and sock.type == "RGBA":
            out = sock
    factor.default_value = 1.0
    tree.links.new(invert.outputs["Color"], a_in)
    b_in.default_value = (1.0 - tint[0], 1.0 - tint[1], 1.0 - tint[2], 1.0)
    invert2 = tree.nodes.new("CompositorNodeInvert")
    invert2.name = "Tint factor"
    invert2.inputs["Invert Color"].default_value = True
    invert2.inputs["Invert Alpha"].default_value = False
    tree.links.new(out, invert2.inputs["Color"])
    # Shadowed background = Environment * tint_factor (RGB multiply)
    bg_mul = tree.nodes.new("ShaderNodeMix")
    bg_mul.data_type = "RGBA"
    bg_mul.blend_type = "MULTIPLY"
    bg_mul.name = "Tinted background"
    bg_factor = bg_a = bg_b = bg_out = None
    for sock in bg_mul.inputs:
        if sock.name == "Factor" and sock.type == "VALUE":
            bg_factor = sock
        if sock.name == "A" and sock.type == "RGBA":
            bg_a = sock
        if sock.name == "B" and sock.type == "RGBA":
            bg_b = sock
    for sock in bg_mul.outputs:
        if sock.name == "Result" and sock.type == "RGBA":
            bg_out = sock
    bg_factor.default_value = 1.0
    tree.links.new(environment, bg_a)
    tree.links.new(invert2.outputs["Color"], bg_b)
    # Product over the tinted background
    over = tree.nodes.new("CompositorNodeAlphaOver")
    over.name = "Product over background"
    tree.links.new(bg_out, over.inputs["Background"])
    tree.links.new(layers.outputs["Image"], over.inputs["Foreground"])
    tree.links.new(over.outputs[0], output.inputs[0])
    scene.render.use_compositing = True
    scene.render.compositor_device = "GPU"
    viewport_rendered("CAMERA")


add_settle("spike1_live_tint.png", 12)
STEPS.append(lambda: render_still("spike1_f12_tint.png"))


# --- Spike 2 ---------------------------------------------------------------


def _spike2_scene():
    clear_scene()
    cube = add_cube()
    add_camera()
    for obj in list(window().scene.objects):
        obj.select_set(False)
    cube.select_set(True)
    bpy.context.view_layer.objects.active = cube
    with Ctx():
        log("APPLY_PRESET", bpy.ops.plinth.apply_studio_preset(preset_id="clean_white"))
    scene = window().scene
    tree = scene.compositing_node_group
    log(
        "LIGHTMIX_TREE",
        tree.name if tree else None,
        sorted(node.name for node in tree.nodes) if tree else None,
    )
    alpha_node = tree.nodes.get("Keep alpha") or next(
        (n for n in tree.nodes if n.bl_idname == "CompositorNodeSetAlpha"), None
    )
    output = tree.nodes.get("Composite") or next(
        (n for n in tree.nodes if n.bl_idname == "NodeGroupOutput"), None
    )
    for link in list(alpha_node.outputs[0].links):
        tree.links.remove(link)
    balance = tree.nodes.new("CompositorNodeColorBalance")
    balance.name = "Test Color Balance"
    balance.label = "Test Color Balance"
    balance.inputs["Color Gain"].default_value = (1.25, 1.0, 0.85, 1.0)
    hue_sat = tree.nodes.new("CompositorNodeHueSat")
    hue_sat.name = "Test Hue/Saturation"
    hue_sat.label = "Test Hue/Saturation"
    hue_sat.inputs["Saturation"].default_value = 1.5
    glare = tree.nodes.new("CompositorNodeGlare")
    glare.name = "Test Glare Bloom"
    glare.label = "Test Glare Bloom"
    glare.inputs["Type"].default_value = "Bloom"
    glare.inputs["Quality"].default_value = "High"
    glare.inputs["Threshold"].default_value = 0.8
    glare.inputs["Strength"].default_value = 0.9
    glare.inputs["Size"].default_value = 0.7
    tree.links.new(alpha_node.outputs[0], balance.inputs["Image"])
    tree.links.new(balance.outputs[0], hue_sat.inputs["Image"])
    tree.links.new(hue_sat.outputs[0], glare.inputs["Image"])
    tree.links.new(glare.outputs["Image"], output.inputs[0])
    writer = tree.nodes.get("LightMix passes")
    if writer is not None:
        writer.directory = "/tmp/plinth-spike-lightmix/"
    log("SPIKE2_TREE", [(n.name, n.bl_idname) for n in tree.nodes])
    scene.cycles.samples = 48
    scene.cycles.preview_samples = 48
    scene.render.resolution_x = 320
    scene.render.resolution_y = 240
    scene.render.compositor_device = "CPU"
    # apply_studio_preset turns F12 compositing on for LightMix; the "off" F12 must be
    # genuinely compositor-off so the pair isolates the test Color Balance/HueSat/Glare chain.
    scene.render.use_compositing = False
    viewport_rendered("DISABLED")


STEPS.append(_spike2_scene)
add_settle("spike2_live_compositor_off.png", 14)
STEPS.append(lambda: render_still("spike2_f12_compositor_off.png"))


@step
def s_spike2_compositor_on():
    scene = window().scene
    viewport_rendered("CAMERA")
    scene.render.use_compositing = True
    log(
        "SPIKE2_ON",
        "compositor_device", scene.render.compositor_device,
        "use_compositor", view3d_area().spaces.active.shading.use_compositor,
        "device", scene.cycles.device,
    )


add_settle("spike2_live_compositor_on.png", 14)
STEPS.append(lambda: render_still("spike2_f12_compositor_on.png"))


@step
def s_spike2_timings():
    """Redraw timings and F12 samples/s with the viewport compositor off and on."""
    scene = window().scene
    results = {}
    for mode in ("DISABLED", "CAMERA"):
        viewport_rendered(mode)
        redraw()
        started = time.monotonic()
        with Ctx():
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=8)
        results[mode] = time.monotonic() - started
    log("SPIKE2_REDRAW_8", {k: round(v, 3) for k, v in results.items()})
    for compositor in (False, True):
        scene.render.use_compositing = compositor
        scene.cycles.samples = 64
        for device in ("GPU", "CPU"):
            scene.cycles.device = device
            started = time.monotonic()
            try:
                with Ctx():
                    bpy.ops.render.render("EXEC_DEFAULT", write_still=False)
                elapsed = time.monotonic() - started
                log(
                    "SPIKE2_F12", "compositor", compositor, device,
                    f"{elapsed:.2f}s", "samples_per_s", round(64.0 / max(elapsed, 1e-6), 2),
                )
            except Exception as exc:  # noqa: BLE001
                log("SPIKE2_F12_FAILED", compositor, device, repr(exc))
    scene.cycles.device = "GPU"
    scene.render.use_compositing = True
    viewport_rendered("CAMERA")


# --- Spike 3 ---------------------------------------------------------------


def dome_mesh(radius: float, segments: int = 64, rings: int = 24):
    vertices: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    centre = len(vertices)
    vertices.append((0.0, 0.0, radius))
    for ring in range(1, rings + 1):
        theta = (math.pi * 0.5) * ring / rings
        for segment in range(segments):
            phi = 2.0 * math.pi * segment / segments
            vertices.append(
                (
                    radius * math.sin(theta) * math.cos(phi),
                    radius * math.sin(theta) * math.sin(phi),
                    radius * math.cos(theta),
                )
            )
    for segment in range(segments):
        faces.append((centre, 1 + segment, 1 + (segment + 1) % segments))
    for ring in range(rings - 1):
        inner = 1 + ring * segments
        outer = 1 + (ring + 1) * segments
        for segment in range(segments):
            faces.append(
                (
                    inner + segment,
                    outer + segment,
                    outer + (segment + 1) % segments,
                    inner + (segment + 1) % segments,
                )
            )
    floor_centre = len(vertices)
    vertices.append((0.0, 0.0, 0.0))
    base = len(vertices)
    for segment in range(segments):
        phi = 2.0 * math.pi * segment / segments
        vertices.append((radius * math.cos(phi), radius * math.sin(phi), 0.0))
    for segment in range(segments):
        faces.append((floor_centre, base + (segment + 1) % segments, base + segment))
    mesh = bpy.data.meshes.new("Projection Dome")
    mesh.from_pydata(vertices, [], faces)
    mesh.validate()
    mesh.update()
    return mesh


def build_dome(scene, radius: float = 2.0, height: float = 0.0):
    centre = bpy.data.objects.new("Dome Centre", None)
    scene.collection.objects.link(centre)
    centre.location = (0.0, 0.0, height)
    centre.empty_display_size = 0.05
    mesh = dome_mesh(radius)
    obj = bpy.data.objects.new("Projection Dome", mesh)
    scene.collection.objects.link(obj)
    obj.location = (0.0, 0.0, height)
    material = bpy.data.materials.new("Dome Material")
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    emission = tree.nodes.new("ShaderNodeEmission")
    texture = tree.nodes.new("ShaderNodeTexEnvironment")
    texture.image = bpy.data.images.load(str(HDRI))
    coords = tree.nodes.new("ShaderNodeTexCoord")
    coords.object = centre
    normalise = tree.nodes.new("ShaderNodeVectorMath")
    normalise.operation = "NORMALIZE"
    tree.links.new(coords.outputs["Object"], normalise.inputs[0])
    tree.links.new(normalise.outputs["Vector"], texture.inputs["Vector"])
    tree.links.new(texture.outputs["Color"], emission.inputs["Color"])
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    obj.data.materials.append(material)
    obj.visible_camera = True
    obj.visible_glossy = True
    obj.visible_diffuse = False
    obj.visible_shadow = False
    obj.visible_transmission = False
    obj.visible_volume_scatter = False
    return obj, centre, material


def _spike3_scene(dome: bool, height: float = 0.0, radius: float = 2.0):
    clear_scene()
    add_cube()
    add_ground(catcher=False, size=1.2)
    add_camera()
    add_area_light()
    world = make_world("hdri")
    world.node_tree.nodes["Backdrop HDRI"].image = bpy.data.images.load(str(HDRI))
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0
    if dome:
        build_dome(window().scene, radius=radius, height=height)
    viewport_rendered("DISABLED")


STEPS.append(lambda: _spike3_scene(dome=False))
add_settle("spike3_live_plain_world.png", 12)
STEPS.append(lambda: render_still("spike3_f12_plain_world.png"))
STEPS.append(lambda: _spike3_scene(dome=True, height=0.0))
add_settle("spike3_live_dome_h0.png", 12)
STEPS.append(lambda: render_still("spike3_f12_dome_h0.png"))
STEPS.append(lambda: _spike3_scene(dome=True, height=0.15))
add_settle("spike3_live_dome_h015.png", 12)
STEPS.append(lambda: render_still("spike3_f12_dome_h015.png"))


def _tick():
    wait = STATE.get("wait_shot")
    if wait is not None:
        name, left = wait
        if left > 0:
            STATE["wait_shot"] = [name, left - 1]
            redraw()
            return 0.4
        STATE["wait_shot"] = None
        try:
            shot(name)
        except Exception:  # noqa: BLE001
            log("SHOT_FAILED", name, traceback.format_exc())
        return 0.5
    index = _INDEX[0]
    if index >= len(STEPS):
        log("SPIKES_DONE")
        bpy.ops.wm.quit_blender()
        return None
    try:
        retry = STEPS[index]()
    except Exception:
        log(
            "STEP_FAILED",
            index,
            getattr(STEPS[index], "__name__", "?"),
            traceback.format_exc(),
        )
        log("SPIKES_ABORTED")
        bpy.ops.wm.quit_blender()
        return None
    if retry == "wait":
        return 0.2
    _INDEX[0] += 1
    log("STEP_OK", index, getattr(STEPS[index], "__name__", "?"))
    return 0.5


LOG.write_text("", encoding="utf-8")
SHOTS.mkdir(parents=True, exist_ok=True)
try:
    bpy.context.preferences.view.show_splash = False
except Exception as exc:  # noqa: BLE001
    log("SPLASH_PREF_FAILED", repr(exc))
bpy.app.timers.register(_tick, first_interval=4.0)

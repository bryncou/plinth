# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the Lighting tab panels prototype (GUI Blender)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGING = HERE.parent
for _path in (str(HERE), str(STAGING)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import lighting  # noqa: E402
import render_shot  # noqa: E402


def _make_body(scene: bpy.types.Scene) -> bpy.types.Object:
    mesh = bpy.data.meshes.new("Body")
    verts = [
        (-0.1, -0.1, -0.1),
        (0.1, -0.1, -0.1),
        (0.1, 0.1, -0.1),
        (-0.1, 0.1, -0.1),
        (-0.1, -0.1, 0.1),
        (0.1, -0.1, 0.1),
        (0.1, 0.1, 0.1),
        (-0.1, 0.1, 0.1),
    ]
    faces = [
        (0, 1, 2, 3),
        (4, 7, 6, 5),
        (0, 4, 5, 1),
        (1, 5, 6, 2),
        (2, 6, 7, 3),
        (3, 7, 4, 0),
    ]
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Body", mesh)
    scene.collection.objects.link(obj)
    return obj


def _make_softbox(
    scene: bpy.types.Scene,
    *,
    name: str,
    key: str,
    size_mm: float,
    aspect: float,
    ev: float,
    kelvin: float,
    spread_deg: float,
    position: tuple[float, float, float],
    target: tuple[float, float, float],
    preset_id: str = "clean_white",
    scale: float = 1.0,
    reflections_only: bool = True,
) -> bpy.types.Object:
    light = bpy.data.lights.new(name, "AREA")
    light.shape = "RECTANGLE"
    light.size = lighting._mm_to_m(size_mm)
    light.size_y = lighting._mm_to_m(size_mm * aspect)
    light.energy = lighting._energy_from_ev(ev, scale)
    light.use_temperature = True
    light.temperature = kelvin
    light.spread = math.radians(spread_deg)
    light.use_shadow = True
    obj = bpy.data.objects.new(name, light)
    scene.collection.objects.link(obj)
    pos = Vector(position)
    obj.location = pos
    obj.rotation_euler = (Vector(target) - pos).to_track_quat("-Z", "Y").to_euler()
    obj.visible_camera = not reflections_only
    obj.visible_glossy = True
    obj.visible_diffuse = True
    obj.hide_render = False
    obj.hide_viewport = False
    obj["plinth_rig_scale"] = float(scale)
    obj["plinth_preset_id"] = preset_id
    obj["plinth_softbox"] = True
    obj["plinth_softbox_key"] = key
    obj["plinth_light_group"] = name
    obj["plinth_light_on"] = True
    obj["plinth_softbox_aspect"] = float(aspect)
    obj["plinth_reflections_only"] = bool(reflections_only)
    obj.lightgroup = name
    return obj


def setup_examples() -> None:
    """Build the Clean white studio's Key/Fill/Top lights and a Body part."""
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    body = _make_body(scene)
    key = _make_softbox(
        scene,
        name="Key",
        key="key",
        size_mm=760.0,
        aspect=1.15,
        ev=4.05,
        kelvin=5700.0,
        spread_deg=140.0,
        position=(-0.48, -0.56, 0.58),
        target=(0.0, 0.0, 0.03),
    )
    fill = _make_softbox(
        scene,
        name="Fill",
        key="fill",
        size_mm=950.0,
        aspect=1.0,
        ev=3.55,
        kelvin=6000.0,
        spread_deg=150.0,
        position=(0.58, -0.44, 0.30),
        target=(0.0, 0.0, 0.02),
    )
    top = _make_softbox(
        scene,
        name="Top",
        key="top",
        size_mm=1100.0,
        aspect=1.0,
        ev=3.95,
        kelvin=5900.0,
        spread_deg=140.0,
        position=(0.0, 0.08, 0.85),
        target=(0.0, 0.0, 0.02),
    )

    props = scene.plinth_staging_lighting
    props.plinth_studio_preset = "clean_white"
    props.plinth_active_light = list(scene.objects).index(key)
    while len(props.plinth_lightmix):
        props.plinth_lightmix.remove(0)
    for group, ev_delta in (("Key", 0.0), ("Fill", -0.30), ("Top", 0.0), ("Backdrop", 0.0)):
        item = props.plinth_lightmix.add()
        item.plinth_group = group
        item.plinth_ev_delta = ev_delta

    for obj in scene.objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body


def main() -> None:
    render_shot.configure()
    lighting.register()
    render_shot.run(
        render_shot.TAB_LIGHTING,
        setup=setup_examples,
        output=HERE / "screenshot.png",
    )


main()

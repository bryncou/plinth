# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The sample speaker the Studio startup file opens with, and the floor older ones had.

They are stand-ins, so a new Studio window is not empty (``tools/make_startup.py`` builds
them). They must give way to the user's own work:

* the first import replaces the sample speaker with the imported model;
* files saved from startup files before template 1.0.5 also hold an opaque sample floor.
  Applying a studio preset removes it: it lies in the preset's own ground plane, so keeping it
  hides the preset's clean backdrop.

A mesh counts as a stand-in only when its object name, mesh name and vertex count are all
those of the startup file, so a user's own object is never removed by its name alone.
"""

from __future__ import annotations

from typing import Any

import bpy

# Object name (also the mesh name in the startup file) -> vertex count.
PRODUCT_MESHES: dict[str, int] = {
    "Speaker Body": 152,
    "Speaker Driver": 96,
    "Speaker Tweeter": 96,
}
FLOOR_MESHES: dict[str, int] = {"Backdrop Floor": 4}
SAMPLE_MATERIALS: tuple[str, ...] = ("Speaker Shell", "Speaker Driver", "Backdrop Floor")


def _stand_ins(scene: Any, meshes: dict[str, int]) -> list[Any]:
    found: list[Any] = []
    for name, vertices in meshes.items():
        obj = scene.objects.get(name)
        if obj is None or obj.type != "MESH":
            continue
        if obj.data.name == name and len(obj.data.vertices) == vertices:
            found.append(obj)
    return found


def _remove(objects: list[Any]) -> int:
    for obj in objects:
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    if objects:
        for name in SAMPLE_MATERIALS:
            material = bpy.data.materials.get(name)
            if material is not None and material.users == 0:
                bpy.data.materials.remove(material)
    return len(objects)


def remove_product(scene: Any) -> int:
    """Remove the sample speaker; returns how many of its parts were removed."""
    return _remove(_stand_ins(scene, PRODUCT_MESHES))


def remove_floor(scene: Any) -> int:
    """Remove the sample floor; returns how many floors were removed."""
    return _remove(_stand_ins(scene, FLOOR_MESHES))

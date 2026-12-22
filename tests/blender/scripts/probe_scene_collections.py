# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the Step C item 1 scene collections (layout-spec §2.3).

Run as: blender -b --factory-startup --python probe_scene_collections.py -- <extension module>
Asserts:

* the Plinth-created Studio template has Model / Studio / Cameras with the sample scene;
* opening an ordinary ``.blend`` in Studio creates no collection (never on open);
* the first preset apply creates Studio and puts the rig under it;
* adding a camera creates Cameras;
* the first import (``scene_collections.place_imported``, the call the import finalizer
  makes) creates Model and moves the imported parts into it.

Prints ``SCENE_COLLECTIONS_OK``.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import bpy


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


def _collection_names() -> set[str]:
    return {collection.name for collection in bpy.data.collections}


def _scene_roots(scene) -> list[str]:
    return sorted(collection.name for collection in scene.collection.children)


def _check_studio_template(scene_collections, installer) -> None:
    """A file Plinth creates: the Studio template already has the three collections."""
    startup = installer.installed_template_dir() / "startup.blend"
    assert startup.is_file(), startup
    result = bpy.ops.wm.open_mainfile(filepath=str(startup), load_ui=True)
    assert result == {"FINISHED"}, result
    scene = bpy.context.scene
    assert _scene_roots(scene) == ["Cameras", "Model", "Studio"], _scene_roots(scene)
    model = bpy.data.collections["Model"]
    studio = bpy.data.collections["Studio"]
    cameras = bpy.data.collections["Cameras"]
    assert sorted(obj.name for obj in model.objects) == [
        "Speaker Body",
        "Speaker Driver",
        "Speaker Tweeter",
    ]
    # Stage 05c: the Clean white rig lives in its own collection under Studio.
    assert [obj.name for obj in studio.objects] == []
    assert [collection.name for collection in studio.children] == ["Clean white"]
    assert [obj.name for obj in cameras.objects] == ["Free Camera"]
    assert list(scene.collection.objects) == []
    for name in scene_collections.COLLECTION_NAMES:
        assert name in _collection_names()
    assert [collection.name for collection in model.children] == []
    assert [collection.name for collection in cameras.children] == []
    print("SCENE_COLLECTIONS_TEMPLATE_OK")


def _open_ordinary_file_in_studio(studio_shell) -> None:
    repo_root = Path(os.environ["PLINTH_REPO_ROOT"])
    stock = repo_root / "tests" / "compat" / "fixtures" / "stock_scene.blend"
    assert stock.is_file(), stock
    assert bpy.ops.plinth.open_blend(filepath=str(stock)) == {"FINISHED"}
    # The opened ordinary file replaces the template's data: exactly its own Collection.
    before = {"Collection"}
    # What the load_post handler / deferred timer does after a load in Studio: adopt and
    # apply the contract (never create the Plinth collections).
    try:
        studio_shell.activate_active_window()
    except Exception as exc:  # noqa: BLE001
        raise AssertionError(f"activate_active_window failed after open: {exc}") from exc
    after = _collection_names()
    assert after == before, (before, after)
    assert not (set(scene_collections_names()) & after), after
    print("SCENE_COLLECTIONS_OPEN_CHANGES_NOTHING_OK", sorted(after))


def scene_collections_names() -> tuple[str, ...]:
    return ("Model", "Studio", "Cameras")


def _check_preset_creates_studio(lighting_builder) -> None:
    scene = bpy.context.scene
    assert "Studio" not in _scene_roots(scene)
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    roots = _scene_roots(scene)
    assert "Studio" in roots, roots
    # Stage 05c: applying a preset also creates the Studio's Free Camera, which lives in
    # the Cameras collection; the Model collection still only appears on import.
    assert "Model" not in roots, roots
    studio = bpy.data.collections["Studio"]
    assert studio.name in scene.collection.children
    rigs = [
        collection
        for collection in studio.children
        if collection.get("plinth_rig_collection")
    ]
    assert len(rigs) == 1, [collection.name for collection in studio.children]
    rig = rigs[0]
    boxes = lighting_builder.softbox_objects(scene)
    assert len(boxes) == 3, [obj.name for obj in boxes]
    for obj in boxes:
        assert rig.name in [collection.name for collection in obj.users_collection], obj.name
    # Stage 05c: three flat ground planes (shadow, reflection, occlusion).
    grounds = [obj for obj in rig.objects if obj.get("plinth_ground")]
    assert len(grounds) == 3, [obj.name for obj in rig.objects]
    print("SCENE_COLLECTIONS_PRESET_OK", rig.name)


def _check_camera_creates_cameras() -> None:
    scene = bpy.context.scene
    # The preset check before this already created the Free Camera (and Cameras); adding a
    # camera must still land the new one in Cameras.
    assert bpy.ops.plinth.cam_add() == {"FINISHED"}
    roots = _scene_roots(scene)
    assert "Cameras" in roots, roots
    assert "Model" not in roots, roots
    cameras = bpy.data.collections["Cameras"]
    assert cameras.name in scene.collection.children
    new_camera = scene.camera
    assert new_camera is not None and new_camera.type == "CAMERA"
    assert new_camera.name in cameras.objects, [obj.name for obj in cameras.objects]
    print("SCENE_COLLECTIONS_CAMERA_OK", new_camera.name)


def _check_import_creates_model(scene_collections) -> None:
    scene = bpy.context.scene
    assert "Model" not in _scene_roots(scene)
    parts = []
    for name in ("Imported Part A", "Imported Part B"):
        mesh = bpy.data.meshes.new(f"{name} Mesh")
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        parts.append(obj)
    scene_collections.place_imported(scene, parts)
    roots = _scene_roots(scene)
    assert "Model" in roots, roots
    model = bpy.data.collections["Model"]
    assert model.name in scene.collection.children
    assert sorted(obj.name for obj in model.objects) == [
        "Imported Part A",
        "Imported Part B",
    ]
    for obj in parts:
        links = [collection.name for collection in obj.users_collection]
        assert links == ["Model"], links
        assert obj.name not in scene.collection.objects, links
    # Importing again reuses the same Model collection (no Model.001).
    mesh = bpy.data.meshes.new("Imported Part C Mesh")
    third = bpy.data.objects.new("Imported Part C", mesh)
    scene.collection.objects.link(third)
    scene_collections.place_imported(scene, [third])
    assert sorted(collection.name for collection in bpy.data.collections).count("Model") == 1
    assert sorted(obj.name for obj in model.objects) == [
        "Imported Part A",
        "Imported Part B",
        "Imported Part C",
    ]
    print("SCENE_COLLECTIONS_IMPORT_OK")


def main() -> None:
    module_name = _module_arg()
    assert bpy.ops.preferences.addon_enable(module=module_name) == {"FINISHED"}
    scene_collections = importlib.import_module(f"{module_name}.ui.scene_collections")
    studio_shell = importlib.import_module(f"{module_name}.ui.studio_shell")
    lighting_builder = importlib.import_module(f"{module_name}.ui.lighting_builder")
    import_ops = importlib.import_module(f"{module_name}.ui.import_ops")
    camera_tab = importlib.import_module(f"{module_name}.ui.camera_tab")
    assert scene_collections.COLLECTION_NAMES == ("Model", "Studio", "Cameras")
    assert camera_tab.CAMERAS_COLLECTION_NAME == "Cameras"
    assert hasattr(import_ops, "import_cad_into_scene")

    _check_studio_template(
        scene_collections, importlib.import_module(f"{module_name}.template_installer")
    )
    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    _open_ordinary_file_in_studio(studio_shell)
    _check_preset_creates_studio(lighting_builder)
    _check_camera_creates_cameras()
    _check_import_creates_model(scene_collections)
    assert sorted(_scene_roots(bpy.context.scene)) == ["Cameras", "Collection", "Model", "Studio"]
    print("SCENE_COLLECTIONS_OK")


if __name__ == "__main__":
    main()

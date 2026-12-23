# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe: the Library's colours, environments, backplates, models and favourites.

Run as: blender -b --factory-startup --python probe_library_content.py -- <extension module>
Prints CONTENT_PROBE_OK on success; any failed assertion exits non-zero.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import bpy

MODULE = sys.argv[sys.argv.index("--") + 1]
if MODULE not in bpy.context.preferences.addons:
    bpy.ops.preferences.addon_enable(module=MODULE)

adapter = importlib.import_module(f"{MODULE}.ui.drop_adapter")
drops = importlib.import_module(f"{MODULE}.ui.library_drops")
favourites = importlib.import_module(f"{MODULE}.ui.favourites")
library = importlib.import_module(f"{MODULE}.ui.library")
rig = importlib.import_module(f"{MODULE}.ui.environment_rig")
builder = importlib.import_module(f"{MODULE}.ui.finish_builder")
catalog = importlib.import_module(f"{MODULE}.core.catalog")
finishes = importlib.import_module(f"{MODULE}.core.finishes")

ASSETS = Path(library.plinth_library_dir())


def load(file: str, kind: str, name: str):
    """Append one asset, as Blender's drop does."""
    with bpy.data.libraries.load(str(ASSETS / file)) as (have, get):
        assert name in getattr(have, kind), (name, list(getattr(have, kind))[:5])
        setattr(get, kind, [name])
    return getattr(get, kind)[0]


def names(file: str, kind: str) -> list[str]:
    with bpy.data.libraries.load(str(ASSETS / file), assets_only=True) as (have, _get):
        return list(getattr(have, kind))


def cube(name: str, x: float, material=None):
    mesh = bpy.data.meshes.new(name)
    h = 0.05
    corners = [(a, b, c) for a in (-h, h) for b in (-h, h) for c in (0.0, 2 * h)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh.from_pydata(corners, [], faces)
    if material is not None:
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    obj.location.x = x
    bpy.context.scene.collection.objects.link(obj)
    return obj


def settle() -> dict:
    bpy.context.view_layer.update()
    return adapter.adopt_native_drops(bpy.context, force=True)


def set_mode(mode: str) -> None:
    bpy.context.window_manager.plinth_ui.drop_mode = mode


def clean() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)
    set_mode("replace")
    adapter.sync_snapshot(bpy.context)


def colour_of(material) -> tuple[float, ...]:
    sockets = builder.finish_group_node(material).inputs
    return tuple(round(value, 4) for value in sockets["Colour"].default_value[:3])


def check_colours() -> None:
    clean()
    satin = library.ensure_finish_material("plastic_white_satin")
    first, second, empty = cube("First", 0.0, satin), cube("Second", 0.2, satin), cube("Empty", 0.4)
    empty.data.materials.append(None)
    adapter.sync_snapshot(bpy.context)

    # One part: keeps the finish type and its other settings, and takes the colour.
    red = load("colours.blend", "materials", "Bright Red")
    wanted = tuple(round(value, 4) for value in red.diffuse_color[:3])
    first.data.materials[0] = red
    summary = settle()
    made = first.data.materials[0]
    assert [item["applied"] for item in summary["colours"]] == [True], summary
    assert made.name == "Bright Red Satin Plastic", made.name
    assert colour_of(made) == wanted, (colour_of(made), wanted)
    assert made.asset_data is None and first.get("plinth_finish_locked") is True
    assert second.data.materials[0] == satin and colour_of(satin) != wanted
    assert "Bright Red" not in bpy.data.materials, "the swatch stayed behind"
    assert settle()["colours"] == []

    # The same colour on another part reuses that material.
    second.data.materials[0] = load("colours.blend", "materials", "Bright Red")
    settle()
    assert second.data.materials[0] == made, second.data.materials[0].name

    # Another colour on a recoloured part replaces the colour word, it does not pile up.
    second.data.materials[0] = load("colours.blend", "materials", "Teal")
    settle()
    assert second.data.materials[0].name == "Teal Satin Plastic", second.data.materials[0].name

    # A part without a finish gets plain satin plastic in the colour.
    empty.data.materials[0] = load("colours.blend", "materials", "Bright Yellow")
    settle()
    assert empty.data.materials[0].name == "Bright Yellow Satin Plastic"

    # "All parts with the same finish": everything that used the finish follows.
    first.data.materials[0] = second.data.materials[0] = satin
    settle()
    set_mode("linked")
    first.data.materials[0] = load("colours.blend", "materials", "Navy")
    settle()
    set_mode("replace")
    assert first.data.materials[0] == second.data.materials[0], "linked"
    assert first.data.materials[0].name == "Navy Satin Plastic"

    # A finish whose colour comes from a picture is left as it was.
    oak = library.ensure_finish_material("textured_oak")
    first.data.materials[0] = oak
    settle()
    first.data.materials[0] = load("colours.blend", "materials", "Navy")
    summary = settle()
    assert first.data.materials[0] == oak, first.data.materials[0].name
    assert [item["applied"] for item in summary["colours"]] == [False], summary
    print("CONTENT_COLOURS_OK")


def check_every_finish_recolours() -> None:
    clean()
    part = cube("Part", 0.0)
    part.data.materials.append(None)
    refused = set()
    for finish in finishes.FINISH_LIBRARY:
        material = library.ensure_finish_material(finish.id)
        part.data.materials[0] = material
        adapter.sync_snapshot(bpy.context)
        part.data.materials[0] = load("colours.blend", "materials", "Teal")
        summary = settle()
        if not summary["colours"][0]["applied"]:
            refused.add(finish.id)
    pictures = {spec.id for spec in finishes.FINISH_LIBRARY if spec.texture}
    assert refused == pictures, (refused, pictures)
    print("CONTENT_FINISHES_OK", len(finishes.FINISH_LIBRARY) - len(refused))


def check_worlds() -> None:
    clean()
    scene = bpy.context.scene
    own = rig.new_environment("Mine")
    rig.activate(scene, own)
    rig.set_background_mode(own, "COLOUR")
    adapter.sync_snapshot(bpy.context)
    for name in names("environments.blend", "worlds"):
        scene.world = load("environments.blend", "worlds", name)
        summary = settle()
        assert summary["worlds"] == ["environment"], (name, summary)
        assert scene.world == own, (name, scene.world.name)
        assert rig.hdri_image(own).size[0] in (1024, 2048), name
        assert rig.background_mode(own) == "COLOUR", (name, rig.background_mode(own))
    hdri = rig.hdri_image(own)
    for name in names("backplates.blend", "worlds"):
        scene.world = load("backplates.blend", "worlds", name)
        summary = settle()
        assert summary["worlds"] == ["backplate"], (name, summary)
        assert scene.world == own and rig.hdri_image(own) == hdri, name
        assert tuple(rig.backplate_image(own).size) == (1920, 1200), name
    left = [world.name for world in bpy.data.worlds if world.get(catalog.KEY_ASSET_KIND)]
    assert not left, left

    # A locked environment stays as it is; the dropped one becomes its own entry.
    rig.set_locked(own, True)
    scene.world = load("environments.blend", "worlds", "Open Shade")
    settle()
    assert scene.world != own and scene.world.name.startswith("Open Shade"), scene.world.name
    assert rig.hdri_image(own) == hdri
    print("CONTENT_WORLDS_OK")


def check_models() -> None:
    clean()
    scene = bpy.context.scene
    base = cube("Base", 0.0, library.ensure_finish_material("plastic_white_satin"))
    adapter.sync_snapshot(bpy.context)
    for index, name in enumerate(names("models.blend", "objects")):
        obj = load("models.blend", "objects", name)
        obj.location = (1.0 + index, 0.0, 0.37)
        scene.collection.objects.link(obj)
        summary = settle()
        assert summary["models"] == [obj.name], (name, summary)
        assert abs(obj.location.z) < 1.0e-5, (name, obj.location.z)
        assert obj.asset_data is None and obj.users_collection, name
        for slot in obj.material_slots:
            assert slot.material is not None, name
    twice = [item.name for item in bpy.data.materials if item.name[-4:-3] == "."]
    assert not twice, twice
    # On top of something it stays where it was dropped.
    mug = load("models.blend", "objects", "Mug")
    mug.location = (0.0, 0.0, 0.1)
    scene.collection.objects.link(mug)
    settle()
    assert abs(mug.location.z - 0.1) < 1.0e-6, mug.location.z
    assert base.location.z == 0.0
    print("CONTENT_MODELS_OK")


def asset(file: str, id_type: str, name: str, block) -> SimpleNamespace:
    data = block.asset_data
    return SimpleNamespace(
        name=name,
        id_type=id_type,
        full_library_path=str(ASSETS / file),
        local_id=None,
        metadata=SimpleNamespace(
            catalog_id=data.catalog_id, catalog_simple_name=data.catalog_simple_name
        ),
    )


def check_favourites() -> None:
    clean()
    kinds = ("materials", "worlds", "objects", "images", "node_groups", "libraries")
    made = []
    for file, kind, id_type, name in (
        ("finishes.blend", "materials", "MATERIAL", "Brass"),
        ("colours.blend", "materials", "MATERIAL", "Teal"),
        ("environments.blend", "worlds", "WORLD", "Open Shade"),
        ("backplates.blend", "worlds", "WORLD", "Charcoal Sweep"),
        ("models.blend", "objects", "OBJECT", "Mug"),
        ("lighting.blend", "collections", "COLLECTION", names("lighting.blend", "collections")[0]),
    ):
        block = load(file, kind, name)
        item = asset(file, id_type, name, block)
        getattr(bpy.data, kind).remove(block)
        assert not favourites.is_favourite(item), name
        before = [len(getattr(bpy.data, kind)) for kind in kinds]
        path = favourites.add(item)
        assert before == [len(getattr(bpy.data, kind)) for kind in kinds], f"{name} left data"
        assert favourites.is_favourite(item) and path.is_file(), name
        with bpy.data.libraries.load(str(path), assets_only=True) as (have, _get):
            assert list(getattr(have, kind)) == [name], (name, list(getattr(have, kind)))
        copy = SimpleNamespace(**{**vars(item), "full_library_path": str(path)})
        assert favourites.file_for(copy) == path, "a favourite's own copy is itself"
        assert item.metadata.catalog_id in library.read_catalogs(favourites.folder()), name
        made.append((item, path))
        print("CONTENT_FAVOURITE", name, path.stat().st_size)
    for item, path in made:
        favourites.remove(item)
        assert not path.exists() and not favourites.is_favourite(item)
    print("CONTENT_FAVOURITES_OK")


check_colours()
check_every_finish_recolours()
check_worlds()
check_models()
check_favourites()
print("CONTENT_PROBE_OK")

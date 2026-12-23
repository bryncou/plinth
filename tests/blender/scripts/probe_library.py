# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for Stage 04: Library panel data, drag-drop, Finish Rules, stock round trips.

Run as: blender -b --factory-startup --python probe_library.py -- <extension module>
Prints LIBRARY_PROBE_OK on success; any failed assertion exits non-zero. The stock Blender
checks (foreign asset library, My Finishes append, rules round trip) run in clean subprocesses
with fresh user resources so no Plinth code is loaded there.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
NO_DROPS: dict[str, list] = {
    "materials": [],
    "presets": [],
    "colours": [],
    "worlds": [],
    "models": [],
}


def _args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _module_arg() -> str:
    values = _args()
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


def _sub(module: str, name: str):
    return importlib.import_module(f"{module}.{name}")


def _repo_root() -> Path:
    return Path(os.environ.get("PLINTH_REPO_ROOT") or Path.cwd()).resolve()


def _run_stock(script: str, *args: str, timeout: float = 300.0) -> subprocess.CompletedProcess[str]:
    """Run a stock Blender subprocess with a fresh user dir and no Plinth add-on."""
    env = os.environ.copy()
    for key in (
        "BLENDER_USER_CONFIG",
        "BLENDER_USER_SCRIPTS",
        "BLENDER_USER_EXTENSIONS",
        "BLENDER_USER_DATAFILES",
        "BLENDER_USER_RESOURCES",
        "PLINTH_REPO_ROOT",
        "PLINTH_EXTENSION_MODULE",
    ):
        env.pop(key, None)
    user_dir = Path(tempfile.mkdtemp(prefix="plinth-probe-stock-"))
    env["BLENDER_USER_RESOURCES"] = str(user_dir)
    command = [
        bpy.app.binary_path,
        "-b",
        "--factory-startup",
        "--python-exit-code",
        "1",
        "--python",
        str(HERE / script),
        "--",
        *args,
    ]
    try:
        result = subprocess.run(
            command, env=env, capture_output=True, text=True, timeout=timeout, check=False
        )
    finally:
        shutil.rmtree(user_dir, ignore_errors=True)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"stock {script} exited {result.returncode}\n{output}"
    assert "Traceback" not in output, output
    return result


def _clean_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)


def _cube(name: str, location=(0.0, 0.0, 0.0), materials=()):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    obj = bpy.context.active_object
    assert obj is not None, (
        "primitive_cube_add made no object",
        [o.name for o in bpy.data.objects],
    )
    obj.name = name
    assert obj.name == name, (obj.name, name)
    for material in materials:
        obj.data.materials.append(material)
    return obj


def _node_signature(material) -> list[list[str]]:
    return sorted(
        [
            link.from_node.name,
            link.from_socket.identifier,
            link.to_node.name,
            link.to_socket.identifier,
        ]
        for link in material.node_tree.links
    )


# ---------------------------------------------------------------------------
# Checks


def _set_drop_mode(mode: str) -> None:
    """Set the Library header's Drop applies to setting (Stage 01b Step B)."""
    wm = bpy.context.window_manager
    wm.plinth_ui.drop_mode = mode
    assert wm.plinth_ui.drop_mode == mode, (wm.plinth_ui.drop_mode, mode)


def check_registration(module: str) -> None:
    library = _sub(module, "ui.library")
    finishes = _sub(module, "core.finishes")
    prefs = bpy.context.preferences.filepaths.asset_libraries
    entries = {entry.name: entry.path for entry in prefs}
    assert "Plinth Finishes" in entries, sorted(entries)
    plinth_path = entries["Plinth Finishes"].replace("\\", "/").rstrip("/")
    assets_dir = str(library.plinth_library_dir()).replace("\\", "/").rstrip("/")
    assert plinth_path == assets_dir, (entries["Plinth Finishes"], assets_dir)
    assert Path(plinth_path).is_dir(), entries["Plinth Finishes"]
    assert (Path(plinth_path) / "finishes.blend").is_file(), plinth_path
    assert (Path(plinth_path) / "blender_assets.cats.txt").is_file(), plinth_path
    assert entries["My Finishes"] == str(library.my_finishes_dir()), entries["My Finishes"]
    count = len(prefs)
    assert library.register_asset_libraries() == [], "registering twice must not duplicate"
    assert len(prefs) == count, len(prefs)
    removed = library.unregister_asset_libraries()
    assert sorted(removed) == ["My Finishes", "Plinth Favourites", "Plinth Finishes"], removed
    names = {entry.name for entry in prefs}
    assert "Plinth Finishes" not in names and "My Finishes" not in names, sorted(names)
    assert library.register_asset_libraries() == [
        "Plinth Finishes",
        "My Finishes",
        "Plinth Favourites",
    ]
    names = {entry.name for entry in prefs}
    assert {"Plinth Finishes", "My Finishes"} <= names, sorted(names)
    index = library.get_index(force=True)
    plinth = [asset for asset in index.assets if asset.library == "Plinth Finishes"]
    assert len(plinth) == len(finishes.FINISH_LIBRARY) == 66, len(plinth)
    for asset in plinth:
        spec = finishes.FINISH_LIBRARY_BY_ID.get(asset.finish_id)
        assert spec is not None and spec.name == asset.name, (asset.name, asset.finish_id)
        assert asset.catalog.startswith("Materials/"), asset.catalog
        assert asset.kind == library.library_core.KIND_PLINTH
        preview = library.preview_for(asset.key)
        assert preview.valid, f"no preview for {asset.name}"
        assert preview.width >= 64 and preview.height >= 64, (
            asset.name,
            preview.width,
            preview.height,
        )
        # Every listed finish has a real rendered preview, not a flat colour placeholder:
        # check the stored image has varied quantised colours and luminance.
        colours: set[tuple[int, int, int]] = set()
        lums: list[float] = []
        step = max(1, (preview.width * preview.height) // 1500)
        for pixel in range(0, preview.width * preview.height, step):
            offset = pixel * 4
            red, green, blue = preview.rgba[offset : offset + 3]
            colours.add((red // 8, green // 8, blue // 8))
            lums.append(0.2126 * red + 0.7152 * green + 0.0722 * blue)
        mean = sum(lums) / len(lums)
        variance = sum((value - mean) ** 2 for value in lums) / len(lums)
        assert len(colours) >= 16, (asset.name, len(colours))
        assert variance >= 100.0, (asset.name, variance)
    sources = {source.name: source for source in index.sources}
    assert "Essentials" in sources, sorted(sources)
    if library.essentials_dir().is_dir():
        essentials = [asset for asset in index.assets if asset.library == "Essentials"]
        print("LIBRARY_ESSENTIALS", len(essentials))
    state = library.state()
    state.tab = "Finishes"
    state.search = ""
    state.catalog = ""
    state.favourites_only = False
    assert len(library.visible_assets()) >= 66
    started = time.perf_counter()
    results, elapsed_ms = library.library_core.timed_search(library.visible_assets(), "plastic")
    assert results and elapsed_ms < 100.0, elapsed_ms
    assert time.perf_counter() - started < 1.0
    folders = library.folders_for_tab()
    assert any(
        folder.library == "Plinth Finishes" and folder.catalog == "Materials/Plastics"
        for folder in folders
    )
    # Stage 01b Step B: the Asset Browser lists 66 finishes once - never 132 tiles.
    assert len({asset.key for asset in plinth}) == 66, len(plinth)
    assert len({asset.name for asset in plinth}) == 66, len(plinth)
    assert len({(asset.library, asset.name) for asset in plinth}) == 66, len(plinth)
    plinth_folders = [folder for folder in folders if folder.library == "Plinth Finishes"]
    folder_keys = [(folder.library, folder.catalog) for folder in plinth_folders]
    assert len(set(folder_keys)) == len(folder_keys), folder_keys
    assert len({folder.catalog for folder in plinth_folders}) == len(plinth_folders), folder_keys
    print(
        "LIBRARY_REGISTERED",
        len(plinth),
        "finishes;",
        len(plinth_folders),
        "folders;",
        "search",
        round(elapsed_ms, 2),
        "ms",
    )


def check_drops(module: str) -> None:
    _clean_scene()
    base = bpy.data.materials.new("BaseMat")
    part_a = _cube("Part A", (0.0, 0.0, 0.0), [base])
    part_b = _cube("Part B", (3.0, 0.0, 0.0), [base])
    slots = [bpy.data.materials.new(f"Slot{index}") for index in range(3)]
    part_c = _cube("Part C", (6.0, 0.0, 0.0), slots)
    for index, poly in enumerate(part_c.data.polygons):
        poly.material_index = 2 if index < 3 else 0
    bpy.context.view_layer.update()

    # Criterion 1: a drop changes only the target part, and locks it as a manual override.
    assert bpy.ops.plinth.drop_finish(asset="plastic_white_gloss", object_name="Part A") == {
        "FINISHED"
    }
    assert part_a.data.materials[0].get("plinth_finish_id") == "plastic_white_gloss"
    assert part_b.data.materials[0] == base
    assert part_a.get("plinth_finish_locked") is True and not part_b.get("plinth_finish_locked")
    # The evaluated depsgraph object holds the new finish (so the rendered viewport updates).
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated_a = part_a.evaluated_get(depsgraph)
    assert evaluated_a.data.materials[0].get("plinth_finish_id") == "plastic_white_gloss"
    assert evaluated_a.material_slots[0].material.name == part_a.data.materials[0].name
    assert evaluated_a.material_slots[0].material.get("plinth_finish_id") == "plastic_white_gloss"

    # Criterion 1: multi-slot part - the hit location selects the material slot under the cursor.
    target_poly = next(poly for poly in part_c.data.polygons if poly.material_index == 2)
    centre = part_c.matrix_world @ target_poly.center
    assert bpy.ops.plinth.drop_finish(
        asset="aluminium_bead_blast", use_hit_location=True, hit_location=tuple(centre)
    ) == {"FINISHED"}
    names = [material.name for material in part_c.data.materials]
    assert names == ["Slot0", "Slot1", "Bead-blasted Aluminium"], names
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated_c = part_c.evaluated_get(depsgraph)
    assert [material.name for material in evaluated_c.data.materials] == names
    assert evaluated_c.material_slots[1].material.name == "Slot1"
    assert evaluated_c.material_slots[2].material.get("plinth_finish_id") == (
        "aluminium_bead_blast"
    )

    # Criterion 3: dropping the same finish 10 times leaves exactly one material with that id.
    for _ in range(10):
        bpy.ops.plinth.drop_finish(asset="plastic_white_gloss", object_name="Part A")
    duplicates = [
        material.name
        for material in bpy.data.materials
        if material.get("plinth_finish_id") == "plastic_white_gloss"
    ]
    assert duplicates == ["White Gloss Plastic"], duplicates

    # Criterion 2: linked (Drop applies to: Same finish) replaces the finish on every part
    # using it. Stage 01b Step B takes the mode from the header setting, not modifiers.
    bpy.ops.plinth.drop_finish(asset="plastic_white_gloss", object_name="Part B")
    _set_drop_mode("linked")
    assert bpy.ops.plinth.drop_finish(asset="plastic_black_matte", object_name="Part A") == {
        "FINISHED"
    }
    _set_drop_mode("replace")
    assert part_a.data.materials[0].get("plinth_finish_id") == "plastic_black_matte"
    assert part_b.data.materials[0].get("plinth_finish_id") == "plastic_black_matte"
    assert part_c.data.materials[0].name == "Slot0"

    # Criterion 2: unique (Drop applies to: New copy) makes one private copy for that part.
    _set_drop_mode("unique")
    assert bpy.ops.plinth.drop_finish(asset="plastic_red_gloss", object_name="Part B") == {
        "FINISHED"
    }
    _set_drop_mode("replace")
    unique = part_b.data.materials[0]
    assert unique.get("plinth_finish_id") == "plastic_red_gloss"
    assert unique.get("plinth_unique_copy") is True and unique.name != "Red Gloss Plastic"
    assert part_a.data.materials[0].get("plinth_finish_id") == "plastic_black_matte"
    unique_copies = [
        material.name for material in bpy.data.materials if material.get("plinth_unique_copy")
    ]
    assert unique_copies == [unique.name], unique_copies
    assert bpy.data.materials.get("Red Gloss Plastic") is not None

    # Copy/paste finish: Shift-click picks up a finish, the next Shift-click pastes it.
    assert bpy.ops.plinth.pick_finish(object_name="Part A", face_index=0) == {"FINISHED"}
    clipboard = json.loads(bpy.context.scene["plinth_finish_clipboard"])
    assert clipboard["plinth_finish_id"] == "plastic_black_matte"
    slot0_face = next(poly.index for poly in part_c.data.polygons if poly.material_index == 0)
    assert bpy.ops.plinth.pick_finish(object_name="Part C", face_index=int(slot0_face)) == {
        "FINISHED"
    }
    assert part_c.data.materials[0].get("plinth_finish_id") == "plastic_black_matte"
    assert part_c.data.materials[2].name == "Bead-blasted Aluminium"
    assert "plinth_finish_clipboard" not in bpy.context.scene.keys()
    assert bpy.ops.plinth.drop_finish(asset="plastic_white_gloss", object_name="Part A") == {
        "FINISHED"
    }
    print("LIBRARY_DROPS_OK", duplicates, unique.name)
    final_evaluated = part_a.evaluated_get(bpy.context.evaluated_depsgraph_get())
    print("LIBRARY_DROPS_EVAL_OK", final_evaluated.material_slots[0].material.name)


def check_asset_shelf_drag(module: str) -> None:
    """The native Asset Shelf drag path (plinth.asset_drag -> perform_drop)."""
    drops = _sub(module, "ui.drops")
    _clean_scene()
    base = bpy.data.materials.new("Shelf Base")
    part_a = _cube("Shelf Part A", (0.0, 0.0, 0.0), [base])
    part_b = _cube("Shelf Part B", (3.0, 0.0, 0.0), [base])

    # Asset Shelf references resolve to the indexed material asset (with or without a file
    # prefix) and non-material drags are ignored.
    for identifier in (
        "Material/White Gloss Plastic",
        "/assets/finishes.blend/Material/White Gloss Plastic",
    ):
        asset, source = drops.resolve_asset_reference("CUSTOM", "Plinth Finishes", identifier)
        assert asset is not None and asset.name == "White Gloss Plastic", (identifier, asset)
        assert source is not None and source.finish_id == "plastic_white_gloss", source
    bad_asset, bad_source = drops.resolve_asset_reference("ALL", "", "Object/Some Mesh")
    assert bad_asset is None and bad_source is None, (bad_asset, bad_source)

    def shelf_drop(part: str, material: str, mode: str = "replace") -> None:
        # Stage 01b Step B: the mode is the Library header's Drop applies to setting.
        _set_drop_mode(mode)
        try:
            result = bpy.ops.plinth.asset_drag(
                "EXEC_DEFAULT",
                asset_library_type="CUSTOM",
                asset_library_identifier="Plinth Finishes",
                relative_asset_identifier=f"Material/{material}",
                object_name=part,
            )
        finally:
            _set_drop_mode("replace")
        assert result == {"FINISHED"}, (part, material, mode, result)

    shelf_drop("Shelf Part A", "White Gloss Plastic")
    assert part_a.data.materials[0].get("plinth_finish_id") == "plastic_white_gloss"
    assert part_b.data.materials[0] == base
    shelf_drop("Shelf Part B", "White Gloss Plastic")
    # Dropping the same finishing asset again reuses the material instead of duplicating it.
    repeated = [
        material.name
        for material in bpy.data.materials
        if material.get("plinth_finish_id") == "plastic_white_gloss"
    ]
    assert repeated == ["White Gloss Plastic"], repeated
    # Linked (Same finish) through the asset-drop path changes every part sharing the finish.
    shelf_drop("Shelf Part A", "Black Matte Plastic", mode="linked")
    assert part_a.data.materials[0].get("plinth_finish_id") == "plastic_black_matte"
    assert part_b.data.materials[0].get("plinth_finish_id") == "plastic_black_matte"
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated_a = part_a.evaluated_get(depsgraph)
    assert evaluated_a.material_slots[0].material.get("plinth_finish_id") == ("plastic_black_matte")
    evaluated_b = part_b.evaluated_get(depsgraph)
    assert evaluated_b.material_slots[0].material.get("plinth_finish_id") == ("plastic_black_matte")
    # Unique (New copy) through the same path makes a private copy for that part only.
    shelf_drop("Shelf Part A", "Red Gloss Plastic", mode="unique")
    unique = part_a.data.materials[0]
    assert unique.get("plinth_finish_id") == "plastic_red_gloss"
    assert unique.get("plinth_unique_copy") is True, unique.name
    assert part_b.data.materials[0].get("plinth_finish_id") == "plastic_black_matte"
    # Only the active mesh is a valid target when no part name is given.
    bpy.context.view_layer.objects.active = part_b
    assert bpy.ops.plinth.asset_drag(
        "EXEC_DEFAULT",
        asset_library_type="CUSTOM",
        asset_library_identifier="Plinth Finishes",
        relative_asset_identifier="Material/Red Gloss Plastic",
    ) == {"FINISHED"}
    assert part_b.data.materials[0].get("plinth_finish_id") == "plastic_red_gloss"
    print(
        "LIBRARY_SHELF_DRAG_OK",
        "replace/linked/unique via wm.plinth_ui.drop_mode + plinth.asset_drag",
        unique.name,
    )


def check_native_drops(module: str) -> None:
    """Stage 01b Step B: Blender's native drop is finished by the drop adapter.

    A native material drop appends the asset and puts it on the slot; the adapter then applies
    the Library header's Drop applies to setting (replace / linked / unique) and locks the
    part. A native Lighting preset collection drop becomes ``apply_studio_preset``.
    """
    adapter = _sub(module, "ui.drop_adapter")
    library = _sub(module, "ui.library")
    lighting_builder = _sub(module, "ui.lighting_builder")
    lighting_core = _sub(module, "core.lighting")
    _set_drop_mode("replace")
    _clean_scene()
    base = bpy.data.materials.new("Native Base")
    part_a = _cube("Native Part A", (0.0, 0.0, 0.0), [base])
    part_b = _cube("Native Part B", (3.0, 0.0, 0.0), [base])
    adapter.sync_snapshot(bpy.context)
    assert adapter.adopt_native_drops(bpy.context, force=True) == NO_DROPS

    def native_material_drop(part, material_name: str) -> None:
        material = library.ensure_asset_material("Plinth Finishes", material_name)
        assert material is not None
        part.data.materials[0] = material
        part.data.update_tag()
        part.update_tag()
        bpy.context.view_layer.update()

    # replace: the finish lands on the dropped-on part only and locks it.
    native_material_drop(part_a, "White Gloss Plastic")
    summary = adapter.adopt_native_drops(bpy.context, force=True)
    assert len(summary["materials"]) == 1 and summary["presets"] == [], summary
    entry = summary["materials"][0]
    assert entry["mode"] == "replace" and entry["drop_mode"] == "replace", entry
    assert entry["native"] is True and entry["target_part"] == "Native Part A", entry
    assert part_a.data.materials[0].get("plinth_finish_id") == "plastic_white_gloss"
    assert part_b.data.materials[0] == base
    assert part_a.get("plinth_finish_locked") is True
    assert not part_b.get("plinth_finish_locked")
    # The adapter finished the drop once; the next depsgraph tick has nothing left to do.
    assert adapter.adopt_native_drops(bpy.context, force=True) == NO_DROPS

    # linked (Drop applies to: Same finish): a native drop of Black Matte on Part A replaces
    # the finish on every part that used White Gloss Plastic (Part A and Part B).
    native_material_drop(part_b, "White Gloss Plastic")
    plain = adapter.adopt_native_drops(bpy.context, force=True)
    assert len(plain["materials"]) == 1, plain
    assert part_a.data.materials[0].get("plinth_finish_id") == "plastic_white_gloss"
    assert part_b.data.materials[0].get("plinth_finish_id") == "plastic_white_gloss"
    _set_drop_mode("linked")
    try:
        native_material_drop(part_a, "Black Matte Plastic")
        summary = adapter.adopt_native_drops(bpy.context, force=True)
    finally:
        _set_drop_mode("replace")
    assert len(summary["materials"]) == 1, summary
    entry = summary["materials"][0]
    assert entry["mode"] == "linked" and entry["drop_mode"] == "linked", entry
    assert sorted(item["part"] for item in entry["changed"]) == [
        "Native Part A",
        "Native Part B",
    ], entry
    for part in (part_a, part_b):
        assert part.data.materials[0].get("plinth_finish_id") == "plastic_black_matte"
        assert part.get("plinth_finish_locked") is True, part.name

    # unique (Drop applies to: New copy): a private copy for the dropped-on part only.
    _set_drop_mode("unique")
    try:
        native_material_drop(part_b, "Red Gloss Plastic")
        summary = adapter.adopt_native_drops(bpy.context, force=True)
    finally:
        _set_drop_mode("replace")
    assert len(summary["materials"]) == 1, summary
    entry = summary["materials"][0]
    assert entry["mode"] == "unique" and entry["drop_mode"] == "unique", entry
    unique = part_b.data.materials[0]
    assert unique.get("plinth_finish_id") == "plastic_red_gloss"
    assert unique.get("plinth_unique_copy") is True and unique.name != "Red Gloss Plastic"
    assert part_a.data.materials[0].get("plinth_finish_id") == "plastic_black_matte"
    copies = [m.name for m in bpy.data.materials if m.get("plinth_unique_copy")]
    assert copies == [unique.name], copies

    # A native Lighting preset collection drop becomes apply_studio_preset: the appended
    # collection is removed and the rig, ground and world of that preset are built.
    scene = bpy.context.scene
    lighting_blend = Path(library.plinth_library_dir()) / "lighting.blend"
    preset = lighting_core.preset("soft_grey")
    with bpy.data.libraries.load(str(lighting_blend), assets_only=True) as (src, dst):
        names = [name for name in src.collections if name == "Soft grey"]
        assert names == ["Soft grey"], list(src.collections)
        dst.collections = list(names)
    dropped_collection = dst.collections[0]
    assert dropped_collection is not None
    scene.collection.children.link(dropped_collection)
    bpy.context.view_layer.update()
    summary = adapter.adopt_native_drops(bpy.context, force=True)
    assert summary["presets"] == [{"preset_id": "soft_grey", "applied": True}], summary
    assert summary["materials"] == [], summary
    # The raw appended collection was thrown away: its unconfigured ground is gone, the scene
    # holds exactly one preset rig collection and the objects were re-made by the preset.
    assert bpy.data.objects.get("Ground – Soft grey") is None, sorted(
        obj.name for obj in bpy.data.objects
    )
    rigs = [c for c in bpy.data.collections if c.get("plinth_preset_id") == "soft_grey"]
    assert [c.name for c in rigs] == ["Soft grey"], [c.name for c in bpy.data.collections]
    studio = bpy.data.collections.get("Studio")
    assert studio is not None, [c.name for c in bpy.data.collections]
    assert studio.name in scene.collection.children, list(scene.collection.children.keys())
    assert rigs[0].name in studio.children, list(studio.children.keys())
    softboxes = lighting_builder.softbox_objects(scene)
    assert len(softboxes) == len(preset.softboxes), [obj.name for obj in softboxes]
    assert sorted(obj.name for obj in softboxes) == sorted(
        f"Softbox {spec.label}" for spec in preset.softboxes
    ), [obj.name for obj in softboxes]
    for obj in softboxes:
        assert str(obj.get("plinth_preset_id", "")) == "soft_grey", (obj.name, obj.keys())
    ground = bpy.data.objects.get(lighting_builder.GROUND_OBJECT_NAME)
    assert ground is not None and ground.get("plinth_preset_id") == "soft_grey"
    assert scene.world is not None and f" {preset.name}" in scene.world.name, scene.world.name
    assert adapter.adopt_native_drops(bpy.context, force=True) == NO_DROPS
    print(
        "LIBRARY_NATIVE_DROPS_OK",
        "replace/linked/unique material drops + soft_grey preset collection",
        unique.name,
    )


def check_rules(module: str) -> None:
    import_ops = _sub(module, "ui.import_ops")
    finish_rules = _sub(module, "ui.finish_rules")
    rules_core = _sub(module, "core.rules")
    finishes = _sub(module, "core.finishes")
    repo = _repo_root()
    expected = json.loads((repo / "tests" / "data" / "expected_rules.json").read_text("utf-8"))
    _clean_scene()
    response = import_ops.import_cad_into_scene(
        bpy.context,
        str(repo / "tests" / "data" / "assembly_colours.step"),
        quality="draft",
        apply_rules=True,
    )
    summary = response["finish_rules"]
    assert summary["warnings"] == [], summary["warnings"]
    actual = [
        {
            "part": item["part"],
            "slot": item["slot"],
            "cad_colour": item["colour"],
            "rule": item["rule"],
            "pattern": rules_core.DEFAULT_RULE_SET.rules[item["rule"]].pattern,
            "finish_id": item["finish_id"],
            "finish_name": finishes.FINISH_LIBRARY_BY_ID[item["finish_id"]].name,
        }
        for item in summary["assignments"]
    ]
    assert actual == expected["expected_assignments"], (actual, expected["expected_assignments"])
    for part_name, colours in expected["expected_unchanged"].items():
        obj = bpy.data.objects[part_name]
        names = [material.name for material in obj.data.materials]
        assert names == [f"CAD {colour}" for colour in colours], (part_name, names, colours)

    # CAD colours are remembered per slot; manual overrides survive Apply Rules Now.
    assert json.loads(bpy.data.objects["Face Plate"]["plinth_cad_colours"]) == [
        "#2980B9",
        "#27AE60",
        "#8E44AD",
    ]
    insert = bpy.data.objects["Insert"]
    bracket = bpy.data.objects["Bracket"]
    assert bpy.ops.plinth.drop_finish(asset="plastic_red_gloss", object_name="Insert") == {
        "FINISHED"
    }
    assert insert.get("plinth_finish_locked") is True
    finish_rules.set_part_locked(bracket, True)
    report = finish_rules.apply_rules_now(bpy.context)
    assert insert.data.materials[0].get("plinth_finish_id") == "plastic_red_gloss"
    assert bracket.data.materials[0].get("plinth_finish_id") == "aluminium_bead_blast"
    assert sorted(report["skipped_locked"]) == ["Bracket", "Insert"], report["skipped_locked"]
    assert report["assigned"] == 0, report["assigned"]
    # Forcing re-applies the rules using the recorded CAD colours and unlocks those parts.
    forced = finish_rules.apply_rules_now(bpy.context, force=True)
    assert insert.data.materials[0].get("plinth_finish_id") == "aluminium_bead_blast"
    assert bracket.data.materials[0].get("plinth_finish_id") == "aluminium_bead_blast"
    assert forced["assigned"] == 2, forced["assigned"]
    assert sorted(forced["unlocked"]) == ["Bracket", "Insert"], forced["unlocked"]
    assert not finish_rules.is_part_locked(insert) and not finish_rules.is_part_locked(bracket)
    stored = json.loads(bpy.context.scene["plinth_rules_json"])
    assert stored["plinth_name"] == "Default" and len(stored["plinth_rules"]) == 10

    # Presets: save, load, add a rule, delete.
    assert bpy.ops.plinth.finish_rules_preset_add(name="Probe Rules") == {"FINISHED"}
    assert "Probe Rules" in finish_rules.rule_set_names()
    assert bpy.ops.plinth.finish_rules_set(name="Probe Rules") == {"FINISHED"}
    assert bpy.context.scene["plinth_rules_set"] == "Probe Rules"
    assert bpy.context.scene.plinth_rule_set == "Probe Rules"
    bpy.context.scene.plinth_rule_set = "Default"
    assert bpy.context.scene["plinth_rules_set"] == "Default"
    bpy.context.scene.plinth_rule_set = "Probe Rules"
    assert bpy.context.scene["plinth_rules_set"] == "Probe Rules"
    assert bpy.ops.plinth.finish_rules_add(
        match="name", pattern="*Clamp*", target="rubber_black"
    ) == {"FINISHED"}
    edited = json.loads(bpy.context.scene["plinth_rules_json"])
    assert edited["plinth_rules"][-1]["plinth_target"] == "rubber_black"
    assert bpy.ops.plinth.finish_rules_remove(index=len(edited["plinth_rules"]) - 1) == {"FINISHED"}
    assert bpy.ops.plinth.finish_rules_preset_remove(name="Probe Rules") == {"FINISHED"}
    assert "Probe Rules" not in finish_rules.rule_set_names()
    assert bpy.ops.plinth.finish_rules_set(name="Default") == {"FINISHED"}

    # The import dialog applies rules by default; Simple Box (#4080C0) matches no default rule.
    assert bpy.ops.plinth.import_cad(
        filepath=str(repo / "tests" / "data" / "simple_box.step"), quality="draft"
    ) == {"FINISHED"}
    box = bpy.data.objects["Simple Box"]
    assert [material.name for material in box.data.materials] == ["CAD #4080C0"]
    assert bpy.ops.plinth.finish_rules_apply() == {"FINISHED"}
    print("LIBRARY_RULES_OK", [(item["part"], item["finish_id"]) for item in actual])


def check_foreign_library(module: str) -> None:
    """Criterion 9: material assets made in stock Blender appear, drop and can be rule targets."""
    library = _sub(module, "ui.library")
    finish_rules = _sub(module, "ui.finish_rules")
    rules_core = _sub(module, "core.rules")
    prefs = bpy.context.preferences.filepaths.asset_libraries
    temp = Path(tempfile.mkdtemp(prefix="plinth-foreign-lib-"))
    try:
        folder = temp / "Foreign Lab"
        result = _run_stock("stock_foreign_library.py", str(folder))
        assert "STOCK_FOREIGN_LIBRARY_OK" in (result.stdout or ""), result.stdout
        prefs.new(name="Foreign Lab", directory=str(folder))
        index = library.refresh_library()
        foreign = [asset for asset in index.assets if asset.library == "Foreign Lab"]
        assert sorted(asset.name for asset in foreign) == ["Stock Felt", "Stock Vinyl"], foreign
        for asset in foreign:
            assert asset.catalog == "Stock/Soft", asset.catalog
            assert asset.kind == library.library_core.KIND_ASSET
            assert not asset.finish_id and asset.is_plinth_finish is False
            assert library.preview_for(asset.key).valid, asset.name
            assert asset.path.replace("\\", "/").startswith(str(folder).replace("\\", "/"))
        state = library.state()
        state.tab = "Finishes"
        state.search = ""
        state.catalog = ""
        state.favourites_only = False
        visible = {asset.key for asset in library.visible_assets()}
        assert {"Foreign Lab/Stock Felt", "Foreign Lab/Stock Vinyl"} <= visible
        folders = library.folders_for_tab()
        assert any(
            folder.library == "Foreign Lab" and folder.catalog == "Stock/Soft" for folder in folders
        )

        _clean_scene()
        part_one = _cube("Foreign Part 1")
        part_two = _cube("Foreign Part 2")
        for _ in range(5):
            assert bpy.ops.plinth.drop_finish(
                asset="asset:Foreign Lab/Stock Vinyl", object_name="Foreign Part 1"
            ) == {"FINISHED"}
        copies = [
            material.name
            for material in bpy.data.materials
            if material.get("plinth_asset_library") == "Foreign Lab"
            and material.get("plinth_asset_name") == "Stock Vinyl"
        ]
        assert copies == ["Stock Vinyl"], copies
        assert bpy.ops.plinth.drop_finish(
            asset="asset:Foreign Lab/Stock Felt", object_name="Foreign Part 2"
        ) == {"FINISHED"}
        assert part_one.data.materials[0].get("plinth_asset_name") == "Stock Vinyl"
        assert part_two.data.materials[0].get("plinth_asset_name") == "Stock Felt"
        assert part_one.data.materials[0] != part_two.data.materials[0]

        finish_rules.add_rule_to_scene(
            bpy.context.scene,
            rules_core.Rule("name", "*Foreign Part 2*", "asset:Foreign Lab/Stock Vinyl"),
        )
        summary = finish_rules.apply_rules_now(bpy.context, force=True)
        assert part_two.data.materials[0].get("plinth_asset_name") == "Stock Vinyl", summary
        assert summary["warnings"] == [], summary["warnings"]
        print("LIBRARY_FOREIGN_OK", copies, "dropped 5x once; rule target applied")
    finally:
        for entry in list(prefs):
            if entry.name == "Foreign Lab":
                prefs.remove(entry)
        shutil.rmtree(temp, ignore_errors=True)
        library.refresh_library()


def check_my_finishes(module: str) -> None:
    """Criterion 10: Save to My Finishes round trip through stock Blender (append + render)."""
    library = _sub(module, "ui.library")
    temp = Path(tempfile.mkdtemp(prefix="plinth-my-finishes-"))
    try:
        _clean_scene()
        part = _cube("SavePart")
        starter = bpy.data.materials.new("Part Starter")
        part.data.materials.append(starter)
        bpy.context.view_layer.objects.active = part
        part.select_set(True)
        assert bpy.ops.plinth.drop_finish(asset="plastic_black_matte", object_name="SavePart") == {
            "FINISHED"
        }
        material = part.data.materials[0]
        signature = _node_signature(material)
        assert signature, "the saved finish must have a node graph"
        assert bpy.ops.plinth.library_save_finish() == {"FINISHED"}
        index = library.get_index()
        saved = [
            asset
            for asset in index.assets
            if asset.library == "My Finishes" and asset.name == "Black Matte Plastic"
        ]
        assert len(saved) == 1, [
            asset.name for asset in index.assets if asset.library == "My Finishes"
        ]
        asset = saved[0]
        assert asset.catalog == library.MY_FINISHES_CATALOG_PATH, asset.catalog
        assert asset.finish_id == "plastic_black_matte"
        assert library.preview_for(asset.key).valid
        folder = library.my_finishes_dir()
        blends = sorted(path.name for path in folder.glob("*.blend"))
        assert blends == ["Black Matte Plastic.blend"], blends
        assert (folder / "blender_assets.cats.txt").is_file()
        signature_file = temp / "signature.json"
        signature_file.write_text(json.dumps(signature), encoding="utf-8")
        render_png = temp / "my_finishes_render.png"
        result = _run_stock(
            "stock_my_finishes_check.py",
            str(folder),
            "Black Matte Plastic",
            str(signature_file),
            str(render_png),
        )
        lines = [
            line
            for line in (result.stdout or "").splitlines()
            if line.startswith("STOCK_MY_FINISHES_JSON ")
        ]
        assert lines, result.stdout
        info = json.loads(lines[-1].split(" ", 1)[1])
        assert info["plinth_addons"] == [], info["plinth_addons"]
        assert info["asset"] is True and info["catalog"] == library.MY_FINISHES_CATALOG_UUID
        assert info["file"] == "Black Matte Plastic.blend"
        assert info["preview"] == [256, 256], info["preview"]
        assert info["signature_matches"] is True, (info["signature"], signature)
        assert info["nodes"] >= 2 and info["links"] >= 1
        assert info["render_exists"] is True, info
        print(
            "LIBRARY_MY_FINISHES_OK",
            info["file"],
            "nodes",
            info["nodes"],
            "links",
            info["links"],
            "groups",
            info["node_groups"],
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def check_stock_roundtrip(module: str) -> None:
    """Criterion 8: rules + lock metadata survive a stock round trip; stock materials load."""
    library = _sub(module, "ui.library")
    finish_rules = _sub(module, "ui.finish_rules")
    rules_core = _sub(module, "core.rules")
    plinth_props = _sub(module, "ui.plinth_props")
    compat_core = _sub(module, "core.compat")
    temp = Path(tempfile.mkdtemp(prefix="plinth-rules-roundtrip-"))
    try:
        _clean_scene()
        rule_part = _cube("RulePart")
        locked_part = _cube("LockedPart")
        starter = bpy.data.materials.new("Start")
        rule_part.data.materials.append(starter)
        locked_part.data.materials.append(starter)
        assert bpy.ops.plinth.drop_finish(
            asset="plastic_white_gloss", object_name="LockedPart"
        ) == {"FINISHED"}
        preset = rules_core.RuleSet(
            name="Round Trip",
            rules=(rules_core.Rule("name", "*RulePart*", "plastic_black_matte"),),
        )
        rules_core.save_rule_preset(finish_rules.presets_dir(), preset)
        finish_rules.set_scene_rule_set(bpy.context.scene, "Round Trip")
        fixture = temp / "rules_roundtrip.blend"
        stock_file = temp / "rules_roundtrip_stock.blend"
        snapshot_file = temp / "snapshot.json"
        bpy.ops.wm.save_as_mainfile(filepath=str(fixture))
        _run_stock("stock_rules_roundtrip.py", str(fixture), str(stock_file), str(snapshot_file))
        snapshot = json.loads(snapshot_file.read_text("utf-8"))
        assert snapshot["plinth_addons"] == [], snapshot["plinth_addons"]
        assert snapshot["rules_set"] == "Round Trip"
        assert json.loads(snapshot["rules_json"])["plinth_name"] == "Round Trip"
        assert snapshot["locked"] == {"LockedPart": True}, snapshot["locked"]
        assert snapshot["part_finish_ids"]["LockedPart"] == "plastic_white_gloss"
        assert snapshot["part_finish_ids"]["RulePart"] == ""
        assert snapshot["saved"] is True
        # Without the preset file, the scene's stored rule set JSON still resolves.
        rules_core.delete_rule_preset(finish_rules.presets_dir(), "Round Trip")
        bpy.ops.wm.open_mainfile(filepath=str(stock_file))
        scene = bpy.context.scene
        restored = finish_rules.current_rule_set(scene)
        assert restored.name == "Round Trip" and restored.rules == preset.rules, restored
        locked = bpy.data.objects["LockedPart"]
        assert locked.get("plinth_finish_locked") is True and finish_rules.is_part_locked(locked)
        assert locked.data.materials[0].get("plinth_finish_id") == "plastic_white_gloss"
        stock_material = bpy.data.objects["RulePart"].data.materials[0]
        assert stock_material.name == "Stock Vinyl" and not stock_material.get("plinth_finish_id")
        source = library.source_from_material(stock_material)
        assert source.material_name == "Stock Vinyl" and not source.is_empty
        assert library.material_finish_name(stock_material) == "Stock Vinyl"
        label = plinth_props.material_finish_label(stock_material)
        assert label == compat_core.CUSTOM_FINISH_LABEL, label
        colour_hex = finish_rules.material_colour_hex(stock_material)
        assert colour_hex.startswith("#") and len(colour_hex) == 7, colour_hex
        summary = finish_rules.apply_rules_now(bpy.context)
        assert summary["warnings"] == [], summary["warnings"]
        assert bpy.data.objects["RulePart"].data.materials[0].get("plinth_finish_id") == (
            "plastic_black_matte"
        )
        assert bpy.data.objects["LockedPart"].data.materials[0].get("plinth_finish_id") == (
            "plastic_white_gloss"
        )
        print("LIBRARY_STOCK_ROUNDTRIP_OK", label, colour_hex)
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def main() -> int:
    module = _module_arg()
    result = bpy.ops.preferences.addon_enable(module=module)
    assert result == {"FINISHED"}, result
    check_registration(module)
    check_drops(module)
    check_asset_shelf_drag(module)
    check_native_drops(module)
    check_rules(module)
    check_foreign_library(module)
    check_my_finishes(module)
    check_stock_roundtrip(module)
    print("LIBRARY_PROBE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

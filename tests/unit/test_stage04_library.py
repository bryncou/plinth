# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 04 pure tests: Library catalogs/search/favourites, drops and the Scene tree."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from plinth.core import drops, library, scene_tree, studio


def _asset(
    name: str,
    *,
    lib: str = "Plinth Finishes",
    kind: str = library.KIND_PLINTH,
    finish_id: str = "",
    catalog: str = "Finishes/Plastics",
    description: str = "",
) -> library.LibraryAsset:
    return library.LibraryAsset(
        library=lib,
        name=name,
        kind=kind,
        finish_id=finish_id or name.lower().replace(" ", "_"),
        catalog=catalog,
        description=description,
    )


def _sixty_assets() -> list[library.LibraryAsset]:
    categories = ("Finishes/Plastics", "Finishes/Metals", "Finishes/Paint", "Finishes/Glass")
    assets = []
    for index in range(60):
        assets.append(
            _asset(
                f"Finish {index:02d}",
                catalog=categories[index % len(categories)],
                description=("matte plastic" if index % 2 == 0 else "polished metal"),
            )
        )
    return assets


def test_asset_key_reference_and_round_trip() -> None:
    asset = _asset("Black Matte Plastic", finish_id="plastic_black_matte")
    assert asset.key == "Plinth Finishes/Black Matte Plastic"
    assert asset.asset_reference == "asset:Plinth Finishes/Black Matte Plastic"
    assert asset.is_plinth_finish
    payload = json.loads(json.dumps(asset.to_dict()))
    assert library.LibraryAsset.from_dict(payload) == asset
    other = library.LibraryAsset(
        library="My Materials", name="Knurled Rubber", kind=library.KIND_ASSET
    )
    assert not other.is_plinth_finish
    assert other.catalog_label == library.UNCATEGORISED


def test_library_grouping_rank_puts_plinth_my_finishes_user_essentials() -> None:
    assets = [
        _asset("Grey", lib="Essentials", kind=library.KIND_ASSET, finish_id=""),
        _asset("UserMat", lib="User Library", kind=library.KIND_ASSET, finish_id=""),
        _asset("Mine", lib="My Finishes", kind=library.KIND_ASSET, finish_id=""),
        _asset("White Satin Plastic"),
    ]
    grouped = library.group_by_library(assets)
    assert [name for name, _items in grouped] == [
        "Plinth Finishes",
        "My Finishes",
        "User Library",
        "Essentials",
    ]
    assert library.library_rank("Plinth Finishes") < library.library_rank("My Finishes")
    assert library.library_rank("My Finishes") < library.library_rank("Something Else")
    assert library.library_rank("Something Else") < library.library_rank("Essentials")


def test_catalog_tree_nests_folders_and_counts() -> None:
    assets = [
        _asset("A", catalog="Finishes/Metals/Aluminium"),
        _asset("B", catalog="Finishes/Metals/Steel"),
        _asset("C", catalog="Finishes/Plastics"),
        _asset("D", catalog=""),
        _asset("E", lib="My Finishes", kind=library.KIND_ASSET, finish_id="", catalog="Saves"),
    ]
    folders = library.catalog_tree(assets)
    labels = [(folder.library, folder.label, folder.depth, folder.count) for folder in folders]
    assert ("Plinth Finishes", "Plinth Finishes", 0, 4) in labels
    assert ("Plinth Finishes", "Finishes", 1, 3) in labels
    assert ("Plinth Finishes", "Metals", 2, 2) in labels
    assert ("Plinth Finishes", "Aluminium", 3, 1) in labels
    assert ("Plinth Finishes", "Plastics", 2, 1) in labels
    assert ("Plinth Finishes", library.UNCATEGORISED, 1, 1) in labels
    assert ("My Finishes", "Saves", 1, 1) in labels
    assert library.catalog_parts("Finishes/Metals/Aluminium") == ["Finishes", "Metals", "Aluminium"]
    metals = next(folder for folder in folders if folder.label == "Metals")
    assert library.folder_key("Plinth Finishes", "Finishes/Metals") == metals.path
    # Selecting a folder keeps its children.
    assert library.in_catalog(assets[0], metals.library, metals.catalog)
    assert not library.in_catalog(assets[2], metals.library, metals.catalog)
    assert library.in_catalog(assets[2], "Plinth Finishes", "")


def test_filter_by_library_catalog_and_favourites() -> None:
    assets = [
        _asset("A", catalog="Finishes/Metals"),
        _asset("B", catalog="Finishes/Plastics"),
        _asset("C", lib="My Finishes", kind=library.KIND_ASSET, finish_id="", catalog=""),
    ]
    favourites = {assets[1].key, assets[2].key}
    assert [a.name for a in library.filter_assets(assets, library="My Finishes")] == ["C"]
    assert [
        a.name
        for a in library.filter_assets(assets, library="Plinth Finishes", catalog="Finishes/Metals")
    ] == ["A"]
    assert [
        a.name for a in library.filter_assets(assets, favourites_only=True, favourites=favourites)
    ] == ["B", "C"]


def test_search_matches_all_terms_best_first_and_is_fast_for_60_assets() -> None:
    assets = _sixty_assets()
    results, elapsed_ms = library.timed_search(assets, "metals polished")
    assert results and all(
        "metals" in a.catalog.lower() or "metal" in a.search_text() for a in results
    )
    assert all("polished" in a.search_text() for a in results)
    top = library.search(assets, "finish 07")
    assert top[0].name == "Finish 07"
    # Prefix match on the name outranks a description-only match.
    ranked = library.search(assets, "metal")
    assert ranked[0].name == "Finish 01"
    assert library.search(assets, "nomatchtoken") == []
    assert len(library.search(assets, "")) == 60
    started = time.perf_counter()
    for query in ("", "plastic", "finish 5", "glass polished", "zz"):
        results, elapsed_ms = library.timed_search(assets, query)
        assert elapsed_ms < 100.0, (query, elapsed_ms)
    assert time.perf_counter() - started < 1.0


def test_tabs_and_placeholders() -> None:
    assert studio.LIBRARY_TABS == ("Finishes", "Lighting", "Backdrops", "Textures")
    assets = _sixty_assets()[:3]
    preset = library.LibraryAsset(
        library="Plinth Lighting",
        name="Clean white",
        kind=library.KIND_PRESET,
        preset_id="clean_white",
        catalog="Lighting/Bright",
        description="Bright white seamless studio",
    )
    mixed = [*assets, preset]
    assert library.tab_assets("Finishes", mixed) == assets
    assert library.tab_assets("Lighting", mixed) == [preset]
    assert preset.is_lighting_preset and not preset.is_plinth_finish
    assert not assets[0].is_lighting_preset
    assert library.tab_placeholder("Finishes") == ""
    assert library.tab_placeholder("Lighting") == ""
    for tab in ("Backdrops", "Textures"):
        assert library.tab_assets(tab, mixed) == []
        assert library.tab_placeholder(tab)
    # preset_id survives the clipboard/drop serialisation round trip.
    assert library.LibraryAsset.from_dict(preset.to_dict()) == preset
    assert preset.to_dict()["plinth_preset_id"] == "clean_white"


def test_favourites_json_round_trip_and_toggle(tmp_path: Path) -> None:
    path = tmp_path / "config" / "plinth_favourites.json"
    assert library.load_favourites(path) == set()
    saved = library.save_favourites(path, ["a/b", "c/d", "a/b"])
    assert saved == path and path.is_file()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"plinth_schema": 1, "plinth_favourites": ["a/b", "c/d"]}
    assert library.load_favourites(path) == {"a/b", "c/d"}
    updated = library.toggle_favourite(library.load_favourites(path), "a/b")
    assert updated == {"c/d"}
    assert library.toggle_favourite(updated, "e/f") == {"c/d", "e/f"}
    path.write_text("not json", encoding="utf-8")
    assert library.load_favourites(path) == set()
    path.write_text(json.dumps({"plinth_favourites": [1, "x", None]}), encoding="utf-8")
    assert library.load_favourites(path) == {"1", "x"}
    asset = _asset("A")
    assert library.is_favourite({asset.key}, asset)


# ---------------------------------------------------------------------------
# Drops


def _parts() -> list[drops.PartState]:
    return [
        drops.part_state("Housing", [drops.finish_key("plastic_black_matte")]),
        drops.part_state("Bracket", [drops.finish_key("plastic_black_matte")]),
        drops.part_state(
            "Face Plate",
            [
                drops.asset_key("My Materials", "Knurled Rubber"),
                drops.finish_key("glass_clear"),
                "",
            ],
        ),
        drops.part_state("Loose", []),
    ]


def test_modifier_mode_shift_alt_and_both() -> None:
    assert drops.modifier_mode() == drops.MODE_REPLACE
    assert drops.modifier_mode(shift=True) == drops.MODE_LINKED
    assert drops.modifier_mode(alt=True) == drops.MODE_UNIQUE
    assert drops.modifier_mode(shift=True, alt=True) == drops.MODE_UNIQUE


def test_drop_on_part_replaces_only_that_slot() -> None:
    source = drops.DropSource(finish_id="plastic_white_gloss", label="White Gloss Plastic")
    plan = drops.plan_drop(_parts(), target_part="Housing", target_slot=0, source=source)
    assert plan.mode == drops.MODE_REPLACE
    assert plan.changes == (drops.SlotChange("Housing", 0, False),)
    assert plan.replaced_key == drops.finish_key("plastic_black_matte")
    # Multi-slot part: only the slot under the cursor changes.
    plan2 = drops.plan_drop(_parts(), target_part="Face Plate", target_slot=1, source=source)
    assert plan2.changes == (drops.SlotChange("Face Plate", 1, False),)
    assert plan2.replaced_key == drops.finish_key("glass_clear")


def test_shift_drop_is_linked_across_every_part_using_that_finish() -> None:
    source = drops.DropSource(
        asset_library="My Materials", asset_name="Knurled Rubber", label="Knurled Rubber"
    )
    plan = drops.plan_drop(
        _parts(), target_part="Housing", target_slot=0, source=source, mode=drops.MODE_LINKED
    )
    assert plan.changes == (
        drops.SlotChange("Housing", 0, False),
        drops.SlotChange("Bracket", 0, False),
    )
    # A finish used nowhere else replaces just the slot under the cursor.
    plan2 = drops.plan_drop(
        _parts(), target_part="Face Plate", target_slot=1, source=source, mode=drops.MODE_LINKED
    )
    assert plan2.changes == (drops.SlotChange("Face Plate", 1, False),)
    # An empty slot has no finish to share: only that slot changes.
    plan3 = drops.plan_drop(
        _parts(), target_part="Face Plate", target_slot=2, source=source, mode=drops.MODE_LINKED
    )
    assert plan3.changes == (drops.SlotChange("Face Plate", 2, False),)


def test_alt_drop_makes_a_unique_copy_for_that_part_only() -> None:
    source = drops.DropSource(finish_id="plastic_black_matte")
    plan = drops.plan_drop(
        _parts(), target_part="Bracket", target_slot=0, source=source, mode=drops.MODE_UNIQUE
    )
    assert plan.changes == (drops.SlotChange("Bracket", 0, True),)
    assert len(plan.changes) == 1


def test_plan_drop_reports_bad_inputs() -> None:
    source = drops.DropSource(finish_id="plastic_white_gloss")
    with pytest.raises(drops.DropError):
        drops.plan_drop(_parts(), target_part="Nope", target_slot=0, source=source)
    with pytest.raises(drops.DropError):
        drops.plan_drop(_parts(), target_part="Housing", target_slot=3, source=source)
    with pytest.raises(drops.DropError):
        drops.plan_drop(_parts(), target_part="Housing", target_slot=0, source=source, mode="bogus")
    with pytest.raises(drops.DropError):
        drops.plan_drop(_parts(), target_part="Housing", target_slot=0, source=drops.DropSource())


def test_source_keys_references_and_slot_clamping() -> None:
    assert drops.DropSource(finish_id="gold").key() == "finish:gold"
    assert drops.DropSource(finish_id="gold").reference() == "gold"
    asset = drops.DropSource(asset_library="My Materials", asset_name="Knurled Rubber")
    assert asset.key() == "asset:My Materials/Knurled Rubber"
    assert asset.reference() == "asset:My Materials/Knurled Rubber"
    assert asset.is_asset and not asset.is_empty
    plain = drops.DropSource(material_name="Stock Vinyl")
    assert plain.key() == "material:Stock Vinyl" and plain.reference() == "material:Stock Vinyl"
    assert drops.DropSource().is_empty
    assert drops.material_key(finish_id="gold") == "finish:gold"
    assert drops.material_key(asset_library="L", asset_name="N") == "asset:L/N"
    assert drops.material_key(material_name="M") == "material:M"
    assert drops.material_key() == ""
    assert drops.slot_under_cursor(5, 3) == 2
    assert drops.slot_under_cursor(-2, 3) == 0
    assert drops.slot_under_cursor(2, 0) == 0
    assert drops.toast_text("Picked", "Gold") == "Picked: Gold"
    assert drops.toast_text("Picked", "") == "Picked"


def test_clipboard_entry_round_trip() -> None:
    entry = drops.ClipboardEntry(finish_id="plastic_black_matte", label="Black Matte Plastic")
    assert entry.source().finish_id == "plastic_black_matte"
    assert drops.ClipboardEntry.from_dict(entry.to_dict()) == entry
    asset = drops.ClipboardEntry(asset_library="My Materials", asset_name="Knurled Rubber")
    assert drops.ClipboardEntry.from_dict(asset.to_dict()).source().is_asset
    plain = drops.ClipboardEntry(material_name="Stock Vinyl", label="Stock Vinyl")
    assert drops.ClipboardEntry.from_dict(plain.to_dict()).source().material_name == "Stock Vinyl"


# ---------------------------------------------------------------------------
# Scene tree


def _objects() -> list[scene_tree.TreeObject]:
    return [
        scene_tree.TreeObject(
            "Housing Base", scene_tree.KIND_MESH, "Housing", swatch="#C0392B", finish_label="A"
        ),
        scene_tree.TreeObject(
            "Housing Cover", scene_tree.KIND_MESH, "Housing", swatch="#F39C12", finish_label="B"
        ),
        scene_tree.TreeObject("Housing", scene_tree.KIND_EMPTY, "Root"),
        scene_tree.TreeObject("Root", scene_tree.KIND_EMPTY, ""),
        scene_tree.TreeObject("Loose Part", scene_tree.KIND_MESH, "", hidden=True),
        scene_tree.TreeObject("Gear", scene_tree.KIND_MESH, "Root"),
    ]


def test_scene_tree_rows_are_depth_first_with_select_targets() -> None:
    rows = scene_tree.build_rows(_objects())
    names = [row.name for row in rows]
    assert names == ["Loose Part", "Root", "Gear", "Housing", "Housing Base", "Housing Cover"]
    by_name = {row.name: row for row in rows}
    assert by_name["Root"].depth == 0 and by_name["Root"].select == (
        "Gear",
        "Housing Base",
        "Housing Cover",
    )
    assert by_name["Housing"].depth == 1
    assert by_name["Housing Base"].depth == 2
    assert by_name["Housing"].select == ("Housing Base", "Housing Cover")
    assert by_name["Root"].expandable and by_name["Root"].child_count == 2
    assert by_name["Housing Base"].swatch == "#C0392B"
    assert by_name["Housing Base"].finish_label == "A"
    # Hidden parts stay listed but are not visible.
    assert by_name["Loose Part"].hidden and not by_name["Loose Part"].visible
    assert by_name["Gear"].visible
    assert scene_tree.kind_for_type("MESH") == scene_tree.KIND_MESH
    assert scene_tree.kind_for_type("EMPTY") == scene_tree.KIND_EMPTY
    assert scene_tree.kind_for_type("CAMERA") == scene_tree.KIND_OTHER


def test_isolate_and_hide_targets_follow_the_hierarchy() -> None:
    objects = _objects()
    assert scene_tree.isolate_targets(objects, "Housing") == {
        "Housing",
        "Housing Base",
        "Housing Cover",
    }
    assert scene_tree.hide_targets(objects, "Housing") == {"Root", "Loose Part", "Gear"}
    assert scene_tree.isolate_targets(objects, "Gear") == {"Gear"}
    rows = scene_tree.build_rows(objects, isolated="Housing")
    assert [row.name for row in rows if row.isolated] == ["Housing"]
    assert (
        scene_tree.assembly_path(
            {"Housing Base": "Housing", "Housing": "Assembly Colours"}, "Housing Base"
        )
        == "Assembly Colours/Housing/Housing Base"
    )
    assert scene_tree.assembly_path({}, "Loose Part") == "Loose Part"
    assert scene_tree.assembly_path({"A": "B", "B": "A"}, "A") == "B/A"

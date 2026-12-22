# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 03 pure tests: finish-type specs, the Finishes library and colour helpers."""

from __future__ import annotations

import re

from plinth.core import colour, colour_books, finishes


def test_twelve_finish_types_with_six_or_fewer_basic_controls() -> None:
    expected = {
        "plastic",
        "soft_touch",
        "clear_plastic",
        "translucent",
        "rubber",
        "metal",
        "brushed_metal",
        "anodised",
        "paint",
        "metallic_paint",
        "glass",
        "emissive",
    }
    assert len(finishes.FINISH_TYPES) == 12
    assert set(finishes.finish_type_names()) == expected
    for finish in finishes.FINISH_TYPES:
        assert finish.basic, finish.name
        assert 1 <= len(finish.basic) <= finishes.MAX_BASIC_CONTROLS, finish.name
        assert 1 <= len(finish.basic_sockets) <= finishes.MAX_BASIC_CONTROLS, finish.name
        assert 1 <= len(finish.inspector_controls) <= finishes.MAX_BASIC_CONTROLS, finish.name
        assert finish.advanced, finish.name
        assert finish.group.startswith("PL_Type_"), finish.group
        # Socket names are unique inside one group, otherwise Blender would rename them.
        sockets = [control.socket for control in (*finish.basic_sockets, *finish.advanced)]
        assert len(sockets) == len(set(sockets)), finish.name
        for control in (*finish.basic, *finish.advanced):
            if control.kind == finishes.KIND_FLOAT:
                assert control.minimum < control.maximum, control.key
                assert control.minimum <= float(control.default) <= control.maximum, control.key
            if control.kind == finishes.KIND_CHOICE:
                assert control.is_socket and len(control.choices) >= 2, control.key
                assert int(control.default) < len(control.choices), control.key
            if control.kind == finishes.KIND_TOGGLE:
                assert isinstance(control.default, bool), control.key
            if control.kind == finishes.KIND_PRESET:
                assert control.socket == "", control.key
                assert not control.is_socket
                assert len(control.choices) == len(finishes.METAL_PRESETS) == 7


def test_finish_type_table_matches_the_design_controls() -> None:
    table = {
        "plastic": ["Colour", "Gloss", "Texture strength"],
        "soft_touch": ["Colour", "Softness"],
        "clear_plastic": ["Tint", "Clarity", "Gloss"],
        "translucent": ["Colour", "Light pass-through", "Thin wall"],
        "rubber": ["Colour", "Gloss"],
        "metal": ["Metal preset", "Colour", "Gloss"],
        "brushed_metal": ["Metal preset", "Brush direction", "Brush strength", "Gloss"],
        "anodised": ["Colour", "Gloss", "Bead-blast"],
        "paint": ["Colour", "Gloss", "Clearcoat"],
        "metallic_paint": [
            "Base colour",
            "Flake colour",
            "Flake size",
            "Flake amount",
            "Clearcoat gloss",
        ],
        "glass": ["Tint", "Frosted", "Refractive index"],
        "emissive": ["Colour", "Colour by Kelvin", "Kelvin", "Brightness"],
    }
    for name, labels in table.items():
        finish = finishes.finish_type(name)
        assert [control.label for control in finish.inspector_controls] == labels, name
    # Units designers expect: gloss/clarity/softness are percentages, Kelvin is a
    # colour temperature, the brush rotation is an angle, toggles are toggles.
    plastic = finishes.finish_type("plastic")
    gloss = plastic.control("gloss")
    assert gloss is not None and gloss.subtype == "PERCENTAGE"
    assert gloss.minimum == 0.0 and gloss.maximum == 100.0
    kelvin = finishes.finish_type("emissive").control("kelvin")
    assert kelvin is not None and kelvin.subtype == "COLOR_TEMPERATURE"
    assert (kelvin.minimum, kelvin.maximum) == (1500.0, 12000.0)
    rotation = finishes.finish_type("brushed_metal").control("rotation")
    assert rotation is not None and rotation.subtype == "ANGLE"
    assert rotation.maximum == 360.0
    assert finishes.finish_type("translucent").control("thin_wall").kind == "toggle"
    assert finishes.finish_type("anodised").control("bead_blast").kind == "toggle"
    assert finishes.finish_type("glass").has_volume is True
    assert finishes.finish_type("clear_plastic").has_volume is True


def test_metal_presets_write_colour_gloss_and_edge_tint() -> None:
    assert [preset.label for preset in finishes.METAL_PRESETS] == [
        "Aluminium",
        "Stainless",
        "Chrome",
        "Gold",
        "Copper",
        "Brass",
        "Titanium",
    ]
    chrome = finishes.preset_socket_defaults("metal", "chrome")
    assert set(chrome) == {"Colour", "Gloss", "Edge tint"}
    assert chrome["Gloss"] == 98.0
    assert chrome["Colour"][:3] == (0.549, 0.556, 0.554)
    brushed = finishes.preset_socket_defaults("brushed_metal", "gold")
    assert set(brushed) == {"Colour", "Gloss"}
    assert finishes.preset_socket_defaults("metal", "not-a-preset") == {}
    # Round trip: a preset's values are recognised as that preset, others are custom.
    metal = finishes.finish_type("metal")
    values = {
        control.socket: control.default
        for control in (*metal.basic_sockets, *metal.advanced_sockets)
    }
    assert finishes.matching_preset("metal", values) == "aluminium"
    # Gloss is a separate Basic control: tuning it keeps the metal's name.
    values["Gloss"] = 55.0
    assert finishes.matching_preset("metal", values) == "aluminium"
    values["Colour"] = (0.1, 0.1, 0.1, 1.0)
    assert finishes.matching_preset("metal", values) == finishes.CUSTOM_PRESET_KEY
    assert finishes.matching_preset("plastic", values) == ""


def test_starter_library_has_sixty_or_more_curated_finishes() -> None:
    library = finishes.FINISH_LIBRARY
    assert len(library) >= 60, len(library)
    ids = [spec.id for spec in library]
    names = [spec.name for spec in library]
    assert len(ids) == len(set(ids)), "duplicate finish id"
    assert len(names) == len(set(names)), "duplicate finish name"
    slug = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
    for spec in library:
        assert slug.match(spec.id), spec.id
        assert spec.category in finishes.CATEGORIES, spec.id
        assert spec.type in finishes.finish_type_names(), spec.id
        assert spec.codes == ()
        # Every parameter must be a real control of the type with a valid value.
        finish = spec.finish_type
        for key, value in spec.params.items():
            control = finish.control(key)
            assert control is not None, f"{spec.id}: unknown control {key}"
            if control.kind == finishes.KIND_FLOAT:
                assert control.minimum <= float(value) <= control.maximum, (spec.id, key)
            elif control.kind == finishes.KIND_COLOUR:
                assert len(value) == 3, spec.id
                assert all(0.0 <= float(channel) <= 1.0 for channel in value), spec.id
            elif control.kind == finishes.KIND_TOGGLE:
                assert isinstance(value, bool), (spec.id, key)
            elif control.kind == finishes.KIND_PRESET:
                assert value in finishes.METAL_PRESET_BY_KEY, (spec.id, key)
        defaults = spec.socket_defaults()
        assert defaults, spec.id
        allowed = {control.socket for control in (*finish.basic_sockets, *finish.advanced_sockets)}
        for socket, value in defaults.items():
            assert socket in allowed, (spec.id, socket)
            assert value is not None
    counts = finishes.library_counts()
    assert counts["Plastics"] >= 16, counts
    assert counts["Metals"] >= 16, counts
    assert counts["Rubber & TPU"] >= 6, counts
    assert counts["Paint"] >= 8, counts
    assert counts["Glass"] >= 5, counts
    assert counts["Emissive"] >= 4, counts
    assert 1 <= counts["Textured"] <= 6, counts
    assert set(counts) == set(finishes.CATEGORIES)
    # Textured finishes each carry a CC0 texture file that is bundled.
    textured = [spec for spec in library if spec.category == "Textured"]
    assert len(textured) == 6
    for spec in textured:
        assert spec.texture.endswith(".jpg"), spec.id
    assert len(finishes.library_texture_files()) == 6
    # Gloss 0 = matte, chrome-like gloss is near 100.
    by_id = finishes.FINISH_LIBRARY_BY_ID
    assert by_id["plastic_black_matte"].params["gloss"] == 12.0
    assert by_id["chrome"].params["preset"] == "chrome"
    assert by_id["chrome"].socket_defaults()["Gloss"] == 98.0
    assert finishes.library_spec("chrome") is by_id["chrome"]
    assert finishes.library_spec("missing") is None


def test_catalog_file_defines_one_catalog_per_category() -> None:
    text = finishes.catalog_file_text()
    assert text.startswith("# SPDX-FileCopyrightText: 2026 Plinth contributors")
    assert "VERSION 1" in text
    for category in finishes.CATEGORIES:
        line = f"{finishes.catalog_uuid(category)}:{finishes.catalog_path(category)}:{category}"
        assert line in text, line
    uuids = [finishes.catalog_uuid(category) for category in finishes.CATEGORIES]
    assert len(set(uuids)) == len(uuids)
    for uuid in uuids:
        assert re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", uuid)
    assert finishes.catalog_path("Metals") == "Materials/Metals"
    # Stage 01b Step B2: the root catalog line for the Materials category exists too.
    from plinth.core import catalog

    assert f"{catalog.root_uuid('Materials')}:Materials:Materials" in text
    for spec in catalog.catalog_specs():
        assert spec.line() in text, spec.line()
    assert len({spec.uuid for spec in catalog.catalog_specs()}) == len(catalog.catalog_specs())
    for spec in catalog.catalog_specs():
        assert re.match(
            r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", spec.uuid
        )


def test_asset_browser_lists_66_finishes_once_never_132() -> None:
    """Stage 01b Step B: every catalog path and every finish asset is unique.

    The Asset Browser shows one tile per (library, asset name): 66 finishes, never 132
    (e.g. a finish listed once under the root catalog and once under its family).
    """
    from plinth.core import catalog, library

    specs = catalog.catalog_specs()
    assert len({spec.uuid for spec in specs}) == len(specs)
    assert len({spec.path for spec in specs}) == len(specs), [spec.path for spec in specs]
    # No catalog path is a stray duplicate of another (e.g. "Materials" vs "Materials/").
    stripped = [spec.path.replace("\\", "/").strip("/") for spec in specs]
    assert len(set(stripped)) == len(stripped), stripped
    library_finishes = finishes.FINISH_LIBRARY
    assert len(library_finishes) == 66
    assert len({spec.id for spec in library_finishes}) == 66
    assert len({spec.name for spec in library_finishes}) == 66
    assert len({spec.category for spec in library_finishes}) == len(finishes.CATEGORIES)
    # Each finish maps to exactly one "Plinth Finishes" asset key under Materials/<family>.
    keys = [f"Plinth Finishes/{spec.name}" for spec in library_finishes]
    assert len(set(keys)) == 66, keys
    assert library.PREFERRED_LIBRARY_ORDER[0] == "Plinth Finishes"
    paths = [f"{finishes.catalog_path(spec.category)}/{spec.name}" for spec in library_finishes]
    assert len(set(paths)) == 66, paths
    catalog_ids = {
        finishes.catalog_uuid(spec.category)
        for spec in library_finishes
        if spec.category in finishes.CATEGORIES
    }
    assert catalog_ids <= {spec.uuid for spec in specs}, catalog_ids


def test_finish_type_lookup_helpers() -> None:
    assert finishes.finish_type("plastic").group == "PL_Type_Plastic"
    assert finishes.finish_type("clear_plastic").group == "PL_Type_ClearPlastic"
    assert finishes.finish_type("brushed_metal").group == "PL_Type_BrushedMetal"
    assert finishes.finish_type_for_group("PL_Type_MetallicPaint").name == "metallic_paint"
    assert finishes.finish_type_for_group("PL_Type_Nope") is None
    assert finishes.type_defaults("glass")["ior"] == 1.52
    plastic = finishes.finish_type("plastic")
    assert finishes.clamp_control_value(plastic.control("gloss"), 140) == 100.0
    rubber_colour = finishes.finish_type("rubber").control("colour")
    assert finishes.clamp_control_value(rubber_colour, (2.0, -1.0, 0.5)) == (1.0, 0.0, 0.5, 1.0)


def test_colour_conversions_round_trip() -> None:
    assert colour.hex_to_rgb("#FF8000") == (1.0, 128 / 255.0, 0.0)
    assert colour.hex_to_rgb("ff8000") == colour.hex_to_rgb("#ff8000")
    assert colour.hex_to_rgb("#f80") == colour.hex_to_rgb("#ff8800")
    assert colour.rgb_to_hex(colour.hex_to_rgb("#2980B9")) == "#2980B9"
    for text in ("#000000", "#FFFFFF", "#2980B9", "#A1B2C3"):
        rgb = colour.hex_to_rgb(text)
        hsv = colour.rgb_to_hsv(rgb)
        back = colour.hsv_to_rgb(hsv)
        assert colour.rgb_to_hex(back) == text, text
    assert colour.rgb_to_hsv((1.0, 0.0, 0.0)) == (0.0, 1.0, 1.0)
    assert colour.rgb_to_hsv((0.5, 0.5, 0.5)) == (0.0, 0.0, 0.5)
    assert colour.hsv_to_rgb((1.0 / 3.0, 1.0, 1.0)) == (0.0, 1.0, 0.0)
    linear = colour.hex_to_linear_rgba("#808080")
    assert 0.21 < linear[0] < 0.22 and linear[3] == 1.0
    assert colour.linear_rgba_to_hex(linear).upper() == "#808080"
    described = colour.describe_rgb((1.0, 0.5, 0.0))
    assert described["hex"] == "#FF8000"
    assert described["hsv"] == [30.0, 100.0, 100.0]


def test_colour_books_hook_is_empty_by_default_and_accepts_a_licence_pack() -> None:
    colour_books.clear_books()
    try:
        assert colour_books.books() == ()
        assert colour_books.has_books() is False
        assert colour_books.lookup("ral:9016") is None
        assert colour_books.search("ral", "white") == ()
        book = colour_books.ColourBook(
            book="ral",
            name="RAL Classic",
            license="licensed",
            entries=(
                colour_books.ColourBookEntry("9016", "Traffic White", "#F1F0EA"),
                colour_books.ColourBookEntry("9005", "Jet Black", "#0E0E10"),
            ),
        )
        colour_books.register_book(book)
        assert colour_books.has_books() is True
        found = colour_books.lookup("ral:9016")
        assert found == {
            "book": "ral",
            "code": "9016",
            "name": "Traffic White",
            "hex": "#F1F0EA",
        }
        assert [entry.code for entry in colour_books.search("ral", "black")] == ["9005"]
        assert colour_books.format_code("RAL", " 9016 ") == "ral:9016"
        assert colour_books.parse_code("nonsense") == ("", "")
        colour_books.unregister_book("ral")
        assert colour_books.has_books() is False
    finally:
        colour_books.clear_books()

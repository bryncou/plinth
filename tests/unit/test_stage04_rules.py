# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 04 pure tests: delta E colour matching and Finish Rules (no bpy)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from plinth.core import colour, finishes, rules

REPO_ROOT = Path(__file__).resolve().parents[2]

# Sharma, Wu and Dalal (2005) CIEDE2000 reference pairs (a subset with the classic
# hue-discontinuity boundary pairs). Every pair must agree to 1e-4.
SHARMA_PAIRS = [
    ((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
    ((50.0, 3.1571, -77.2803), (50.0, 0.0, -82.7485), 2.8615),
    ((50.0, 2.8361, -74.0200), (50.0, 0.0, -82.7485), 3.4412),
    ((50.0, -1.3802, -84.2814), (50.0, 0.0, -82.7485), 1.0000),
    ((50.0, -1.1848, -84.8006), (50.0, 0.0, -82.7485), 1.0000),
    ((50.0, -0.9009, -85.5211), (50.0, 0.0, -82.7485), 1.0000),
    ((50.0, 0.0, 0.0), (50.0, -1.0, 2.0), 2.3669),
    ((50.0, -1.0, 2.0), (50.0, 0.0, 0.0), 2.3669),
    ((50.0, 2.49, -0.001), (50.0, -2.49, 0.0009), 7.1792),
    ((50.0, 2.49, -0.001), (50.0, -2.49, 0.0010), 7.1792),
    ((50.0, 2.49, -0.001), (50.0, -2.49, 0.0011), 7.2195),
    ((50.0, 2.49, -0.001), (50.0, -2.49, 0.0012), 7.2195),
    ((50.0, -0.001, 2.49), (50.0, 0.0009, -2.49), 4.8045),
    ((50.0, 2.5, 0.0), (50.0, 0.0, -2.5), 4.3065),
    ((50.0, 2.5, 0.0), (73.0, 25.0, -18.0), 27.1492),
    ((50.0, 2.5, 0.0), (61.0, -5.0, 29.0), 22.8977),
    ((50.0, 2.5, 0.0), (56.0, -27.0, -3.0), 31.9030),
    ((50.0, 2.5, 0.0), (58.0, 24.0, 15.0), 19.4535),
    ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
    ((63.0109, -31.0961, -5.8663), (62.8187, -29.7946, -4.0864), 1.2630),
    ((61.2901, 3.7196, -5.3901), (61.4292, 2.2480, -4.9620), 1.8731),
    ((35.0831, -44.1164, 3.7933), (35.0232, -40.0716, 1.5901), 1.8645),
    ((22.7233, 20.0904, -46.6940), (23.0331, 14.9730, -42.5619), 2.0373),
    ((36.4612, 47.8580, 18.3852), (36.2715, 50.5065, 21.2231), 1.4146),
    ((90.8027, -2.0831, 1.4410), (91.1528, -1.6435, 0.0447), 1.4441),
    ((90.9257, -0.5406, -0.9208), (88.6381, -0.8985, -0.7239), 1.5381),
    ((6.7747, -0.2908, -2.4247), (5.8714, -0.0985, -2.2286), 0.6377),
    ((2.0776, 0.0795, -1.1350), (0.9033, -0.0636, -0.5514), 0.9082),
]


def test_ciede2000_matches_sharma_reference_pairs() -> None:
    for lab1, lab2, expected in SHARMA_PAIRS:
        got = colour.delta_e_ciede2000(lab1, lab2)
        assert abs(got - expected) < 1e-4, (lab1, lab2, got, expected)
        assert abs(colour.delta_e_ciede2000(lab2, lab1) - got) < 1e-9


def test_cie76_is_euclidean_lab_distance() -> None:
    assert colour.delta_e_cie76((50.0, 0.0, 0.0), (50.0, 3.0, 4.0)) == pytest.approx(5.0)
    assert colour.delta_e_cie76((10.0, 10.0, 10.0), (10.0, 10.0, 10.0)) == 0.0


def test_lab_round_trip_and_hex_delta_e() -> None:
    for text in ("#000000", "#FFFFFF", "#7F8C8D", "#C0392B", "#2980B9"):
        lab = colour.hex_to_lab(text)
        rgb = colour.lab_to_rgb(lab)
        back = colour.rgb_to_hex(rgb)
        assert back == text, (text, lab, back)
    assert colour.hex_delta_e("#7F8C8D", "#7F8C8D") == pytest.approx(0.0, abs=1e-9)
    # Documented measurements from the Stage 04 work (CIEDE2000).
    assert colour.hex_delta_e("#ECF0F1", "#FFFFFF") == pytest.approx(3.72, abs=0.02)
    assert colour.hex_delta_e("#7F8C8D", "#808080") == pytest.approx(7.01, abs=0.02)
    assert colour.hex_delta_e("#95A5A6", "#808080") == pytest.approx(13.43, abs=0.02)
    assert colour.hex_delta_e("#1A1A1A", "#C0392B") == pytest.approx(37.62, abs=0.02)


def test_delta_e_matching_uses_tolerance_not_exact_hex() -> None:
    # #ECF0F1 is not #FFFFFF, but it is within 10 delta E of it.
    assert colour.colours_match_hex("#FFFFFF", "#ECF0F1", 10.0)
    assert not colour.colours_match_hex("#FFFFFF", "#ECF0F1", 2.0)
    assert colour.colours_match_hex("#7f8c8d", "#7F8C8D", 0.0)
    # CIEDE2000 and CIE76 disagree on grey: 7.01 vs ~5.9, so a 6.5 tolerance splits them.
    assert colour.colours_match_hex("#7F8C8D", "#808080", 6.5) is False
    assert colour.colours_match_hex("#7F8C8D", "#808080", 6.5, method="cie76") is True
    assert not colour.colours_match_hex("#7F8C8D", "#808080", 5.0)
    assert colour.colours_match_hex("#7F8C8D", "#808080", 8.0)
    with pytest.raises(ValueError):
        colour.hex_delta_e("#FFFFFF", "#000000", method="nope")


def test_parse_colour_pattern_forms() -> None:
    for text in ("#1A1A1A\u00b110", "#1A1A1A+/-10", "#1A1A1A+-10", " #1a1a1a \u00b1 10 "):
        parsed = rules.parse_colour_pattern(text)
        assert parsed.colour == "#1A1A1A", text
        assert parsed.tolerance == pytest.approx(10.0)
    plain = rules.parse_colour_pattern("#808080")
    assert plain.tolerance == rules.DEFAULT_COLOUR_TOLERANCE
    # A missing '#' is accepted (hex_to_rgb tolerates it); a non-hex colour is not.
    assert rules.parse_colour_pattern("1A1A1A\u00b110").colour == "#1A1A1A"
    with pytest.raises(rules.RuleError):
        rules.parse_colour_pattern("ZZZZZZ\u00b110")
    with pytest.raises(rules.RuleError):
        rules.parse_colour_pattern("#1A1A1A\u00b1-5")
    with pytest.raises(rules.RuleError):
        rules.parse_colour_pattern("red")


def test_text_patterns_glob_and_regex() -> None:
    assert rules.text_pattern_matches("*screw*", "M3 Screw Long")
    assert rules.text_pattern_matches("*Screw*", "m3 screw long")
    assert not rules.text_pattern_matches("*screw*", "Housing Base")
    assert rules.text_pattern_matches("*/Lens/*", "Camera/Lens/Front")
    assert not rules.text_pattern_matches("*/Lens/*", "Camera/Body/Front")
    assert rules.text_pattern_matches("re:^M[0-9]+$", "M12")
    assert not rules.text_pattern_matches("re:^M[0-9]+$", "M12a")
    with pytest.raises(rules.RuleError):
        rules.text_pattern_matches("re:[", "anything")


def test_targets_finish_id_and_asset_reference() -> None:
    finish = rules.parse_target("stainless_polished")
    assert finish.kind == rules.KIND_FINISH and finish.finish_id == "stainless_polished"
    asset = rules.parse_target("asset:My Materials/Knurled Rubber")
    assert asset.kind == rules.KIND_ASSET
    assert (asset.library, asset.asset_name) == ("My Materials", "Knurled Rubber")
    assert asset.reference == "asset:My Materials/Knurled Rubber"
    assert (
        rules.asset_target("My Materials", "Knurled Rubber") == "asset:My Materials/Knurled Rubber"
    )
    for bad in ("", "asset:", "asset:NoSlash", "asset:/Name", "asset:Lib/"):
        with pytest.raises(rules.RuleError):
            rules.parse_target(bad)
    # A material name may itself contain a slash: everything after the library is the name.
    nested = rules.parse_target("asset:Lib/Group/Name")
    assert (nested.library, nested.asset_name) == ("Lib", "Group/Name")


def test_default_rule_set_matches_brief() -> None:
    default = rules.DEFAULT_RULE_SET
    assert default.name == "Default" and default.builtin
    targets = {rule.target for rule in default.rules}
    assert {
        "plastic_black_matte",
        "plastic_white_gloss",
        "aluminium_bead_blast",
        "stainless_polished",
    } <= targets
    for finish_id in targets:
        assert finish_id in finishes.FINISH_LIBRARY_BY_ID, finish_id
    by_target: dict[str, list[str]] = {}
    for rule in default.rules:
        by_target.setdefault(rule.target, []).append(rule.pattern.lower())
    for keyword in ("screw", "bolt", "nut", "washer"):
        assert any(keyword in pattern for pattern in by_target["stainless_polished"]), keyword
    with pytest.raises(rules.RuleError):
        rules.save_rule_preset("/tmp/plinth-never", default)


def _assembly_colour_parts() -> list[rules.RulePart]:
    """The material slots of tests/data/assembly_colours.step as gen_cad.py defines them."""
    data = json.loads((REPO_ROOT / "tests" / "data" / "expected.json").read_text(encoding="utf-8"))
    face = data["files"]["assembly_colours.step"]["face_color_part"]
    assert face["name"] == "Face Plate" and face["material_slots"] == 3
    parts = [
        rules.RulePart("Housing Base", "Assembly Colours/Housing/Housing Base", "#C0392B"),
        rules.RulePart("Housing Cover", "Assembly Colours/Housing/Housing Cover", "#F39C12"),
        rules.RulePart(
            "Face Plate", "Assembly Colours/Housing/Face Plate", "#2980B9", slot_index=0
        ),
        rules.RulePart(
            "Face Plate", "Assembly Colours/Housing/Face Plate", "#27AE60", slot_index=1
        ),
        rules.RulePart(
            "Face Plate", "Assembly Colours/Housing/Face Plate", "#8E44AD", slot_index=2
        ),
        rules.RulePart("Bracket", "Assembly Colours/Mechanism/Drive/Bracket", "#7F8C8D"),
        rules.RulePart("Clamp 1", "Assembly Colours/Mechanism/Clamp 1", "#D35400"),
        rules.RulePart("Clamp 2", "Assembly Colours/Mechanism/Clamp 2", "#D35400"),
        rules.RulePart("Clamp 3", "Assembly Colours/Mechanism/Clamp 3", "#D35400"),
        rules.RulePart("Clamp 4", "Assembly Colours/Mechanism/Clamp 4", "#D35400"),
        rules.RulePart("Shaft", "Assembly Colours/Mechanism/Drive/Shaft", "#34495E"),
        rules.RulePart("Gear", "Assembly Colours/Mechanism/Drive/Gear", "#16A085"),
        rules.RulePart("Knob", "Assembly Colours/Mechanism/Drive/Knob", "#E67E22"),
        rules.RulePart("Insert", "Assembly Colours/Mechanism/Drive/Insert", "#95A5A6"),
    ]
    return parts


def test_default_rules_reproduce_expected_rules_fixture() -> None:
    expected = json.loads(
        (REPO_ROOT / "tests" / "data" / "expected_rules.json").read_text(encoding="utf-8")
    )
    result = rules.apply_rules(
        _assembly_colour_parts(),
        rules.DEFAULT_RULE_SET,
        known_finish_ids=finishes.FINISH_LIBRARY_BY_ID,
    )
    actual = [
        {
            "part": item.name,
            "slot": item.slot_index,
            "cad_colour": item.colour,
            "rule": item.rule_index,
            "pattern": rules.DEFAULT_RULE_SET.rules[item.rule_index].pattern,
            "finish_id": item.finish_id,
            "finish_name": finishes.FINISH_LIBRARY_BY_ID[item.finish_id].name,
        }
        for item in result.assignments
    ]
    assert actual == expected["expected_assignments"]
    assert result.warnings == ()
    assigned = {(item.name, item.slot_index) for item in result.assignments}
    for part, colours in expected["expected_unchanged"].items():
        for slot, hex_colour in enumerate(colours):
            assert (part, slot) not in assigned, (part, slot, hex_colour)
            assert any(
                item.name == part and item.slot_index == slot and item.colour == hex_colour
                for item in _assembly_colour_parts()
            ), (part, slot, hex_colour)


def test_first_matching_rule_wins_and_order_matters() -> None:
    rule_set = rules.RuleSet(
        name="Order",
        rules=(
            rules.Rule("name", "*Knob*", "rubber_black"),
            rules.Rule("colour", "#E67E22\u00b110", "plastic_red_gloss"),
        ),
    )
    parts = [rules.RulePart("Knurled Knob", "Root/Knob", "#E67E22")]
    result = rules.apply_rules(parts, rule_set, known_finish_ids=finishes.FINISH_LIBRARY_BY_ID)
    assert len(result.assignments) == 1
    assert result.assignments[0].target == "rubber_black"
    assert result.assignments[0].rule_index == 0
    reversed_set = rules.RuleSet(name="Order", rules=tuple(reversed(rule_set.rules)))
    result2 = rules.apply_rules(parts, reversed_set, known_finish_ids=finishes.FINISH_LIBRARY_BY_ID)
    assert result2.assignments[0].target == "plastic_red_gloss"


def test_path_name_and_asset_rules_match_any_material_asset() -> None:
    rule_set = rules.RuleSet(
        name="Assets",
        rules=(
            rules.Rule("path", "*/Lens/*", "glass_clear"),
            rules.Rule("name", "*knob*", "asset:My Materials/Knurled Rubber"),
            rules.Rule("name", "*plate*", "asset:Missing Lib/Nope"),
            rules.Rule("name", "*plate*", "plastic_grey_matte"),
        ),
    )
    parts = [
        rules.RulePart("Lens Front", "Camera/Lens/Front", "#111111"),
        rules.RulePart("Knob A", "Camera/Body/Knob A", "#222222"),
        rules.RulePart("Top Plate", "Camera/Body/Top Plate", "#333333"),
        rules.RulePart("Unmatched", "Camera/Body/Unmatched", "#444444"),
    ]
    result = rules.apply_rules(
        parts,
        rule_set,
        known_finish_ids=finishes.FINISH_LIBRARY_BY_ID,
        available_assets={("My Materials", "Knurled Rubber")},
    )
    by_name = {item.name: item for item in result.assignments}
    assert by_name["Lens Front"].finish_id == "glass_clear"
    assert (by_name["Knob A"].asset_library, by_name["Knob A"].asset_name) == (
        "My Materials",
        "Knurled Rubber",
    )
    # The missing asset target is skipped with one warning; the next rule still applies.
    assert by_name["Top Plate"].finish_id == "plastic_grey_matte"
    assert result.warnings == (
        "Finish Rules: rule 3 (name *plate*) targets missing asset:Missing Lib/Nope; skipped",
    )
    assert "Unmatched" in result.unmatched


def test_locked_parts_are_skipped_unless_forced() -> None:
    parts = [
        rules.RulePart("Bracket", "Root/Bracket", "#7F8C8D", locked=True),
        rules.RulePart("Insert", "Root/Insert", "#95A5A6"),
    ]
    result = rules.apply_rules(
        parts, rules.DEFAULT_RULE_SET, known_finish_ids=finishes.FINISH_LIBRARY_BY_ID
    )
    assert [item.name for item in result.assignments] == ["Insert"]
    assert result.skipped_locked == ("Bracket",)
    forced = rules.apply_rules(
        parts, rules.DEFAULT_RULE_SET, known_finish_ids=finishes.FINISH_LIBRARY_BY_ID, force=True
    )
    assert sorted(item.name for item in forced.assignments) == ["Bracket", "Insert"]
    assert forced.skipped_locked == ()


def test_rule_set_json_round_trip_and_presets(tmp_path: Path) -> None:
    preset = rules.RuleSet(
        name="Shop Rules",
        rules=(
            rules.Rule("colour", "#1A1A1A\u00b112", "plastic_black_matte"),
            rules.Rule("name", "*bolt*", "asset:My Materials/Knurled Rubber", enabled=False),
        ),
    )
    text = preset.to_json()
    again = rules.RuleSet.from_json(text)
    assert again == preset
    with pytest.raises(rules.RuleError):
        rules.RuleSet.from_json("not json")
    with pytest.raises(rules.RuleError):
        rules.RuleSet.from_dict({"plinth_schema": 99, "plinth_name": "x", "plinth_rules": []})
    written = rules.save_rule_preset(tmp_path, preset)
    assert written.is_file() and written.suffix == ".json"
    assert json.loads(written.read_text(encoding="utf-8"))["plinth_name"] == "Shop Rules"
    loaded, warnings = rules.load_rule_sets(tmp_path)
    assert warnings == []
    assert [item.name for item in loaded] == ["Default", "Shop Rules"]
    assert rules.load_rule_set(tmp_path, "Shop Rules") == preset
    assert rules.load_rule_set(tmp_path, "Missing") is None
    # Broken preset files are reported, never fatal.
    (tmp_path / "broken.json").write_text("{oops", encoding="utf-8")
    _loaded, warnings2 = rules.load_rule_sets(tmp_path)
    assert len(warnings2) == 1 and "broken.json" in warnings2[0]
    assert rules.delete_rule_preset(tmp_path, "Shop Rules") is True
    assert rules.delete_rule_preset(tmp_path, "Shop Rules") is False
    assert rules.delete_rule_preset(tmp_path, "Default") is False


def test_export_import_and_resolve_rule_set(tmp_path: Path) -> None:
    shared = rules.RuleSet(
        name="Shared", rules=(rules.Rule("name", "*nut*", "stainless_polished"),)
    )
    target = tmp_path / "shared.json"
    rules.export_rule_preset_file(shared, target)
    assert rules.RuleSet.from_json(target.read_text(encoding="utf-8")) == shared
    presets = tmp_path / "presets"
    imported = rules.import_rule_preset_file(presets, target)
    assert imported.name == "Shared"
    assert rules.preset_path(presets, "Shared").is_file()
    # A rule set stored in the scene wins over the installed preset of the same name.
    scene_set = rules.RuleSet(
        name="Shared", rules=(rules.Rule("name", "*gear*", "plastic_grey_matte"),)
    )
    resolved = rules.resolve_rule_set(presets, "Shared", scene_json=scene_set.to_json())
    assert resolved == scene_set
    assert rules.resolve_rule_set(presets, "Other", scene_json=scene_set.to_json()) is None
    assert rules.resolve_rule_set(presets, "Default") == rules.DEFAULT_RULE_SET
    assert rules.rule_summary(scene_set) == "Shared (1 rule)"

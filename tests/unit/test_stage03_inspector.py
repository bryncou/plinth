# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 03 Inspector tests: pure layout, hit-testing and slider mapping."""

from __future__ import annotations

from plinth.core import finishes, inspector


def _plastic_controls() -> tuple[inspector.InspectorControl, ...]:
    finish = finishes.finish_type("plastic")
    values = finishes.type_defaults("plastic")
    values["gloss"] = 70.0
    return tuple(
        inspector.control_from_spec(control, values[control.key])
        for control in finish.inspector_controls
    )


def _model(**overrides) -> inspector.InspectorModel:
    base = {
        "object_heading": "Part: Speaker Body",
        "finish_name": "Black Gloss Plastic",
        "has_material": True,
        "has_finish": True,
        "type_label": "Plastic",
        "type_choices": tuple((item.name, item.label) for item in finishes.FINISH_TYPES),
        "controls": _plastic_controls(),
        "advanced": (
            inspector.control_from_spec(finishes.finish_type("plastic").control("ior"), 1.46),
        ),
        "can_make_unique": True,
        "open_graph": True,
    }
    base.update(overrides)
    return inspector.InspectorModel(**base)


def test_control_rows_format_designer_values() -> None:
    plastic = finishes.finish_type("plastic")
    colour = inspector.control_from_spec(plastic.control("colour"), (0.012, 0.012, 0.013, 1.0))
    assert colour.kind == inspector.CONTROL_COLOUR
    assert colour.text == "#1D1D1E"
    assert colour.value == (0.012, 0.012, 0.013)
    gloss = inspector.control_from_spec(plastic.control("gloss"), 70.0)
    assert gloss.kind == inspector.CONTROL_SLIDER
    assert gloss.text == "70 %"
    assert (gloss.minimum, gloss.maximum, gloss.step) == (0.0, 100.0, 1.0)
    ior = inspector.control_from_spec(plastic.control("ior"), 1.46)
    assert ior.text == "1.46"
    assert ior.step < 0.01

    metal = finishes.finish_type("metal")
    preset = inspector.control_from_spec(metal.control("preset"), "gold")
    assert preset.kind == inspector.CONTROL_CHOICE
    assert preset.text == "Gold"
    assert ("gold", "Gold") in preset.choices
    custom = inspector.control_from_spec(metal.control("preset"), finishes.CUSTOM_PRESET_KEY)
    assert custom.text == finishes.CUSTOM_PRESET_LABEL
    assert (finishes.CUSTOM_PRESET_KEY, finishes.CUSTOM_PRESET_LABEL) in custom.choices

    brushed = finishes.finish_type("brushed_metal")
    direction = inspector.control_from_spec(brushed.control("brush_direction"), 1.0)
    assert direction.kind == inspector.CONTROL_CHOICE
    assert direction.text == "Radial"
    assert direction.value == 1.0

    anodised = finishes.finish_type("anodised")
    toggle = inspector.control_from_spec(anodised.control("bead_blast"), True)
    assert toggle.kind == inspector.CONTROL_TOGGLE
    assert toggle.value is True and toggle.text == "On"

    angle = inspector.control_from_spec(metal.control("rotation"), 90.0)
    assert angle.text == "90\u00b0"
    emissive = finishes.finish_type("emissive")
    kelvin = inspector.control_from_spec(emissive.control("kelvin"), 6500.0)
    assert kelvin.text == "6500 K"
    assert kelvin.step == 50.0


def test_linked_values_show_as_read_only_from_texture() -> None:
    row = inspector.colour_row(
        "colour", "Colour", (0.2, 0.4, 0.8, 1.0), read_only=True, note="from texture"
    )
    assert row.read_only is True
    assert row.text == "from texture"
    editable = inspector.colour_row("colour", "Colour", (0.2, 0.4, 0.8, 1.0))
    assert editable.read_only is False
    assert editable.text.startswith("#")


def test_slider_value_maps_fraction_to_control_range() -> None:
    gloss = inspector.control_from_spec(finishes.finish_type("plastic").control("gloss"), 70.0)
    assert inspector.slider_fraction(gloss) == 0.7
    assert inspector.slider_value(gloss, 0.0) == 0.0
    assert inspector.slider_value(gloss, 1.0) == 100.0
    assert inspector.slider_value(gloss, 0.555) == 56.0  # snapped to whole percent
    assert inspector.slider_value(gloss, -3.0) == 0.0
    assert inspector.slider_value(gloss, 4.0) == 100.0
    ior = inspector.control_from_spec(finishes.finish_type("plastic").control("ior"), 1.46)
    snapped = inspector.slider_value(ior, 0.5)
    assert 1.0 <= snapped <= 2.0
    assert abs(snapped - 1.5) <= 0.02


def test_layout_stacks_rows_top_to_bottom_inside_the_panel() -> None:
    model = _model()
    items = inspector.layout(model, 320.0, 900.0, 1.0)
    kinds = [item.kind for item in items]
    assert kinds[0] == inspector.ITEM_LABEL
    assert kinds[1] == inspector.ITEM_TYPE
    assert kinds[2:5] == [inspector.ITEM_CONTROL] * 3
    assert kinds[5] == inspector.ITEM_DISCLOSURE
    assert [item.key for item in items if item.kind == inspector.ITEM_BUTTON] == [
        inspector.KEY_OPEN_GRAPH,
        inspector.KEY_MAKE_UNIQUE,
    ]
    full_width = 320.0 - 2.0 * inspector.PANEL_PAD
    half_width = (full_width - inspector.ROW_GAP) * 0.5
    previous_bottom = inspector.CONTENT_TOP
    for index, item in enumerate(items):
        x, y, w, h = item.rect
        if item.kind != inspector.ITEM_BUTTON:
            assert x == inspector.PANEL_PAD
            assert w == full_width
        else:
            assert w == half_width
            assert x in (inspector.PANEL_PAD, inspector.PANEL_PAD + half_width + inspector.ROW_GAP)
        paired_button = (
            index > 0
            and item.kind == inspector.ITEM_BUTTON
            and items[index - 1].kind == inspector.ITEM_BUTTON
        )
        if not paired_button:
            assert y >= previous_bottom, item
            previous_bottom = y + h
        assert y + h <= 900.0
    for first, second in zip(items, items[1:], strict=False):
        ax, ay, aw, ah = first.rect
        bx, by, bw, bh = second.rect
        overlap_x = ax < bx + bw and bx < ax + aw
        overlap_y = ay < by + bh and by < ay + ah
        assert not (overlap_x and overlap_y), (first, second)
    open_graph, make_unique = (item for item in items if item.kind == inspector.ITEM_BUTTON)
    assert open_graph.rect[1] == make_unique.rect[1]
    assert make_unique.rect[0] == open_graph.rect[0] + half_width + inspector.ROW_GAP
    disclosure = next(item for item in items if item.kind == inspector.ITEM_DISCLOSURE)
    assert disclosure.text == inspector.ADVANCED_CLOSED
    assert all(item.key != "ior" for item in items)


def test_advanced_rows_appear_only_when_expanded() -> None:
    model = _model(advanced_expanded=True)
    items = inspector.layout(model, 320.0, 900.0, 1.0)
    disclosure = next(item for item in items if item.kind == inspector.ITEM_DISCLOSURE)
    assert disclosure.text == inspector.ADVANCED_OPEN
    keys = [item.key for item in items if item.kind == inspector.ITEM_CONTROL]
    assert keys[-1] == "ior"
    buttons = [item for item in items if item.kind == inspector.ITEM_BUTTON]
    assert buttons[0].rect[1] > disclosure.rect[1]


def test_layout_drops_rows_that_do_not_fit_and_handles_scale() -> None:
    model = _model(advanced_expanded=True, controls=_plastic_controls() * 4)
    short = inspector.layout(model, 320.0, 240.0, 1.0)
    tall = inspector.layout(model, 320.0, 2400.0, 1.0)
    assert len(short) < len(tall)
    assert all(item.rect[1] + item.rect[3] <= 240.0 for item in short)
    scaled = inspector.layout(_model(), 640.0, 1800.0, 2.0)
    assert scaled[0].rect[1] == inspector.CONTENT_TOP * 2.0
    assert scaled[0].rect[0] == inspector.PANEL_PAD * 2.0


def test_item_at_hits_only_interactive_rows() -> None:
    model = _model(
        controls=tuple(_plastic_controls())
        + (
            inspector.InspectorControl(
                key="linked",
                label="Colour",
                kind=inspector.CONTROL_COLOUR,
                value=(0.0, 0.0, 0.0),
                text="from texture",
                read_only=True,
            ),
        )
    )
    items = inspector.layout(model, 320.0, 900.0, 1.0)
    label = next(item for item in items if item.kind == inspector.ITEM_LABEL)
    assert label.interactive is False
    assert inspector.item_at(items, label.rect[0] + 2, label.rect[1] + 2) is None
    gloss = next(item for item in items if item.key == "gloss")
    gx, gy, gw, gh = gloss.rect
    hit = inspector.item_at(items, gx + gw * 0.5, gy + gh * 0.5)
    assert hit is gloss
    assert inspector.slider_fraction_at(hit, gx + gw * 0.25) == 0.25
    linked = next(item for item in items if item.key == "linked")
    assert linked.interactive is False
    assert inspector.item_at(items, linked.rect[0] + 2, linked.rect[1] + 2) is None
    button = next(item for item in items if item.key == inspector.KEY_OPEN_GRAPH)
    assert inspector.item_at(items, button.rect[0] + 2, button.rect[1] + 2) is button
    type_row = next(item for item in items if item.kind == inspector.ITEM_TYPE)
    assert inspector.item_at(items, type_row.rect[0] + 2, type_row.rect[1] + 2) is type_row


def test_model_without_finish_or_material_shows_only_notes() -> None:
    empty = inspector.InspectorModel(object_heading="Part: Part")
    assert inspector.layout(empty, 320.0, 900.0) == ()
    no_material = inspector.InspectorModel(
        object_heading="Part: Part", note="No finish on this part"
    )
    items = inspector.layout(no_material, 320.0, 900.0)
    assert [(item.kind, item.text) for item in items] == [
        (inspector.ITEM_NOTE, "No finish on this part")
    ]
    plain = inspector.InspectorModel(
        object_heading="Part: Part",
        finish_name="User Principled",
        has_material=True,
        note="Custom finish \u2192 Open graph",
        open_graph=True,
    )
    kinds = [item.kind for item in inspector.layout(plain, 320.0, 900.0)]
    assert kinds == [inspector.ITEM_NOTE, inspector.ITEM_LABEL, inspector.ITEM_BUTTON]
    blender_material = inspector.InspectorModel(
        object_heading="Part: Part",
        finish_name="Emission Only",
        has_material=True,
        note="Blender material \u2013 Open graph",
        open_graph=True,
    )
    items = inspector.layout(blender_material, 320.0, 900.0)
    assert [item.text for item in items if item.kind == inspector.ITEM_NOTE] == [
        "Blender material \u2013 Open graph"
    ]
    assert [item.key for item in items if item.kind == inspector.ITEM_BUTTON] == [
        inspector.KEY_OPEN_GRAPH
    ]

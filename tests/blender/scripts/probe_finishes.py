# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the Stage 03 Finishes: assets, no-recompile rule and Inspector.

Run as: blender -b --factory-startup --python probe_finishes.py -- <extension module>
Prints FINISH_PROBE_OK on success; any failed assertion exits non-zero.
"""

from __future__ import annotations

import importlib
import struct
import sys
from pathlib import Path

import bpy


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:24]
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _graph_size(material) -> tuple[int, int]:
    tree = material.node_tree
    return len(tree.nodes), len(tree.links)


def _link_signature(material) -> list[tuple[str, str, str, str]]:
    tree = material.node_tree
    return sorted(
        (
            link.from_node.name,
            link.from_socket.identifier,
            link.to_node.name,
            link.to_socket.identifier,
        )
        for link in tree.links
    )


def _new_part(name: str):
    import bmesh

    for obj in list(bpy.data.objects):
        if obj.name == name:
            bpy.data.objects.remove(obj, do_unlink=True)
    mesh = bpy.data.meshes.new(f"{name} Mesh")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=0.05)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = (0.0, -0.25, 0.05)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def _check_type_assets(core, assets_dir: Path) -> None:
    """Criterion 1: 12 finish-type node groups in finish_types.blend with Basic/Advanced."""
    path = assets_dir / "finish_types.blend"
    assert path.is_file(), f"missing asset {path}"
    names = [finish_type.group for finish_type in core.FINISH_TYPES]
    with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
        available = [str(name) for name in data_from.node_groups]
        assert sorted(available) == sorted(names), available
        data_to.node_groups = list(names)
    for finish_type in core.FINISH_TYPES:
        group = bpy.data.node_groups.get(finish_type.group)
        assert group is not None, finish_type.group
        assert group.get("plinth_type") == finish_type.name
        assert int(group.get("plinth_type_version", 0)) == core.FINISH_TYPE_VERSION
        panels = {
            str(item.name)
            for item in group.interface.items_tree
            if getattr(item, "item_type", "") == "PANEL"
        }
        assert {"Basic", "Advanced"} <= panels, (finish_type.name, panels)
        def parent_panel(item) -> str:
            parent = getattr(item, "parent", None)
            return str(getattr(parent, "name", "") or "") if parent is not None else ""

        basic = [
            item
            for item in group.interface.items_tree
            if getattr(item, "item_type", "") == "SOCKET"
            and getattr(item, "in_out", "") == "INPUT"
            and parent_panel(item) == "Basic"
        ]
        advanced = [
            item
            for item in group.interface.items_tree
            if getattr(item, "item_type", "") == "SOCKET"
            and getattr(item, "in_out", "") == "INPUT"
            and parent_panel(item) == "Advanced"
        ]
        assert len(basic) <= core.MAX_BASIC_CONTROLS, (finish_type.name, len(basic))
        assert len(finish_type.basic) <= core.MAX_BASIC_CONTROLS, finish_type.name
        assert len(advanced) == len(finish_type.advanced_sockets), (
            finish_type.name,
            len(advanced),
            len(finish_type.advanced_sockets),
        )
        assert group.interface.items_tree.get("Surface") is not None
    print(
        "FINISH_TYPES_OK",
        {finish_type.name: len(finish_type.basic) for finish_type in core.FINISH_TYPES},
        flush=True,
    )


def _check_library_assets(core, finish_builder, inspector_core, assets_dir: Path) -> None:
    """Criterion 4: 60+ asset finishes with catalogs, finish ids and 256px thumbnails."""
    library = assets_dir / "finishes.blend"
    assert library.is_file(), f"missing asset {library}"
    catalog_file = assets_dir / core.CATALOG_FILE
    assert catalog_file.read_text(encoding="utf-8") == core.catalog_file_text()
    assert len(core.FINISH_LIBRARY) >= 60
    names = [spec.name for spec in core.FINISH_LIBRARY]
    with bpy.data.libraries.load(str(library), link=False) as (data_from, data_to):
        available = [str(name) for name in data_from.materials]
        assert sorted(available) == sorted(names), (len(available), len(names))
        data_to.materials = list(names)
    textured = 0
    for spec in core.FINISH_LIBRARY:
        material = bpy.data.materials.get(spec.name)
        assert material is not None, spec.name
        assert material.asset_data is not None, f"{spec.name} is not marked as an asset"
        assert material.asset_data.catalog_id == core.catalog_uuid(spec.category), spec.name
        assert material[core.KEY_FINISH_ID] == spec.id, spec.name
        assert material[core.KEY_CATEGORY] == spec.category, spec.name
        assert material[core.KEY_FINISH_NAME] == spec.name, spec.name
        assert material[core.KEY_TYPE] == spec.type, spec.name
        assert core.KEY_CODES in material, spec.name
        assert list(material[core.KEY_CODES]) == list(spec.codes), spec.name
        node = finish_builder.finish_group_node(material)
        assert node is not None, spec.name
        finish_type = core.finish_type_for_node_tree(node.node_tree)
        assert finish_type is not None and finish_type.name == spec.type, spec.name
        preview = material.preview
        assert preview is not None and tuple(preview.image_size) == (256, 256), (
            spec.name,
            tuple(preview.image_size) if preview is not None else None,
        )
        thumbnail = assets_dir / "thumbnails" / f"{spec.id}.png"
        assert thumbnail.is_file(), thumbnail
        assert _png_size(thumbnail) == (256, 256), thumbnail
        if spec.texture:
            textured += 1
            images = [
                item.image
                for item in material.node_tree.nodes
                if item.bl_idname == "ShaderNodeTexImage" and item.image is not None
            ]
            assert images, spec.name
            assert all(image.packed_file is not None for image in images), spec.name
    assert textured == sum(1 for spec in core.FINISH_LIBRARY if spec.texture)
    assert textured >= 6, textured
    assert len(list((assets_dir / "thumbnails").glob("*.png"))) == len(core.FINISH_LIBRARY)
    print("FINISH_LIBRARY_OK", len(core.FINISH_LIBRARY), "textured", textured, flush=True)


def _changed_value(control, index: int):
    """Return a different value for a Model control (value, colour or choice)."""
    if control.kind == "toggle":
        return {"value": 0.0 if control.value else 1.0}
    if control.kind == "choice":
        keys = [key for key, _label in control.choices]
        if isinstance(control.value, str):
            current = control.value
        else:
            current = keys[int(control.value)] if keys else ""
        choices = [key for key in keys if key != current]
        assert choices, f"no other choice for {control.key}"
        return {"choice": choices[0]}
    if control.kind == "colour":
        red, green, blue = control.value
        return {"colour": (1.0 - red, 0.5 * green + 0.25, 1.0 - blue)}
    span = control.maximum - control.minimum
    step = control.step or span / 50.0
    candidate = control.value + 3.0 * step
    if candidate > control.maximum:
        candidate = control.value - 3.0 * step
    candidate = max(control.minimum, min(control.maximum, candidate))
    if abs(candidate - control.value) < 1e-9:
        candidate = control.minimum + (0.25 + 0.1 * index) * span
    return {"value": candidate}


def _check_no_recompile(core, finish_builder, finish_inspector, inspector_core, part) -> None:
    """Criterion 2: every Basic control of every type changes socket defaults only."""
    summary: dict[str, int] = {}
    for finish_type in core.FINISH_TYPES:
        spec = core.FinishSpec(
            id=f"nr_{finish_type.name}",
            name=f"NR {finish_type.label}",
            category="Plastics",
            type=finish_type.name,
        )
        material = bpy.data.materials.get(spec.name)
        if material is not None:
            bpy.data.materials.remove(material)
        material = finish_builder.create_finish_material(spec)
        part.data.materials.clear()
        part.data.materials.append(material)
        model = finish_inspector.build_model(bpy.context)
        assert model.type_label == finish_type.label
        assert 1 <= len(model.controls) <= core.MAX_BASIC_CONTROLS
        for index, control in enumerate(model.controls):
            before_size = _graph_size(material)
            before_links = _link_signature(material)
            before_text = control.text
            group_node = finish_builder.finish_group_node(material)
            before_values = dict(finish_builder.socket_values(group_node))
            change = _changed_value(control, index)
            result = bpy.ops.plinth.finish_set_control(key=control.key, **change)
            assert result == {"FINISHED"}, (finish_type.name, control.key, result)
            assert _graph_size(material) == before_size, (
                f"{finish_type.name}.{control.key} changed the node count"
            )
            assert _link_signature(material) == before_links, (
                f"{finish_type.name}.{control.key} relinked the graph"
            )
            after_model = finish_inspector.build_model(bpy.context)
            after = next(item for item in after_model.controls if item.key == control.key)
            assert after.text != before_text or after.value != control.value, (
                f"{finish_type.name}.{control.key} did not change: {before_text} -> {after.text}"
            )
            after_values = dict(finish_builder.socket_values(group_node))
            changed_sockets = [
                name for name, value in after_values.items() if before_values.get(name) != value
            ]
            assert changed_sockets, f"{finish_type.name}.{control.key} wrote no socket default"
        summary[finish_type.name] = len(model.controls)
        print(
            f"FINISH_NORECOMPILE {finish_type.name} controls={len(model.controls)} "
            f"nodes={_graph_size(material)[0]} links={_graph_size(material)[1]}",
            flush=True,
        )

    # Type switching may rebuild the graph and leaves a working finish of the new type.
    material = bpy.data.materials["NR Plastic"]
    part.data.materials.clear()
    part.data.materials.append(material)
    assert bpy.ops.plinth.finish_set_type(type="paint") == {"FINISHED"}
    model = finish_inspector.build_model(bpy.context)
    assert model.type_label == "Paint", model.type_label
    assert any(control.key == "clearcoat" for control in model.controls)
    assert finish_builder.finish_group_node(material).node_tree.name == "PL_Type_Paint"
    print("FINISH_CONTROL_COUNTS", summary, flush=True)


def _check_plain_materials(finish_inspector, inspector_core, part) -> None:
    """Criterion 6: Blender materials work in the Inspector without being rewritten."""
    plain = bpy.data.materials.new("User Principled")
    plain.use_nodes = True
    node = plain.node_tree.nodes["Principled BSDF"]
    node.inputs["Base Color"].default_value = (0.2, 0.4, 0.8, 1.0)
    node.inputs["Roughness"].default_value = 0.35
    node.inputs["Metallic"].default_value = 0.0
    node.inputs["Transmission Weight"].default_value = 0.0
    node.inputs["Coat Weight"].default_value = 0.0
    part.data.materials.clear()
    part.data.materials.append(plain)
    before = _graph_size(plain)
    links_before = _link_signature(plain)
    model = finish_inspector.build_model(bpy.context)
    assert model.has_finish is False
    assert model.note == "Custom finish \u2192 Open graph", model.note
    assert model.type_choices == ()
    assert [control.key for control in model.controls] == [
        "colour",
        "gloss",
        "metallic",
        "transmission",
        "coat",
    ]
    assert model.controls[1].text == "65 %", model.controls[1].text
    items = inspector_core.layout(model, 320.0, 900.0, 1.0)
    assert inspector_core.KEY_OPEN_GRAPH in [item.key for item in items]
    assert _graph_size(plain) == before, "selecting a material changed its graph"
    assert _link_signature(plain) == links_before

    for key, change in (
        ("gloss", {"value": 80.0}),
        ("metallic", {"value": 100.0}),
        ("transmission", {"value": 25.0}),
        ("coat", {"value": 50.0}),
        ("colour", {"colour": (1.0, 0.0, 0.0)}),
    ):
        result = bpy.ops.plinth.finish_set_control(key=key, **change)
        assert result == {"FINISHED"}, (key, result)
        assert _graph_size(plain) == before, f"{key} changed the node count"
        assert _link_signature(plain) == links_before, f"{key} relinked the graph"
    assert abs(node.inputs["Roughness"].default_value - 0.2) < 1e-4
    assert abs(node.inputs["Metallic"].default_value - 1.0) < 1e-4
    assert abs(node.inputs["Transmission Weight"].default_value - 0.25) < 1e-4
    assert abs(node.inputs["Coat Weight"].default_value - 0.5) < 1e-4
    assert tuple(node.inputs["Base Color"].default_value)[:3] == (1.0, 0.0, 0.0)

    # A linked value is read-only and shows as "from texture"; editing it is refused.
    texture = plain.node_tree.nodes.new("ShaderNodeTexImage")
    plain.node_tree.links.new(texture.outputs["Color"], node.inputs["Base Color"])
    linked_size = _graph_size(plain)
    model = finish_inspector.build_model(bpy.context)
    colour_control = next(control for control in model.controls if control.key == "colour")
    assert colour_control.read_only is True
    assert colour_control.text == "from texture", colour_control.text
    items = inspector_core.layout(model, 320.0, 900.0, 1.0)
    colour_item = next(item for item in items if item.key == "colour")
    assert colour_item.interactive is False
    try:
        bpy.ops.plinth.finish_set_control(key="colour", colour=(0.0, 1.0, 0.0))
    except RuntimeError as exc:
        assert "link" in str(exc), str(exc)
    else:
        raise AssertionError("editing a linked Base Color was not refused")
    assert _graph_size(plain) == linked_size

    # A material with no Principled BSDF shows only the Open graph escape hatch.
    other = bpy.data.materials.new("Emission Only")
    other.use_nodes = True
    other.node_tree.nodes.clear()
    output = other.node_tree.nodes.new("ShaderNodeOutputMaterial")
    emission = other.node_tree.nodes.new("ShaderNodeEmission")
    other.node_tree.links.new(emission.outputs[0], output.inputs["Surface"])
    part.data.materials.clear()
    part.data.materials.append(other)
    size = _graph_size(other)
    model = finish_inspector.build_model(bpy.context)
    assert model.note == "Blender material \u2013 Open graph", model.note
    assert model.controls == ()
    assert model.can_make_unique is False
    assert model.open_graph is True
    items = inspector_core.layout(model, 320.0, 900.0, 1.0)
    assert [item.key for item in items if item.kind == inspector_core.ITEM_BUTTON] == [
        inspector_core.KEY_OPEN_GRAPH
    ]
    assert [item.kind for item in items] == [
        inspector_core.ITEM_NOTE,
        inspector_core.ITEM_LABEL,
        inspector_core.ITEM_BUTTON,
    ]
    assert _graph_size(other) == size
    print("FINISH_PLAIN_OK", flush=True)


def _check_inspector_operators(finish_builder, finish_inspector, core, part) -> None:
    """Inspector buttons: Make unique, Open graph and Back to Studio restore the layout."""
    spec = core.FinishSpec(id="og", name="Open Graph Finish", category="Plastics", type="plastic")
    material = finish_builder.create_finish_material(spec)
    part.data.materials.clear()
    part.data.materials.append(material)

    copy = bpy.ops.plinth.finish_make_unique()
    assert copy == {"FINISHED"}
    unique = part.material_slots[0].material
    assert unique != material and unique.name.startswith("Open Graph Finish")
    assert unique.users == 1

    studio_shell = finish_inspector_studio_shell()
    contract = importlib.import_module(f"{_module_arg()}.ui.screen_contract")
    screen = bpy.context.window_manager.windows[0].screen
    for attempt in range(2):
        assert studio_shell.is_studio_mode() is True
        _assert_studio_layout(contract, screen)
        result = bpy.ops.plinth.open_graph(material=material.name)
        assert result == {"FINISHED"}, result
        assert studio_shell.is_studio_mode() is False
        areas = list(screen.areas)
        assert [area.type for area in areas] == [
            "VIEW_3D",
            "NODE_EDITOR",
            "PROPERTIES",
            "OUTLINER",
        ], [area.type for area in areas]
        editor = areas[1]
        assert contract.area_role(screen, editor) == contract.ROLE_LIBRARY
        assert sum(1 for area in areas if area.type == "VIEW_3D") == 1
        assert sum(1 for area in areas if area.type == "NODE_EDITOR") == 1
        assert contract.area_role(screen, areas[0]) == contract.ROLE_CENTRE
        assert contract.area_role(screen, areas[2]) == contract.ROLE_PROJECT
        assert contract.area_role(screen, areas[3]) == contract.ROLE_SCENE
        space = editor.spaces.active
        assert space.tree_type == "ShaderNodeTree"
        assert space.shader_type == "OBJECT"
        assert space.node_tree == material.node_tree
        assert space.pin is True
        # Pinned: switching the part to another material keeps this material's graph open.
        other = bpy.data.materials.new("Unrelated Finish")
        other.use_nodes = True
        part.material_slots[0].material = other
        assert space.node_tree == material.node_tree, "pinned editor followed the active material"
        part.material_slots[0].material = unique
        assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
        assert studio_shell.is_studio_mode() is True
        _assert_studio_layout(contract, screen)
        print(f"FINISH_OPEN_GRAPH attempt={attempt + 1} OK", flush=True)


def _assert_studio_layout(contract, screen) -> None:
    """The Stage 01b Studio screen: Library ASSETS, one centre VIEW_3D, Outliner, Properties."""
    areas = list(screen.areas)
    assert len(areas) == 4, [area.type for area in areas]
    centre, library, project, scene = areas
    assert [contract.area_role(screen, area) for area in areas] == [
        contract.ROLE_CENTRE,
        contract.ROLE_LIBRARY,
        contract.ROLE_PROJECT,
        contract.ROLE_SCENE,
    ]
    assert [area.ui_type for area in areas] == [
        "VIEW_3D",
        "ASSETS",
        "PROPERTIES",
        "OUTLINER",
    ], [area.ui_type for area in areas]
    assert [area.type for area in areas] == [
        "VIEW_3D",
        "FILE_BROWSER",
        "PROPERTIES",
        "OUTLINER",
    ], [area.type for area in areas]
    assert sum(1 for area in areas if area.type == "VIEW_3D") == 1
    assert library.spaces.active.browse_mode == "ASSETS"
    # Left to right: Library, centre image, Project column; Scene is the top-right area.
    assert library.x < centre.x < project.x
    assert scene.x == project.x and scene.y > project.y
    space = centre.spaces.active
    assert space.shading.type == "RENDERED"
    assert space.region_3d.view_perspective == "CAMERA"
    # Overlays: Blender's own engine-info text only, no grid, floor, cursor or selection outline.
    assert space.overlay.show_overlays is True
    assert space.overlay.show_text is True
    assert space.overlay.show_ortho_grid is False
    assert space.overlay.show_floor is False
    assert space.overlay.show_cursor is False
    assert space.overlay.show_outline_selected is False
    assert space.show_gizmo is True
    # Region visibility in the Studio VIEW_3D: header + HUD only.
    assert space.show_region_header is True
    assert space.show_region_hud is True
    assert space.show_region_tool_header is False
    assert space.show_region_toolbar is False
    assert space.show_region_ui is False
    assert space.show_region_asset_shelf is False
    for area in areas:
        role = contract.area_role(screen, area)
        expected = contract.AREA_TABLE[role]["regions"]
        for region_type, visible in contract.region_visibility(area).items():
            if region_type in expected:
                assert bool(visible) is bool(expected[region_type]), (
                    role,
                    region_type,
                    visible,
                    expected[region_type],
                )


def finish_inspector_studio_shell():
    return importlib.import_module(f"{_module_arg()}.ui.studio_shell")


def main() -> None:
    module_name = _module_arg()
    result = bpy.ops.preferences.addon_enable(module=module_name)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not enable {module_name}: {result}")
    core = importlib.import_module(f"{module_name}.core.finishes")
    inspector_core = importlib.import_module(f"{module_name}.core.inspector")
    finish_builder = importlib.import_module(f"{module_name}.ui.finish_builder")
    finish_inspector = importlib.import_module(f"{module_name}.ui.finish_inspector")
    assets_dir = Path(finish_builder.assets_dir())

    _check_type_assets(core, assets_dir)
    _check_library_assets(core, finish_builder, inspector_core, assets_dir)

    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    part = _new_part("Probe Part")
    _check_inspector_operators(finish_builder, finish_inspector, core, part)
    _check_no_recompile(core, finish_builder, finish_inspector, inspector_core, part)
    _check_plain_materials(finish_inspector, inspector_core, part)
    print("FINISH_PROBE_OK", flush=True)


if __name__ == "__main__":
    main()

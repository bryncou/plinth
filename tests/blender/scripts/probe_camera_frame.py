# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the Studio camera frame and surround (Step A camera frame).

Run as: blender -b --factory-startup --python probe_camera_frame.py -- <extension module>

Checks:
- the Studio VIEW_3D looks through the scene camera with the passepartout on at alpha 1.0;
- the Surround enum has exactly four choices (White, Light grey, Dark grey, Black) and each
  maps to its documented Blender theme colour;
- the theme value is restored after leaving the Studio workspace;
- criterion 8: every ``preferences.themes[0]`` and ``ui_styles[0]`` value equals the
  ``--factory-startup`` default after leaving Studio, after disabling the add-on and with the
  add-on enabled but no Studio template (``--factory-startup``).

Prints ``CAMERA_FRAME_OK`` on success.
"""

from __future__ import annotations

import importlib
import sys

import bpy

# Documented Blender theme values (sRGB byte / 255): see addon/plinth/ui/surround.py.
EXPECTED_SURROUND = {
    "WHITE": (1.0, 1.0, 1.0),
    "LIGHT_GREY": (100 / 255, 100 / 255, 100 / 255),
    "DARK_GREY": (48 / 255, 48 / 255, 48 / 255),
    "BLACK": (0.0, 0.0, 0.0),
}
EXPECTED_LABELS = ["White", "Light grey", "Dark grey", "Black"]
_SKIP_PROPS = {"rna_type"}


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


def _snapshot_value(owner, prop, depth: int):
    try:
        value = getattr(owner, prop.identifier)
    except Exception:  # noqa: BLE001
        return "<unreadable>"
    if prop.type == "COLLECTION":
        if depth <= 0:
            return f"<{len(value)} items>"
        return tuple(_snapshot_struct(item, depth - 1) for item in value)
    if prop.type == "POINTER":
        if value is None or depth <= 0 or not hasattr(value, "bl_rna"):
            return None
        return _snapshot_struct(value, depth - 1)
    if getattr(prop, "is_array", False):
        return tuple(round(float(item), 6) for item in value)
    if prop.type in {"BOOLEAN", "INT", "FLOAT"}:
        return value if not isinstance(value, float) else round(value, 6)
    if prop.type == "ENUM":
        return str(getattr(value, "name", value)) if hasattr(value, "name") else str(value)
    return str(value)


def _snapshot_struct(owner, depth: int = 6) -> dict:
    data: dict = {}
    for prop in owner.bl_rna.properties:
        ident = prop.identifier
        if ident in _SKIP_PROPS:
            continue
        data[ident] = _snapshot_value(owner, prop, depth)
    return data


def _theme_snapshot() -> dict:
    prefs = bpy.context.preferences
    return {
        "themes": [_snapshot_struct(theme) for theme in prefs.themes],
        "ui_styles": [_snapshot_struct(style) for style in prefs.ui_styles],
    }


def _theme_colour():
    return tuple(
        float(channel)
        for channel in bpy.context.preferences.themes[0].view_3d.camera_passepartout
    )


def _close(a, b, tolerance: float = 1e-4) -> bool:
    return len(a) == len(b) and all(abs(x - y) < tolerance for x, y in zip(a, b, strict=True))


def _centre_area(screen):
    matches = [area for area in screen.areas if area.type == "VIEW_3D"]
    assert len(matches) == 1, [area.type for area in screen.areas]
    return matches[0]


def _other_workspace():
    current = bpy.context.window.workspace
    for workspace in bpy.data.workspaces:
        if workspace != current and workspace.name != "Studio":
            return workspace
    return bpy.data.workspaces.new("Probe Layout")


def _check_enum(contract, surround, scene, screen) -> None:
    prop = scene.plinth.bl_rna.properties["surround"]
    items = list(prop.enum_items)
    assert [item.name for item in items] == EXPECTED_LABELS, [item.name for item in items]
    assert [item.identifier for item in items] == list(EXPECTED_SURROUND), [
        item.identifier for item in items
    ]
    assert prop.default == "DARK_GREY", prop.default
    assert scene.plinth.surround == "DARK_GREY", scene.plinth.surround
    for ident, expected in EXPECTED_SURROUND.items():
        scene.plinth.surround = ident
        assert scene.plinth.surround == ident
        colour = surround.SURROUND_COLOURS[ident]
        assert _close(colour, expected), (ident, colour, expected)
        current = _theme_colour()
        assert _close(current, expected), (ident, current, expected)
        contract.apply(screen)
        assert _close(_theme_colour(), expected), (ident, "apply changed the colour")
    scene.plinth.surround = "DARK_GREY"
    assert scene.plinth.surround == "DARK_GREY"
    assert _close(_theme_colour(), EXPECTED_SURROUND["DARK_GREY"]), _theme_colour()
    # The Surround row is a plain native prop in the Studio Camera/Scene Properties panel.
    panel = surround.PLINTH_PT_surround
    assert panel.is_registered, "Studio Camera panel is not registered"
    assert panel.bl_space_type == "PROPERTIES" and panel.bl_context == "scene"
    assert panel.poll(bpy.context) is True, "Studio Camera panel poll is False in Studio"
    properties = [area for area in screen.areas if area.type == "PROPERTIES"]
    assert properties, "no Properties area in the Studio screen"
    assert properties[0].spaces.active.context == "SCENE", properties[0].spaces.active.context
    with bpy.context.temp_override(workspace=_other_workspace()):
        assert panel.poll(bpy.context) is False, "Studio Camera panel shows outside Studio"


def _check_camera_view(screen, scene, contract) -> None:
    centre = _centre_area(screen)
    space = centre.spaces.active
    assert space.region_3d.view_perspective == "CAMERA", space.region_3d.view_perspective
    camera = scene.camera
    assert camera is not None, "no scene camera in the Studio startup"
    assert camera.data.show_passepartout is True, camera.data.show_passepartout
    assert abs(float(camera.data.passepartout_alpha) - 1.0) < 1e-6, camera.data.passepartout_alpha
    assert space.overlay.show_camera_passepartout is True, space.overlay.show_camera_passepartout
    # Idempotent: a second apply leaves everything as is.
    contract.apply(screen)
    assert _centre_area(screen).spaces.active.region_3d.view_perspective == "CAMERA"
    assert abs(float(camera.data.passepartout_alpha) - 1.0) < 1e-6
    # Resolution change changes the re-fit key (msgbus on render.resolution_x/y).
    key_before = contract.camera_frame_key(screen, centre, scene)
    scene.render.resolution_x = 1280
    key_after = contract.camera_frame_key(screen, centre, scene)
    assert key_after != key_before, (key_before, key_after)
    scene.render.resolution_x = 1920
    assert contract.camera_frame_key(screen, centre, scene) == key_before
    # The area size is part of the same key.
    assert contract.camera_frame_key(screen, centre, scene)[2:4] == (
        int(centre.width),
        int(centre.height),
    )
    # Frame margin: after view_center_camera the fit zooms the camera view back so the frame
    # leaves a visible margin on every side instead of touching the viewport edges.
    assert contract.CAMERA_FRAME_MARGIN > 0.0, contract.CAMERA_FRAME_MARGIN
    fit_zoom = 0.0
    zoom = contract.camera_frame_zoom(fit_zoom)
    assert zoom < fit_zoom, (zoom, fit_zoom)
    margin = contract.camera_frame_margin(zoom, fit_zoom)
    assert margin > 0.0, margin
    assert abs(margin - contract.CAMERA_FRAME_MARGIN) < 1e-6, (margin, contract.CAMERA_FRAME_MARGIN)
    # A real fitted zoom (view_center_camera returned ~28.9 on the 5.2.2 Mac window) gives
    # the same margin relative to the fitted frame.
    fitted = 28.945838928222656
    real_zoom = contract.camera_frame_zoom(fitted)
    assert contract.camera_frame_margin(real_zoom, fitted) > 0.0
    assert abs(contract.camera_frame_margin(real_zoom, fitted) - 0.05) < 1e-6
    assert contract.camera_frame_margin(fitted, fitted) == 0.0


def main() -> None:
    module_name = _module_arg()
    baseline = _theme_snapshot()
    default_colour = _theme_colour()
    assert _close(default_colour, (0.0, 0.0, 0.0)), default_colour
    print("FACTORY_STARTUP_THEME", default_colour, flush=True)

    result = bpy.ops.preferences.addon_enable(module=module_name)
    assert result == {"FINISHED"}, result
    # Enabled, no Studio template (--factory-startup): the theme is still the factory default.
    assert _theme_snapshot() == baseline, "enabling the add-on changed the theme"
    assert not any(
        workspace.name == "Studio" for workspace in bpy.data.workspaces
    ), "factory-startup unexpectedly has a Studio workspace"

    contract = importlib.import_module(f"{module_name}.ui.screen_contract")
    surround = importlib.import_module(f"{module_name}.ui.surround")
    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    assert bpy.context.window.workspace.name == "Studio", bpy.context.window.workspace.name
    screen = bpy.context.window.screen
    scene = bpy.context.window.scene
    contract.apply(screen)

    _check_camera_view(screen, scene, contract)
    _check_enum(contract, surround, scene, screen)

    # Studio active: the default surround colour is on the theme.
    assert _close(_theme_colour(), EXPECTED_SURROUND["DARK_GREY"]), _theme_colour()

    # Leaving the Studio workspace restores the user's own value and the whole theme.
    # Headless Blender cannot swap window.workspace, so the active workspace is overridden
    # exactly as Blender's context does when the user picks another workspace in the GUI.
    layout = _other_workspace()
    studio = bpy.data.workspaces["Studio"]
    with bpy.context.temp_override(workspace=layout):
        assert not surround.studio_workspace_active(), "workspace override not active"
        contract._workspace_changed()
        assert _close(_theme_colour(), default_colour), ("after leaving Studio", _theme_colour())
        assert not surround.is_overriding(), "surround snapshot still held outside Studio"
        assert _theme_snapshot() == baseline, "theme differs from factory default outside Studio"

    # Back in Studio: the chosen surround returns.
    with bpy.context.temp_override(workspace=studio):
        contract._workspace_changed()
        assert surround.studio_workspace_active(), "Studio workspace override not active"
        chosen = scene.plinth.surround
        assert _close(_theme_colour(), EXPECTED_SURROUND[chosen]), (chosen, _theme_colour())

    # Quitting: the persistent exit_pre handler puts the user's value back before Blender saves
    # preferences. Checked by invoking the registered handler the way Blender does on quit.
    scene.plinth.surround = "BLACK"
    assert _close(_theme_colour(), EXPECTED_SURROUND["BLACK"]), _theme_colour()
    assert surround._exit_pre_handler in bpy.app.handlers.exit_pre, "exit_pre restore not installed"
    for handler in list(bpy.app.handlers.exit_pre):
        if getattr(handler, "__name__", "") == "_exit_pre_handler":
            handler(None)
    assert _close(_theme_colour(), default_colour), ("after quit handler", _theme_colour())
    assert not surround.is_overriding(), "surround snapshot still held after quit handler"
    assert _theme_snapshot() == baseline, "theme differs from factory default after quit handler"

    # Disabling the add-on restores the user's value and the full theme.
    contract._workspace_changed()
    assert _close(_theme_colour(), EXPECTED_SURROUND["BLACK"]), _theme_colour()
    disabled = bpy.ops.preferences.addon_disable(module=module_name)
    assert disabled == {"FINISHED"}, disabled
    assert _close(_theme_colour(), default_colour), ("after disabling", _theme_colour())
    assert _theme_snapshot() == baseline, "theme differs from factory default after disabling"
    print("CAMERA_FRAME_OK", flush=True)


if __name__ == "__main__":
    main()


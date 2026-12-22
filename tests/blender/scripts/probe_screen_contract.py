# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the Stage 01b area/region contract (criterion 3).

Run as: blender -b --factory-startup --python probe_screen_contract.py -- <extension module>
Opens every Plinth workspace, checks each area's editor type and every region's visibility
against ``ui/screen_contract.py``, then turns the centre view's sidebar, tool shelf and asset
shelf on and checks that ``screen_contract.apply`` turns them off again. Exits non-zero on
any failed assertion; prints ``SCREEN_CONTRACT_OK`` on success.
"""

from __future__ import annotations

import importlib
import sys

import bpy


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


def _centre_area(screen):
    matches = [area for area in screen.areas if area.type == "VIEW_3D"]
    assert len(matches) == 1, f"{screen.name}: expected one VIEW_3D, got {len(matches)}"
    return matches[0]


def _window_for(screen):
    for window in bpy.context.window_manager.windows:
        if window.screen == screen:
            return window
    return bpy.context.window_manager.windows[0]


def _turn_region_flag_on(screen, area, flag: str) -> None:
    space = area.spaces.active
    if flag == "show_region_asset_shelf":
        # Blender's own toggle: the RNA flag is write-once / read-only in the GUI.
        window = _window_for(screen)
        region = next((item for item in area.regions if item.type == "WINDOW"), None)
        override = {"window": window, "screen": screen, "area": area}
        if region is not None:
            override["region"] = region
        with bpy.context.temp_override(**override):
            result = bpy.ops.screen.region_toggle(region_type="ASSET_SHELF")
        assert result == {"FINISHED"}, result
        return
    setattr(space, flag, True)


def _snapshot(screen, contract):
    rows = []
    for area in [item for item in screen.areas if item.type not in {"TOPBAR", "STATUSBAR"}]:
        role = contract.area_role(screen, area)
        visibility = contract.region_visibility(area)
        rows.append(
            (
                role,
                area.ui_type,
                tuple(sorted((key, bool(value)) for key, value in visibility.items())),
            )
        )
    return sorted(rows)



def _check_screen(screen, contract) -> None:
    contract.apply(screen)
    areas = [area for area in screen.areas if area.type not in {"TOPBAR", "STATUSBAR"}]
    roles = [contract.area_role(screen, area) for area in areas]
    expected_roles = [
        contract.ROLE_LIBRARY,
        contract.ROLE_CENTRE,
        contract.ROLE_SCENE,
        contract.ROLE_PROJECT,
    ]
    assert sorted(role for role in roles if role) == sorted(expected_roles), roles
    assert len(areas) == len(expected_roles)
    assert sum(1 for area in areas if area.type == "VIEW_3D") == 1
    assert sum(1 for area in areas if area.ui_type == "VIEW_3D") == 1
    library = contract.library_area(screen)
    assert library is not None and library.ui_type == "ASSETS"
    assert library.type == "FILE_BROWSER"
    assert library.spaces.active.browse_mode == "ASSETS"

    for area in areas:
        role = contract.area_role(screen, area)
        table = contract.AREA_TABLE[role]
        assert area.ui_type == table["ui_type"], (role, area.ui_type)
        assert area.ui_type == contract.expected_area_type(role)
        visibility = contract.region_visibility(area)
        expected = table["regions"]
        for region_type, visible in visibility.items():
            if region_type in expected:
                assert bool(visible) is bool(expected[region_type]), (
                    screen.name,
                    role,
                    region_type,
                    visible,
                    expected[region_type],
                )
            else:
                assert region_type in {"WINDOW", "EXECUTE"}, (
                    f"{role}: region {region_type} is not in AREA_TABLE"
                )
                assert visible is True, (role, region_type)

    # Idempotent: a second apply changes nothing.
    before = _snapshot(screen, contract)
    contract.apply(screen)
    assert _snapshot(screen, contract) == before
    _check_region_toggles(screen, contract)


def _check_region_toggles(screen, contract) -> None:
    centre = _centre_area(screen)
    _turn_region_flag_on(screen, centre, "show_region_ui")
    _turn_region_flag_on(screen, centre, "show_region_toolbar")
    _turn_region_flag_on(screen, centre, "show_region_asset_shelf")
    centre = _centre_area(screen)
    space = centre.spaces.active
    assert space.show_region_ui is True, "could not turn the sidebar on for the test"
    assert space.show_region_toolbar is True, "could not turn the tool shelf on for the test"
    assert space.show_region_asset_shelf is True, "could not turn the asset shelf on for the test"
    contract.apply(screen)
    centre = _centre_area(screen)
    space = centre.spaces.active
    assert space.show_region_ui is False
    assert space.show_region_toolbar is False
    assert space.show_region_asset_shelf is False
    assert space.show_region_header is True
    assert space.show_region_hud is True
    assert space.shading.type == "RENDERED"
    assert space.region_3d.view_perspective == "CAMERA"
    # Library area: the catalog tree (TOOLS, gap G4) is shown by default; hiding it is undone
    # by the contract when it runs again.
    library = contract.library_area(screen)
    library_space = library.spaces.active
    assert library_space.show_region_toolbar is True
    library_space.show_region_toolbar = False
    assert library_space.show_region_toolbar is False, "could not hide the catalog tree"
    contract.apply(screen)
    library_space = contract.library_area(screen).spaces.active
    assert library_space.show_region_toolbar is True
    assert library_space.show_region_header is True


def main() -> None:
    module_name = _module_arg()
    result = bpy.ops.preferences.addon_enable(module=module_name)
    assert result == {"FINISHED"}, result
    shell = importlib.import_module(f"{module_name}.ui.studio_shell")
    contract = importlib.import_module(f"{module_name}.ui.screen_contract")
    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    workspaces = []
    for name in shell.PLINTH_WORKSPACE_NAMES:
        workspace = bpy.data.workspaces.get(name)
        assert workspace is not None, f"missing Plinth workspace {name}"
        workspaces.append(workspace)
    assert workspaces, "no Plinth workspaces declared"
    for workspace in workspaces:
        assert len(workspace.screens) >= 1, workspace.name
        for screen in workspace.screens:
            _check_screen(screen, contract)

    # register/unregister cycles leave no error and re-register idempotently.
    contract.unregister()
    contract.register()
    for workspace in workspaces:
        for screen in workspace.screens:
            contract.apply(screen)
            _centre_area(screen)
    print("SCREEN_CONTRACT_OK", flush=True)


if __name__ == "__main__":
    main()

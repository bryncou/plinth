# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b UI pass: icon validity through ui/icons.py (criterion 4)."""

from __future__ import annotations

from bl_helpers import extension_module, scripts_dir


def _ui_module(name: str):
    import importlib

    return importlib.import_module(f"{extension_module()}.ui.{name}")


def test_every_icon_name_is_a_blender_builtin_or_a_documented_custom_icon() -> None:
    import bpy

    icons = _ui_module("icons")
    prop = bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"]
    valid = {item.identifier for item in prop.enum_items}
    design = None

    from bl_helpers import repo_root

    design = (repo_root() / "docs" / "DESIGN.md").read_text(encoding="utf-8")
    for name in icons.used_names():
        if icons.is_custom(name):
            icon_id = icons.custom_id(name)
            assert icon_id in design, f"{name} missing from docs/DESIGN.md"
            assert icon_id in icons.CUSTOM_ICONS, name
        else:
            assert name in valid, f"{name} is not a Blender 5.2 built-in icon"


def test_style_lookups_return_theme_colours() -> None:
    style = _ui_module("style")
    theme = __import__("bpy").context.preferences.themes[0]
    regular = tuple(theme.user_interface.wcol_regular.inner)
    background = style.panel_background()
    assert background[:3] == regular[:3]
    tooltip = tuple(theme.user_interface.wcol_tooltip.text)
    assert style.hud_text()[:3] == tooltip[:3]


def test_theme_ui_style_and_fonts_are_blender_defaults_in_the_template() -> None:
    """Criterion 2: the template leaves themes, UI styles and font paths untouched."""
    from bl_helpers import run_blender_script

    result = run_blender_script(scripts_dir() / "probe_theme.py", extension_module(), timeout=240)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"theme probe exited {result.returncode}\n{output}"
    assert "THEME_PROBE_OK" in output, output
    assert "Traceback" not in output, output

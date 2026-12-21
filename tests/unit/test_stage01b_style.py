# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b style rule: no colour literals, every icon through ui/icons.py (criteria 3, 4)."""

from __future__ import annotations

import re

from helpers import EXTENSION_DIR, REPO_ROOT

UI_DIR = EXTENSION_DIR / "ui"

# Hex colour literals such as "#1A1A1A" (not the "# noqa" comment marker or "#f1" text).
HEX_COLOUR = re.compile(r"""["']#[0-9a-fA-F]{3,8}["']""")
# RGBA float tuple literals such as (0.1, 0.2, 0.3, 0.9).
RGBA_TUPLE = re.compile(r"\(\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*\)")
# RGB float tuple literals on lines that name a colour (positions, scales and property
# defaults are not colours).
RGB_TUPLE = re.compile(r"\(\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*\)")
COLOUR_WORD = re.compile(r"colou?r|rgb|background|foreground|fill|border|shade|swatch", re.I)


def _colour_literals(line: str) -> bool:
    if HEX_COLOUR.search(line) or RGBA_TUPLE.search(line):
        return True
    code = line.split("#", 1)[0]
    if "default" in code or "shader" in code:
        return False
    return bool(RGB_TUPLE.search(code) and COLOUR_WORD.search(code))


def _ui_sources() -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(UI_DIR.glob("*.py"))}


def test_no_colour_literals_in_ui_drawing_code() -> None:
    """Criterion 3: UI drawing code holds no hex colours or RGB/RGBA tuple literals."""
    offenders: list[str] = []
    for name, text in _ui_sources().items():
        for number, line in enumerate(text.splitlines(), start=1):
            if _colour_literals(line):
                offenders.append(f"{name}:{number}: colour literal: {line.strip()}")
    assert not offenders, "\n".join(offenders)


def test_style_module_holds_only_theme_lookups() -> None:
    """Criterion 3: ui/style.py reads colours from the active theme, never from literals."""
    style = (UI_DIR / "style.py").read_text(encoding="utf-8")
    assert "bpy.context.preferences.themes[0]" in style
    for line in style.splitlines():
        assert not _colour_literals(line), line
    assert not (UI_DIR / "theme.py").exists()


def test_every_icon_goes_through_icons_module() -> None:
    """Criterion 4: no icon= string literal appears outside ui/icons.py."""
    offenders: list[str] = []
    for path in sorted(EXTENSION_DIR.rglob("*.py")):
        if path.name == "icons.py":
            continue
        text = path.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            if re.search(r"icon\s*=\s*[\"']", line):
                offenders.append(f"{path.relative_to(REPO_ROOT)}:{number}: {line.strip()}")
            if re.search(r"\bicon\s*=\s*\(?\s*[\"'][A-Z_0-9]+[\"']", line):
                offenders.append(f"{path.relative_to(REPO_ROOT)}:{number}: {line.strip()}")
    assert not offenders, "\n".join(offenders)


def _icons_module():
    import importlib.util

    path = UI_DIR / "icons.py"
    spec = importlib.util.spec_from_file_location("plinth_ui_icons", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_icons_module_covers_the_plinth_concepts() -> None:
    icons = _icons_module()
    for concept in (
        "rail_finishes",
        "rail_lighting",
        "rail_backdrops",
        "rail_textures",
        "rail_scene",
        "import",
        "render",
        "workspace_setup",
        "workspace_finishes",
        "workspace_lighting",
        "workspace_output",
        "workspace_graph",
        "undo",
        "redo",
        "zoom_in",
        "zoom_out",
        "frame_all",
        "open_graph",
        "wordmark",
    ):
        assert concept in icons.ICONS, concept
        assert icons.icon(concept)


def test_custom_icon_files_exist_and_are_documented() -> None:
    """Criterion 4: every custom icon has its files and is listed in docs/DESIGN.md."""
    icons = _icons_module()
    design = (REPO_ROOT / "docs" / "DESIGN.md").read_text(encoding="utf-8")
    for name in icons.used_names():
        if not icons.is_custom(name):
            continue
        icon_id = icons.custom_id(name)
        assert (EXTENSION_DIR / "assets" / "icons" / f"{icon_id}.png").is_file()
        assert icon_id in design
    for icon_id in icons.CUSTOM_ICONS:
        assert (EXTENSION_DIR / "assets" / "icons" / f"{icon_id}.png").is_file()


def test_no_theme_xml_or_fonts_ship_in_the_addon() -> None:
    """Criterion 2: no theme XML and no font files are in addon/."""
    forbidden = (".xml", ".ttf", ".otf", ".woff", ".woff2")
    found = [
        str(path.relative_to(REPO_ROOT))
        for path in EXTENSION_DIR.rglob("*")
        if path.is_file() and path.suffix.lower() in forbidden
    ]
    assert not found, found


def test_design_doc_documents_the_style_rule_and_layout() -> None:
    design = (REPO_ROOT / "docs" / "DESIGN.md").read_text(encoding="utf-8")
    for heading in ("style rule", "Layout", "Icon table"):
        assert heading.lower() in design.lower(), heading

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b criteria 2 and 5: no painted UI, no colour literals, idempotent draw hooks."""

from __future__ import annotations

import importlib.util
import re
import types

from helpers import EXTENSION_DIR, REPO_ROOT

UI_DIR = EXTENSION_DIR / "ui"

# GPU/blf drawing is only allowed for the Stage 05 light Gizmo handles (and a highlight gizmo
# if one is added); every other UI module draws with Blender's own panels and widgets.
GIZMO_ALLOWLIST = {"lighting_gizmo.py", "highlight_gizmo.py"}
GPU_BLF = re.compile(
    r"(?:\bblf\.|\bgpu\.|batch_for_shader|\b(?:import|from)\s+(?:blf|gpu)\b)"
)
# Hex colour literals such as "#1A1A1A" (not the "noqa" comment marker or "#f1" text).
HEX_COLOUR = re.compile(r"""["']#[0-9a-fA-F]{3,8}["']""")
# RGBA float tuple literals such as (0.1, 0.2, 0.3, 0.9).
RGBA_TUPLE = re.compile(
    r"\(\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*\)"
)
RGB_TUPLE = re.compile(
    r"\(\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*,\s*-?\d*\.\d+\s*\)"
)
COLOUR_WORD = re.compile(r"colou?r|rgb|background|foreground|fill|border|shade|swatch", re.I)


def _ui_sources() -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(UI_DIR.glob("*.py"))}


def _colour_literal(line: str) -> bool:
    if HEX_COLOUR.search(line) or RGBA_TUPLE.search(line):
        return True
    code = line.split("#", 1)[0]
    if "default" in code or "shader" in code:
        return False
    return bool(RGB_TUPLE.search(code) and COLOUR_WORD.search(code))


def test_no_painted_ui_blf_or_gpu_outside_gizmo_allowlist() -> None:
    """Criterion 2: no blf/gpu/batch_for_shader in ui/ except the Gizmo allow-list."""
    offenders: list[str] = []
    for name, text in _ui_sources().items():
        if name in GIZMO_ALLOWLIST:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if GPU_BLF.search(line):
                offenders.append(f"{name}:{number}: painted UI call: {line.strip()}")
    assert not offenders, "\n".join(offenders)


def test_no_colour_literals_in_ui_except_gizmo_modules() -> None:
    """Criterion 2: no hex or RGB(A) colour literals remain in the UI drawing code."""
    offenders: list[str] = []
    for name, text in _ui_sources().items():
        if name in GIZMO_ALLOWLIST:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if _colour_literal(line):
                offenders.append(f"{name}:{number}: colour literal: {line.strip()}")
    assert not offenders, "\n".join(offenders)


def test_no_colour_literals_outside_material_and_lighting_data_modules() -> None:
    """Criterion 2: RGB(A) colour literals only remain as material/lighting/render data.

    UI modules are covered by the stricter test above; this catches stray colour literals in
    the rest of the add-on. The allowed modules define shader/light colours and the neutral
    sRGB fallback for unparseable CAD colours, never UI styling.
    """
    allowed = {
        "core/colour.py",
        "core/colour_books.py",
        "core/finishes.py",
        "core/lighting.py",
        "core/rules.py",
        "ui/finish_rules.py",
        "ui/highlight_gizmo.py",
        "ui/lighting_gizmo.py",
    }
    offenders: list[str] = []
    for path in sorted(EXTENSION_DIR.rglob("*.py")):
        relative = path.relative_to(EXTENSION_DIR).as_posix()
        if relative in allowed:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if _colour_literal(line):
                offenders.append(f"{relative}:{number}: {line.strip()}")
    assert not offenders, "\n".join(offenders)


def test_no_hex_colour_literals_outside_material_data_modules() -> None:
    """Criterion 2: hex colour literals only remain as CAD/material data, never UI styling."""
    allowed = {
        "core/rules.py",
        "core/colour_books.py",
        "ui/finish_rules.py",
    }
    offenders: list[str] = []
    for path in sorted(EXTENSION_DIR.rglob("*.py")):
        relative = path.relative_to(EXTENSION_DIR).as_posix()
        if relative in allowed:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if HEX_COLOUR.search(line):
                offenders.append(f"{relative}:{number}: {line.strip()}")
    assert not offenders, "\n".join(offenders)


def test_painted_theme_and_library_panel_modules_are_gone() -> None:
    """Criterion 2 / Step A1: theme.py and library_panel.py are removed, no studio_draw paint."""
    assert not (UI_DIR / "theme.py").exists()
    assert not (UI_DIR / "library_panel.py").exists()
    draw = (UI_DIR / "studio_draw.py").read_text(encoding="utf-8")
    for token in ("blf", "gpu", "batch_for_shader", "def draw"):
        assert token not in draw, f"studio_draw.py still paints: {token}"
    addon_init = (UI_DIR / "__init__.py").read_text(encoding="utf-8")
    assert "inspector_input" not in addon_init
    assert "PLINTH_PT_hello" not in addon_init


def test_no_theme_xml_or_fonts_ship_in_the_addon() -> None:
    """Style rule 1: no theme XML and no font files are in addon/."""
    forbidden = (".xml", ".ttf", ".otf", ".woff", ".woff2")
    found = [
        str(path.relative_to(REPO_ROOT))
        for path in EXTENSION_DIR.rglob("*")
        if path.is_file() and path.suffix.lower() in forbidden
    ]
    assert not found, found


def test_draw_hooks_attach_once_and_remove_cleanly() -> None:
    """Criterion 5 / Step A7: a header or menu hook draws once and is removed on teardown."""
    spec = importlib.util.spec_from_file_location(
        "plinth_draw_hooks_under_test", UI_DIR / "draw_hooks.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def fake_owner() -> types.SimpleNamespace:
        funcs: list = []

        def draw(self):  # pragma: no cover - never called
            return None

        draw._draw_funcs = funcs  # type: ignore[attr-defined]

        def append(func):
            funcs.append(func)

        def prepend(func):
            funcs.insert(0, func)

        def remove(func):
            funcs.remove(func)

        return types.SimpleNamespace(draw=draw, append=append, prepend=prepend, remove=remove)

    owner = fake_owner()

    def first(_self):
        return None

    def second(_self):
        return None

    assert module.append_draw(owner, first) is True
    assert module.append_draw(owner, first) is False
    assert module.prepend_draw(owner, second) is True
    assert module.prepend_draw(owner, second) is False
    assert owner.draw._draw_funcs == [second, first]
    assert module.is_attached(owner, first) is True
    assert module.detach_all() is None
    assert owner.draw._draw_funcs == []
    assert module.is_attached(owner, first) is False
    assert module.remove_draw(owner, first) is False


def test_no_theme_or_font_preference_writes_in_addon() -> None:
    """Criterion 8: no theme/ui_style/font mutations except the Studio-only surround colour.

    The PROJECT RULE in ``tasks/ui3-common.md`` allows the Studio camera-frame surround colour
    (Bryn's camera-frame item) to set ``theme.view_3d.camera_passepartout`` while the Studio
    workspace is active; ``ui/surround.py`` is the only module allowed to touch
    ``preferences.themes`` and must assign nothing but ``camera_passepartout`` on it.
    """
    pattern = re.compile(r"preferences\.(?:themes|ui_styles)|font_path_ui|font_path_ui_mono")
    allowed = {"ui/surround.py"}
    offenders: list[str] = []
    for path in sorted(EXTENSION_DIR.rglob("*.py")):
        relative = path.relative_to(EXTENSION_DIR).as_posix()
        if relative in allowed:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if pattern.search(line):
                offenders.append(
                    f"{path.relative_to(REPO_ROOT)}:{number}: {line.strip()}"
                )
    assert not offenders, "\n".join(offenders)
    surround_text = "\n".join(
        line.split("#", 1)[0]
        for line in (EXTENSION_DIR / "ui" / "surround.py")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assignments = re.findall(r"\.\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)", surround_text)
    theme_attrs = {
        "camera_passepartout",
        "space",
        "grid",
        "background_type",
        "high_gradient",
        "gradient",
    }
    written = sorted(attr for attr in set(assignments) if attr in theme_attrs)
    assert written == ["camera_passepartout"], written
    assert "ui_styles" not in surround_text

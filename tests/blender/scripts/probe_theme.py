# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Criterion 2: the template leaves Blender's theme, UI style and fonts untouched.

Runs as: blender -b --factory-startup --python probe_theme.py -- <extension module>
A factory-default Blender subprocess dumps themes/ui_styles/font paths; this process then
enables the add-on, starts the template and dumps the same values. They must be identical.
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent


def _args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _dump_module():
    spec = importlib.util.spec_from_file_location("plinth_theme_dump", HERE / "probe_theme_dump.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    args = _args()
    if not args:
        raise SystemExit("usage: ... -- <extension module>")
    module_name = args[0]
    dump = _dump_module()
    tmp_dir = Path(tempfile.mkdtemp(prefix="plinth-theme-"))
    factory_path = tmp_dir / "factory.json"
    result = subprocess.run(
        [
            bpy.app.binary_path,
            "-b",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(HERE / "probe_theme_dump.py"),
            "--",
            str(factory_path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    output = (result.stdout or "") + (result.stderr or "")
    assert result.returncode == 0 and "THEME_DUMP_OK" in output, output
    factory = json.loads(factory_path.read_text(encoding="utf-8"))

    assert bpy.ops.preferences.addon_enable(module=module_name) == {"FINISHED"}
    core = importlib.import_module(f"{module_name}.core.studio")
    shell = importlib.import_module(f"{module_name}.ui.studio_shell")
    assert bpy.ops.wm.read_homefile(app_template=core.TEMPLATE_ID, load_ui=True) == {"FINISHED"}
    assert shell.is_template_active() and shell.is_studio_mode()
    template = dump.dump_preferences()

    for section in ("themes", "ui_styles"):
        expected = factory[section]
        actual = template[section]
        assert set(actual) == set(expected), (
            section,
            sorted(set(expected) ^ set(actual))[:20],
        )
        differing = [key for key in expected if expected[key] != actual[key]]
        assert not differing, (
            section,
            [(key, expected[key], actual[key]) for key in differing[:10]],
        )
    assert factory["font_path_ui"] == "", factory["font_path_ui"]
    assert factory["font_path_ui_mono"] == "", factory["font_path_ui_mono"]
    assert template["font_path_ui"] == "", template["font_path_ui"]
    assert template["font_path_ui_mono"] == "", template["font_path_ui_mono"]

    # No theme XML and no font files ship inside the extension.
    addon_dir = Path(bpy.utils.user_resource("EXTENSIONS")) / "user_default" / "plinth"
    forbidden = {".xml", ".ttf", ".otf", ".woff", ".woff2"}
    found = [
        str(path)
        for path in addon_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in forbidden
    ]
    assert not found, found
    print("THEME_PROBE_OK", flush=True)


if __name__ == "__main__":
    main()

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Dump the current theme, UI style and font paths of a Blender session as JSON.

Run as: blender -b --factory-startup --python probe_theme_dump.py -- <out.json>
"""

from __future__ import annotations

import json
import sys

import bpy


def _collect(struct, prefix: str, out: dict) -> None:
    for prop in struct.bl_rna.properties:
        key = prop.identifier
        if key in {"rna_type", "name"} or key.startswith("bl_"):
            continue
        try:
            value = getattr(struct, key)
        except Exception:  # noqa: BLE001
            continue
        if prop.type == "POINTER":
            if value is not None:
                _collect(value, f"{prefix}.{key}", out)
        elif prop.type == "COLLECTION":
            continue
        else:
            try:
                if hasattr(value, "__len__") and not isinstance(value, str):
                    out[f"{prefix}.{key}"] = [float(item) for item in value]
                else:
                    out[f"{prefix}.{key}"] = value
            except Exception:  # noqa: BLE001
                pass


def dump_preferences() -> dict:
    prefs = bpy.context.preferences
    data: dict = {}
    themes: dict = {}
    for index, theme in enumerate(prefs.themes):
        _collect(theme, f"themes[{index}]", themes)
    styles: dict = {}
    for index, style in enumerate(prefs.ui_styles):
        _collect(style, f"ui_styles[{index}]", styles)
    data["themes"] = themes
    data["ui_styles"] = styles
    data["font_path_ui"] = str(getattr(prefs.view, "font_path_ui", ""))
    data["font_path_ui_mono"] = str(getattr(prefs.view, "font_path_ui_mono", ""))
    return data


def main() -> None:
    raw = sys.argv
    args = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not args:
        raise SystemExit("usage: ... -- <out.json>")
    with open(args[0], "w", encoding="utf-8") as handle:
        json.dump(dump_preferences(), handle, indent=1, sort_keys=True)
    print("THEME_DUMP_OK", flush=True)


if __name__ == "__main__":
    main()

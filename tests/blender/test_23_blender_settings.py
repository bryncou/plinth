# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender Settings in the Plinth menu and the Studio theme guard, headless."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from bl_helpers import extension_module, run_blender_script

_PROBE = '''
import importlib
import sys
from types import SimpleNamespace

import bpy


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


class _Row:
    """Records what PLINTH_MT_app draws, in order."""

    def __init__(self) -> None:
        self.widgets: list[tuple[str, str, dict]] = []

    def operator(self, idname: str, *args, **kwargs):
        self.widgets.append(("operator", idname, kwargs))
        return SimpleNamespace()

    def menu(self, idname: str, *args, **kwargs):
        self.widgets.append(("menu", idname, kwargs))
        return SimpleNamespace()

    def separator(self, *args, **kwargs):
        kind = args[0] if args else kwargs.get("type", "")
        self.widgets.append(("separator", str(kind), {}))

    def label(self, *_args, **_kwargs):
        return None

    def row(self, *_args, **_kwargs):
        return self


def _menu(shell):
    layout = _Row()
    shell.PLINTH_MT_app.draw(
        SimpleNamespace(layout=layout), SimpleNamespace(scene=bpy.context.scene)
    )
    return layout.widgets


def _close(colour, expected) -> bool:
    return len(colour) == len(expected) and all(
        abs(a - b) < 1e-5 for a, b in zip(colour, expected, strict=True)
    )


def main() -> None:
    module_name = _module_arg()
    assert bpy.ops.preferences.addon_enable(module=module_name) == {"FINISHED"}
    shell = importlib.import_module(f"{module_name}.ui.studio_shell")
    surround = importlib.import_module(f"{module_name}.ui.surround")
    assert hasattr(bpy.ops.screen, "userpref_show")

    # Outside Studio: Blender Settings... sits directly above the separator.
    outside = _menu(shell)
    ids = [idname for _kind, idname, _kwargs in outside]
    assert ids == [
        "plinth.back_to_studio",
        "screen.userpref_show",
        "",
        "plinth.studio_defaults",
        "plinth.open_studio",
    ], ids
    settings_entry = outside[1][2]
    assert settings_entry.get("text") == "Blender Settings...", settings_entry
    assert settings_entry.get("icon") == "PREFERENCES", settings_entry
    assert outside[2][0] == "separator" and outside[3][1] == "plinth.studio_defaults"

    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    inside = _menu(shell)
    ids = [idname for _kind, idname, _kwargs in inside]
    assert ids == [
        "plinth.open_in_blender",
        "plinth.screen_choices_show",
        "screen.userpref_show",
        "",
        "plinth.studio_defaults",
        "plinth.open_studio",
    ], ids
    choose_entry = inside[1][2]
    settings_entry = inside[2][2]
    assert choose_entry.get("text") == "Choose What Shows...", choose_entry
    assert choose_entry.get("icon") == "HIDE_OFF", choose_entry
    assert settings_entry.get("text") == "Blender Settings...", settings_entry
    assert settings_entry.get("icon") == "PREFERENCES", settings_entry
    assert choose_entry.get("icon") != settings_entry.get("icon")
    assert inside[3][0] == "separator" and inside[4][1] == "plinth.studio_defaults"

    # Theme guard: with auto-save off and a Preferences window reported open, the user's own
    # camera_passepartout is put back and the Studio colour returns when the window closes.
    window = bpy.context.window_manager.windows[0]
    scene = window.scene
    preferences = bpy.context.preferences
    theme = preferences.themes[0].view_3d
    auto_save = preferences.use_preferences_save
    user_colour = (0.123, 0.234, 0.345)
    studio_colour = surround.SURROUND_COLOURS[surround.selected_surround(scene)]
    surround.restore()
    theme.camera_passepartout = user_colour
    # Theme colours are stored as sRGB bytes, so compare against what Blender kept.
    user_colour = tuple(theme.camera_passepartout)
    assert surround.apply_to_studio(scene) is True
    assert _close(tuple(theme.camera_passepartout), studio_colour)
    assert surround.is_overriding()

    reported_open = [True]
    original_open = surround.preferences_window_open
    try:
        preferences.use_preferences_save = False
        surround.preferences_window_open = lambda: reported_open[0]
        assert surround.guard_preferences_window() is True
        assert _close(tuple(theme.camera_passepartout), user_colour)
        assert surround.is_overriding(), "the snapshot was dropped while guarding"
        # The timer tick holds the user's value and keeps running while the snapshot exists.
        assert surround._preferences_guard_timer() == surround._PREFERENCES_GUARD_INTERVAL
        assert _close(tuple(theme.camera_passepartout), user_colour)

        reported_open[0] = False
        assert surround.guard_preferences_window() is False
        assert _close(tuple(theme.camera_passepartout), studio_colour)
        assert surround.is_overriding()

        # Auto-save on needs no guard: quitting restores the theme via exit_pre.
        preferences.use_preferences_save = True
        reported_open[0] = True
        assert surround.guard_preferences_window() is False
        assert _close(tuple(theme.camera_passepartout), studio_colour)
        preferences.use_preferences_save = False
        assert surround.guard_preferences_window() is True
        assert _close(tuple(theme.camera_passepartout), user_colour)
    finally:
        surround.preferences_window_open = original_open
        preferences.use_preferences_save = auto_save

    # The material graph is a temporary window too; only a PREFERENCES area is the settings.
    graph_screen = SimpleNamespace(
        is_temporary=True,
        areas=[SimpleNamespace(type="NODE_EDITOR")],
    )
    assert not surround._window_is_preferences(SimpleNamespace(screen=graph_screen))
    graph_screen.areas = [SimpleNamespace(type="PREFERENCES")]
    assert surround._window_is_preferences(SimpleNamespace(screen=graph_screen))
    assert not surround.preferences_window_open()

    # Headless has no timer loop, so no guard timer is registered in background runs.
    surround._ensure_preferences_guard_timer()
    assert surround._PREFERENCES_GUARD_TIMER is None

    surround.restore()
    assert _close(tuple(theme.camera_passepartout), user_colour)
    print("BLENDER_SETTINGS_OK", flush=True)


if __name__ == "__main__":
    main()
'''


def test_blender_settings_menu_and_theme_guard() -> None:
    temp = Path(tempfile.mkdtemp(prefix="plinth-blender-settings-"))
    try:
        script = temp / "probe_blender_settings.py"
        script.write_text(_PROBE, encoding="utf-8")
        result = run_blender_script(script, extension_module(), timeout=120)
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert result.returncode == 0, (
            f"blender settings probe exited {result.returncode}\n{output}"
        )
        assert "BLENDER_SETTINGS_OK" in output, output
        assert "Traceback" not in output, output
        assert "RuntimeError" not in output, output
    finally:
        shutil.rmtree(temp, ignore_errors=True)


# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b Step C item 1: Model / Studio / Cameras collections, headless."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_scene_collections_created_on_import_preset_camera_and_never_on_open() -> None:
    script = scripts_dir() / "probe_scene_collections.py"
    result = run_blender_script(script, extension_module(), timeout=120)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"scene collections probe exited {result.returncode}\n{output}"
    assert "SCENE_COLLECTIONS_OK" in output, output
    assert "SCENE_COLLECTIONS_TEMPLATE_OK" in output, output
    assert "SCENE_COLLECTIONS_OPEN_CHANGES_NOTHING_OK" in output, output
    assert "SCENE_COLLECTIONS_PRESET_OK" in output, output
    assert "SCENE_COLLECTIONS_CAMERA_OK" in output, output
    assert "SCENE_COLLECTIONS_IMPORT_OK" in output, output
    assert "Traceback" not in output, output
    assert "RuntimeError" not in output, output

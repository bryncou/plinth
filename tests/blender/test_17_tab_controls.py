# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The controls of the Scene, Material, Camera, Lighting and Image tabs change real data."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_tab_controls_write_blender_data() -> None:
    script = scripts_dir() / "probe_tab_controls.py"
    result = run_blender_script(script, extension_module(), timeout=240)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"tab controls probe exited {result.returncode}\n{output}"
    for name in (
        "LIGHTING",
        "CAMERA",
        "IMAGE",
        "LOOKS",
        "EFFECTS",
        "TEXTURES",
        "MULTI",
        "SETS",
        "SCENE",
    ):
        assert f"TAB_CONTROLS_{name}_OK" in output, output
    assert "Traceback" not in output, output

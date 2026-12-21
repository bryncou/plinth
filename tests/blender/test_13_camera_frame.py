# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b Step A camera frame: camera view, surround enum and theme restore (criterion 8)."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_camera_view_passepartout_surround_and_theme_restore() -> None:
    script = scripts_dir() / "probe_camera_frame.py"
    result = run_blender_script(script, extension_module(), timeout=180)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"camera frame probe exited {result.returncode}\n{output}"
    assert "CAMERA_FRAME_OK" in output, output
    assert "Traceback" not in output, output
    assert "AssertionError" not in output, output

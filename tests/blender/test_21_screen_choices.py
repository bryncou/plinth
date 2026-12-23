# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Choose What Shows: top row, Library categories/dropdown, contract and persistence, headless."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_screen_choices_probe() -> None:
    script = scripts_dir() / "probe_screen_choices.py"
    result = run_blender_script(script, extension_module(), timeout=180)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"screen choices probe exited {result.returncode}\n{output}"
    assert "SCREEN_CHOICES_OK" in output, output
    assert "Traceback" not in output, output
    assert "RuntimeError" not in output, output

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b criterion 7: space.context and pin_id per Project tab, headless."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_project_tabs_context_and_pin_per_tab() -> None:
    script = scripts_dir() / "probe_project_tabs.py"
    result = run_blender_script(script, extension_module(), timeout=120)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"project tabs probe exited {result.returncode}\n{output}"
    assert "PROJECT_TABS_OK" in output, output
    assert "Traceback" not in output, output
    assert "RuntimeError" not in output, output

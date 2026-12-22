# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b criterion 3: the Studio screen area/region contract, headless."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_screen_contract_areas_regions_and_region_toggles() -> None:
    script = scripts_dir() / "probe_screen_contract.py"
    result = run_blender_script(script, extension_module(), timeout=120)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"screen contract probe exited {result.returncode}\n{output}"
    assert "SCREEN_CONTRACT_OK" in output, output
    assert "Traceback" not in output, output
    assert "RuntimeError" not in output, output

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b Step C item 2: finish right-click entries in Studio only, headless."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_finish_context_menu_entries_present_in_studio_and_gone_after_unregister() -> None:
    script = scripts_dir() / "probe_finish_menus.py"
    result = run_blender_script(script, extension_module(), timeout=120)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"finish menus probe exited {result.returncode}\n{output}"
    assert "FINISH_MENUS_OK" in output, output
    assert "FINISH_MENU_OPERATORS_OK" in output, output
    assert "Traceback" not in output, output
    assert "RuntimeError" not in output, output

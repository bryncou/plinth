# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Colours, environments, backplates, models and favourites from the Library."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_library_content_probe() -> None:
    """Every Library item is dropped once and ends up where the Studio puts it."""
    result = run_blender_script(
        scripts_dir() / "probe_library_content.py", extension_module(), timeout=300
    )
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"library content probe exited {result.returncode}\n{output}"
    assert "CONTENT_PROBE_OK" in output and "Traceback" not in output, output

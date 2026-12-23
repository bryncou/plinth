# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Render Queue tab: its list, its fields and its buttons work on the real queue."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_render_queue_tab() -> None:
    script = scripts_dir() / "probe_render_queue_ui.py"
    result = run_blender_script(script, extension_module(), timeout=240)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"render queue tab probe exited {result.returncode}\n{output}"
    for name in (
        "EMPTY",
        "ADD",
        "SEVERAL",
        "COPY_SETTINGS",
        "FIELDS",
        "LIST",
        "STATES",
        "PICTURE",
        "MANY",
        "STOCK",
    ):
        assert f"RENDER_QUEUE_UI_{name}_OK" in output, output
    assert "Traceback" not in output, output

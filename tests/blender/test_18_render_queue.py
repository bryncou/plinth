# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The render queue freezes a scene without touching it, and renders it as Blender would."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_queue_renders_what_blender_renders() -> None:
    script = scripts_dir() / "probe_render_queue_worker.py"
    result = run_blender_script(script, extension_module(), timeout=600)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"render queue probe exited {result.returncode}\n{output}"
    for name in (
        "FREEZE",
        "EQUAL",
        "PICKS",
        "FORMATS",
        "FOLDER",
        "NODES",
        "ADDING",
        "TWO_MULTI_MATERIALS",
        "SETUPS",
        "WARNINGS",
        "FAILURES",
        "TIME",
    ):
        assert f"RENDER_QUEUE_{name}_OK" in output, output
    assert "Traceback" not in output, output

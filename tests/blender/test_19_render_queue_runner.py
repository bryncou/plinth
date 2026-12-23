# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The render queue runs its jobs one by one and survives crashes, File > New and quitting."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_render_queue_runner() -> None:
    script = scripts_dir() / "probe_render_queue_runner.py"
    result = run_blender_script(script, extension_module(), timeout=240)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"runner probe exited {result.returncode}\n{output}"
    for name in (
        "COMMAND",
        "RESULTS",
        "CHANGES",
        "STOP",
        "NEW_FILE",
        "LIVE_VIEW",
        "KEEP_AWAKE",
        "ELSEWHERE",
        "CRASHED_BLENDER",
    ):
        assert f"RENDER_QUEUE_RUNNER_{name}_OK" in output, output
    assert "Traceback" not in output, output

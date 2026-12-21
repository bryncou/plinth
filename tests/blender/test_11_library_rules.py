# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 04: Library asset registration, drag-drop semantics, Finish Rules, stock round trips."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_library_rules_probe() -> None:
    """One probe covers criteria 1-3, 5, 7-10 end to end inside Blender."""
    script = scripts_dir() / "probe_library.py"
    result = run_blender_script(script, extension_module(), timeout=900)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"library probe exited {result.returncode}\n{output}"
    assert "Traceback" not in output, output
    for marker in (
        "LIBRARY_REGISTERED",
        "LIBRARY_DROPS_OK",
        "LIBRARY_DROPS_EVAL_OK",
        "LIBRARY_SHELF_DRAG_OK",
        "LIBRARY_NATIVE_DROPS_OK",
        "LIBRARY_RULES_OK",
        "LIBRARY_FOREIGN_OK",
        "LIBRARY_MY_FINISHES_OK",
        "LIBRARY_STOCK_ROUNDTRIP_OK",
        "LIBRARY_PROBE_OK",
    ):
        assert marker in output, f"missing {marker}\n{output}"
    for line in output.splitlines():
        if line.startswith("LIBRARY_"):
            print(f"[library] {line}")

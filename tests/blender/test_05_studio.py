# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01 Studio shell: fresh install, layout, defaults, headers, escape hatch, cleanup."""

from __future__ import annotations

from bl_helpers import extension_module, run_blender_script, scripts_dir


def test_fresh_install_studio_shell_probe() -> None:
    script = scripts_dir() / "probe_studio.py"
    result = run_blender_script(script, extension_module(), timeout=120)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"studio probe exited {result.returncode}\n{output}"
    assert "STUDIO_PROBE_OK" in output, output
    assert "Traceback" not in output, output
    assert "RuntimeError" not in output, output

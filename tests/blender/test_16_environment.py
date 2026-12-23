# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment tab controls, checked in rendered pixels."""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from bl_helpers import (
    blender_binary,
    extension_module,
    repo_root,
    run_blender_script,
    scripts_dir,
)

_TESTS_DIR = str(repo_root() / "tests")
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from compat import harness as compat  # noqa: E402


def test_environment_controls_and_stock_render() -> None:
    """Every Environment control does what it says, and stock Blender renders the same.

    - Contrast changes the HDRI's spread at the same mean (5 %); Rotation turns it
    - Colour / Gradient / Backplate change the background and not the lit product; the
      backplate is cropped to the frame, never stretched
    - Flatten ground looks the HDRI up where the maths says (1 % of pixels over 2 degrees)
      and takes shadows
    - Occlusion, Reflections and Ground size change the ground, which stays in its collection
    - with the camera below the ground it is gone, for files saved before that too
    - a world with custom nodes is not edited
    """
    work = Path(tempfile.mkdtemp(prefix="plinth-environment-test-"))
    try:
        saved = work / "environment.blend"
        result = run_blender_script(
            scripts_dir() / "probe_environment.py", extension_module(), str(saved), timeout=900
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert result.returncode == 0, f"environment probe exited {result.returncode}\n{output}"
        assert "ENVIRONMENT_PROBE_OK" in output and "Traceback" not in output, output
        for line in output.splitlines():
            if line.startswith("ENVIRONMENT_"):
                print(f"[environment] {line}")
        metrics = compat.render_compare(saved, saved, blender=blender_binary())
        compat.assert_render_match(metrics)
        print(f"[environment] stock compat MAE={metrics['mae_percent']:.4f}%")
    finally:
        shutil.rmtree(work, ignore_errors=True)

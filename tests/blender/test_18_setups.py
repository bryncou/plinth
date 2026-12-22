# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Saved setups bring back the picture, also after stock Blender saved the file."""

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


def _probe(folder: Path, *checks: str) -> None:
    script = scripts_dir() / "probe_setups.py"
    result = run_blender_script(script, extension_module(), str(folder), *checks, timeout=300)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"setups probe exited {result.returncode}\n{output}"
    for check in checks:
        assert f"SETUPS_{check.upper()}_OK" in output, output
    assert "Traceback" not in output, output


def test_setups_bring_back_the_picture() -> None:
    """Switching brings back every setting and the same pixels, whatever changed or was deleted."""
    folder = Path(tempfile.mkdtemp(prefix="plinth-setups-"))
    try:
        _probe(folder, "round_trip", "independent", "deleted", "multi_material", "list")
        _probe(folder, "another_scene", "copied_scene", "without_studio_lighting", "speed")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test_setups_survive_stock_blender() -> None:
    """Stock Blender renders the setup that shows, and saving there keeps all of them."""
    folder = Path(tempfile.mkdtemp(prefix="plinth-setups-"))
    try:
        file, stock = folder / "setups.blend", folder / "stock.blend"
        _probe(folder, "saved")
        _probe(folder, "reopened")
        compat.assert_render_match(compat.render_compare(file, file, blender=blender_binary()))
        compat.run_stock(file, "stock_open_save.py", stock, blender=blender_binary())
        stock.replace(file)
        _probe(folder, "reopened")
    finally:
        shutil.rmtree(folder, ignore_errors=True)

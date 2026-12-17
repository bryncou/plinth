# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python core: units and the no-bpy rule."""

from __future__ import annotations

import ast
import os
import subprocess
import sys

import pytest
from helpers import EXTENSION_DIR, REPO_ROOT

CORE_DIR = EXTENSION_DIR / "core"
FORBIDDEN_IN_CORE = {"bpy", "bmesh", "mathutils", "bpy_extras", "gpu", "bgl"}


def test_mm_to_m_and_back() -> None:
    from plinth.core import units

    assert units.MM_PER_M == 1000.0
    assert units.mm_to_m(0) == 0.0
    assert units.mm_to_m(1000) == 1.0
    assert units.mm_to_m(250) == pytest.approx(0.25)
    assert units.m_to_mm(1.0) == 1000.0
    assert units.m_to_mm(0.125) == pytest.approx(125.0)
    assert units.m_to_mm(units.mm_to_m(37.5)) == pytest.approx(37.5)
    assert units.mm_to_m(-5) == -0.005


def test_core_modules_do_not_import_blender_modules() -> None:
    """core/ must stay pure Python so pytest can run it without Blender."""
    offenders: list[str] = []
    core_files = sorted(CORE_DIR.glob("**/*.py"))
    assert core_files, "core/ has no Python modules"
    for path in core_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name in FORBIDDEN_IN_CORE:
                    offenders.append(f"{path.relative_to(REPO_ROOT)}:{name}")
    assert offenders == []


def test_importing_plinth_and_core_does_not_load_bpy() -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "addon")
    code = (
        "import sys, plinth; "
        "assert 'bpy' not in sys.modules, 'bpy imported by plinth package'; "
        "from plinth.core import units; "
        "assert units.mm_to_m(1000) == 1.0; "
        "assert hasattr(plinth, 'register') and hasattr(plinth, 'unregister'); "
        "print('ok')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_register_and_unregister_are_defined() -> None:
    import plinth

    assert callable(plinth.register)
    assert callable(plinth.unregister)
    source = (EXTENSION_DIR / "__init__.py").read_text(encoding="utf-8")
    assert "def register() -> None:" in source
    assert "def unregister() -> None:" in source

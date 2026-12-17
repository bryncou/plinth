# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared helpers for unit tests (no Blender required)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11 dev environments
    import tomli as tomllib

REPO_ROOT = Path(__file__).resolve().parents[2]
IMPORTER_ROOT = REPO_ROOT / "importer_service"
EXTENSION_DIR = REPO_ROOT / "addon" / "plinth"
ADDON_TEMPLATE_DIR = EXTENSION_DIR / "app_template" / "plinth_studio"
MIRROR_TEMPLATE_DIR = REPO_ROOT / "app_template" / "plinth_studio"
TOOLS_DIR = REPO_ROOT / "tools"
TESTS_BLENDER_DIR = REPO_ROOT / "tests" / "blender"


def load_toml(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def load_tool(module_name: str, filename: str) -> ModuleType:
    """Import a standalone script from tools/ or tests/blender/ by path."""
    path = TOOLS_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def run_python(script: Path, *args: str, cwd: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )

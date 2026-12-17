# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the pytest-style Plinth Blender test suite inside Blender.

Invoked by ``tests/blender/run.py`` in a child Blender that has the extension
installed in a temporary ``BLENDER_USER_RESOURCES`` directory. Each
``tests/blender/test_*.py`` module is imported and every callable ``test_*``
function is run in definition order. Plain ``assert`` failures (or any other
exception) mark the test failed; the process exits non-zero if anything failed.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EXTENSION_MODULE = "bl_ext.user_default.plinth"

# Don't leave __pycache__ inside the repository's tests/blender directory.
sys.dont_write_bytecode = True


def _parse_args() -> argparse.Namespace:
    raw = sys.argv
    argv = raw[raw.index("--") + 1 :] if "--" in raw else []
    parser = argparse.ArgumentParser(description="Plinth headless Blender suite")
    parser.add_argument("--repo-root", type=Path, required=True)
    return parser.parse_args(argv)


def _enable_extension() -> None:
    import bpy

    result = bpy.ops.preferences.addon_enable(module=EXTENSION_MODULE)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not enable {EXTENSION_MODULE}: {result}")
    if EXTENSION_MODULE not in bpy.context.preferences.addons:
        raise RuntimeError(f"{EXTENSION_MODULE} not listed in preferences.addons")


def _load_module(path: Path) -> Any:
    name = f"plinth_blender_test_{path.stem}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _collect_tests(module: Any) -> list[tuple[str, Callable[[], None]]]:
    return [
        (name, value)
        for name, value in vars(module).items()
        if name.startswith("test_") and callable(value)
    ]


def main() -> int:
    args = _parse_args()
    repo_root = args.repo_root.resolve()
    os.environ["PLINTH_REPO_ROOT"] = str(repo_root)
    os.environ["PLINTH_EXTENSION_MODULE"] = EXTENSION_MODULE
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))

    import bpy

    _enable_extension()
    print(f"[plinth-suite] Blender {bpy.app.version_string}; extension {EXTENSION_MODULE} enabled")
    print(f"[plinth-suite] repo {repo_root}")

    passed = 0
    failed = 0
    for path in sorted(HERE.glob("test_*.py")):
        try:
            module = _load_module(path)
        except Exception:
            failed += 1
            print(f"ERROR collecting {path.name}", flush=True)
            traceback.print_exc()
            continue
        tests = _collect_tests(module)
        if not tests:
            print(f"[plinth-suite] {path.name}: no tests found", file=sys.stderr)
            failed += 1
            continue
        for name, func in tests:
            started = time.monotonic()
            try:
                func()
            except Exception:
                failed += 1
                print(f"FAILED {path.stem}::{name}", flush=True)
                traceback.print_exc()
            else:
                passed += 1
                elapsed = time.monotonic() - started
                print(f"PASSED {path.stem}::{name} ({elapsed:.2f}s)", flush=True)

    print(f"[plinth-suite] {passed} passed, {failed} failed")
    if failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

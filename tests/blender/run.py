# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless Blender test harness for Plinth.

Invoked from the repository root::

    blender -b --factory-startup --python tests/blender/run.py

The parent Blender process builds the extension from ``addon/plinth`` with
``blender --command extension build``, installs the zip into a temporary
``BLENDER_USER_RESOURCES`` directory (``blender --command extension install-file``),
then launches a child Blender with those temporary user resources and runs
``tests/blender/suite.py``. The child enables the installed extension and runs
the pytest-style suite. Exit status is non-zero on any failure.

The developer's real Blender preferences, add-ons and files are never touched.
Set ``PLINTH_KEEP_TMP=1`` to keep the temporary directory for debugging.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ADDON_DIR = REPO_ROOT / "addon" / "plinth"
HERE = Path(__file__).resolve().parent
HARNESS_ENV_KEYS = (
    "BLENDER_USER_CONFIG",
    "BLENDER_USER_SCRIPTS",
    "BLENDER_USER_EXTENSIONS",
    "BLENDER_USER_DATAFILES",
)


def _log(message: str) -> None:
    print(f"[plinth-harness] {message}", flush=True)


def _run(command: list[str], env: dict[str, str] | None = None, capture: bool = False):
    _log("$ " + " ".join(command))
    return subprocess.run(
        command,
        env=env,
        check=False,
        capture_output=capture,
        text=True,
    )


def main() -> int:
    try:
        import bpy
    except ModuleNotFoundError:
        print(
            "tests/blender/run.py must be run inside Blender: "
            "blender -b --factory-startup --python tests/blender/run.py",
            file=sys.stderr,
        )
        return 2

    blender = bpy.app.binary_path
    tmp_root = Path(tempfile.mkdtemp(prefix="plinth-blender-tests-"))
    try:
        user_dir = tmp_root / "user"
        build_dir = tmp_root / "build"
        user_dir.mkdir()
        build_dir.mkdir()

        _log(f"Blender {bpy.app.version_string} at {blender}")
        _log(f"repo: {REPO_ROOT}")
        _log(f"temporary user resources: {user_dir}")

        build = _run(
            [
                blender,
                "--command",
                "extension",
                "build",
                "--source-dir",
                str(ADDON_DIR),
                "--output-dir",
                str(build_dir),
            ]
        )
        if build.returncode != 0:
            print("Failed to build the extension", file=sys.stderr)
            return build.returncode
        zips = sorted(build_dir.glob("plinth-*.zip"))
        if len(zips) != 1:
            print(f"Expected one built extension zip, found: {zips}", file=sys.stderr)
            return 1
        zip_path = zips[0]

        validate = _run([blender, "--command", "extension", "validate", str(zip_path)])
        if validate.returncode != 0:
            print("Built extension failed validation", file=sys.stderr)
            return validate.returncode

        env = os.environ.copy()
        for key in HARNESS_ENV_KEYS:
            env.pop(key, None)
        env["BLENDER_USER_RESOURCES"] = str(user_dir)

        install = _run(
            [
                blender,
                "--command",
                "extension",
                "install-file",
                "-r",
                "user_default",
                "--no-prefs",
                str(zip_path),
            ],
            env=env,
        )
        if install.returncode != 0:
            print("Failed to install the extension into the temporary user folder", file=sys.stderr)
            return install.returncode

        suite = HERE / "suite.py"
        result = _run(
            [
                blender,
                "-b",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                str(suite),
                "--",
                "--repo-root",
                str(REPO_ROOT),
            ],
            env=env,
        )
        if result.returncode != 0:
            _log(f"FAILED (Blender suite exited {result.returncode})")
            return result.returncode
        _log("OK")
        return 0
    finally:
        if os.environ.get("PLINTH_KEEP_TMP"):
            _log(f"kept temporary directory {tmp_root}")
        else:
            shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

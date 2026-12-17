#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build and validate the Plinth Blender extension package into dist/.

Uses Blender's own CLI (``blender --command extension build/validate``) with the
pinned Blender build from tools/fetch_blender.py, unless ``--blender`` or
``PLINTH_BLENDER`` points at a specific executable.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11 dev environments
    import tomli as tomllib  # type: ignore[no-redef]

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = REPO_ROOT / "addon" / "plinth" / "blender_manifest.toml"


def find_blender(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    from_env = os.environ.get("PLINTH_BLENDER")
    if from_env:
        return from_env
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "fetch_blender.py")],
        check=True,
        capture_output=True,
        text=True,
    )
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise SystemExit("tools/fetch_blender.py did not print a Blender executable path")
    return lines[-1]


def package_name() -> str:
    manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    return f"{manifest['id']}-{manifest['version']}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blender", default=None, help="path to the Blender executable")
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / "dist")
    parser.add_argument("--no-validate", action="store_true")
    args = parser.parse_args(argv)

    blender = find_blender(args.blender)
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    zip_path = output_dir / f"{package_name()}.zip"

    build = subprocess.run(
        [
            blender,
            "--command",
            "extension",
            "build",
            "--source-dir",
            str(REPO_ROOT / "addon" / "plinth"),
            "--output-filepath",
            str(zip_path),
        ]
    )
    if build.returncode != 0:
        return build.returncode
    if not zip_path.exists():
        print(f"package_extension: expected {zip_path} to be created", file=sys.stderr)
        return 1
    print(f"Built {zip_path}")

    if not args.no_validate:
        validate = subprocess.run([blender, "--command", "extension", "validate", str(zip_path)])
        if validate.returncode != 0:
            return validate.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

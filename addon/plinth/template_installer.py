# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Install and version-update the Plinth Studio app template shipped inside the add-on.

Blender extensions cannot contain app templates, so the canonical template lives inside the
extension at ``plinth/app_template/plinth_studio/`` and is copied into the user's
``scripts/startup/bl_app_templates_user/plinth_studio/`` folder. Installation is idempotent and
only overwrites when the bundled ``VERSION`` is newer (or the installed copy is incomplete).
"""

from __future__ import annotations

import shutil
from pathlib import Path

from .core import studio as studio_core

TEMPLATE_SOURCE_DIR = Path(__file__).resolve().parent / "app_template" / "plinth_studio"
TEMPLATE_REQUIRED_FILES = ("__init__.py", "startup.blend", "VERSION")


def _template_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    )


def bundled_version() -> str:
    """Read the template version bundled with this add-on."""
    version_file = TEMPLATE_SOURCE_DIR / "VERSION"
    try:
        text = version_file.read_text(encoding="utf-8").strip()
    except OSError:
        return studio_core.TEMPLATE_VERSION
    return text or studio_core.TEMPLATE_VERSION


def installed_version(directory: Path) -> str | None:
    """Read the version marker from an installed template copy."""
    try:
        text = (directory / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None


def user_templates_dir() -> Path:
    """Return the user's ``bl_app_templates_user`` directory."""
    import bpy

    path = bpy.utils.user_resource(
        "SCRIPTS", path="startup/bl_app_templates_user", create=True
    )
    if not path:
        raise RuntimeError("could not resolve the user app templates folder")
    return Path(path)


def installed_template_dir() -> Path:
    return user_templates_dir() / studio_core.TEMPLATE_ID


def ensure_template_installed(source_dir: Path | None = None) -> str:
    """Install/update the template and return its status (installed/updated/unchanged/failed)."""
    source = (source_dir or TEMPLATE_SOURCE_DIR).resolve()
    if not source.is_dir():
        return "failed"
    try:
        destination = installed_template_dir()
    except Exception:  # noqa: BLE001 - no user scripts folder (e.g. restricted environment)
        return "failed"
    bundled = bundled_version()
    current = installed_version(destination)
    present = all((destination / name).is_file() for name in TEMPLATE_REQUIRED_FILES)
    if not studio_core.should_update_template(
        current, bundled, required_files_present=present
    ):
        _refresh_script_paths()
        return "unchanged"
    existed = destination.exists()
    try:
        if existed:
            shutil.rmtree(destination)
        destination.mkdir(parents=True, exist_ok=True)
        for source_file in _template_files(source):
            relative = source_file.relative_to(source)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_file, target)
    except OSError:
        return "failed"
    _refresh_script_paths()
    return "updated" if existed else "installed"


def _refresh_script_paths() -> None:
    """Make Blender discover a newly installed user template immediately."""
    import bpy

    try:
        bpy.utils.refresh_script_paths()
    except Exception:  # noqa: BLE001
        pass
    # bl_app_template_utils imports ``bl_app_templates_user.<id>`` as a package, so the
    # user scripts startup folder must be importable in this session.
    try:
        import os
        import sys

        scripts_dir = bpy.utils.user_resource("SCRIPTS", create=False)
        if scripts_dir:
            startup_dir = os.path.join(scripts_dir, "startup")
            if os.path.isdir(startup_dir) and startup_dir not in sys.path:
                sys.path.insert(0, startup_dir)
    except Exception:  # noqa: BLE001
        pass


def template_is_installed() -> bool:
    """Whether a complete installed copy exists."""
    try:
        destination = installed_template_dir()
    except Exception:  # noqa: BLE001
        return False
    return all((destination / name).is_file() for name in TEMPLATE_REQUIRED_FILES)

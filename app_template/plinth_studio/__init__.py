# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth Studio application template.

This thin template entry point activates the Studio shell implemented by the Plinth add-on
(``plinth.ui.studio_shell``). The add-on installs this template into the user's
``bl_app_templates_user`` folder and keeps the bundled ``VERSION`` file in sync; extensions
cannot ship app templates themselves. ``app_template/plinth_studio/`` is a development mirror
kept in sync by ``tools/make_startup.py``.
"""

from __future__ import annotations

TEMPLATE_VERSION = "1.0.1"

_STUDIO_MODULE = None
MISSING_ADDON_MESSAGE = "Plinth Studio needs the Plinth extension enabled"


def _plinth_enabled() -> bool:
    """Return whether the Plinth add-on is enabled for this Blender session."""
    try:
        import bpy

        for name in bpy.context.preferences.addons.keys():
            if name == "plinth" or name.endswith(".plinth"):
                return True
    except Exception:  # noqa: BLE001 - context is restricted while an app template loads
        pass
    try:
        import addon_utils

        for name in _candidate_modules():
            try:
                if addon_utils.check(name)[1]:
                    return True
            except Exception:  # noqa: BLE001 - try the next candidate
                continue
    except Exception:  # noqa: BLE001
        pass
    return False


def _candidate_modules() -> list[str]:
    import sys

    names: list[str] = []
    try:
        import bpy

        for name in bpy.context.preferences.addons.keys():
            if name == "plinth" or name.endswith(".plinth"):
                names.append(name)
    except Exception:  # noqa: BLE001 - context is restricted while an app template loads
        pass
    for name in list(sys.modules):
        if name == "plinth" or name.endswith(".plinth"):
            if name not in names:
                names.append(name)
    if "bl_ext.user_default.plinth" not in names:
        names.append("bl_ext.user_default.plinth")
    if "plinth" not in names:
        names.append("plinth")
    return names


def _find_studio_module():
    import importlib

    for name in _candidate_modules():
        try:
            module = importlib.import_module(f"{name}.ui.studio_shell")
        except Exception:  # noqa: BLE001 - try the next candidate
            continue
        if hasattr(module, "register_template_ui"):
            return module
    return None


def _ensure_cycles_enabled() -> None:
    """Enable the bundled Cycles add-on before stock UI classes are replaced.

    Cycles registers header menu items on ``bpy.types.VIEW3D_HT_header`` when it is enabled;
    enabling it while Studio has that stock class unregistered would fail, so do it first.
    """
    try:
        import addon_utils

        if not addon_utils.check("cycles")[1]:
            addon_utils.enable("cycles", default_set=False)
    except Exception:  # noqa: BLE001 - Cycles stays optional for shell-only checks
        pass


def register() -> None:
    """Called by Blender when the template loads."""
    global _STUDIO_MODULE
    if not _plinth_enabled():
        print(MISSING_ADDON_MESSAGE, flush=True)
        return
    _ensure_cycles_enabled()
    module = _find_studio_module()
    if module is None:
        print(MISSING_ADDON_MESSAGE, flush=True)
        return
    _STUDIO_MODULE = module
    module.register_template_ui()


def unregister() -> None:
    """Called by Blender when the template unloads."""
    global _STUDIO_MODULE
    module = _STUDIO_MODULE
    _STUDIO_MODULE = None
    if module is not None and hasattr(module, "unregister_template_ui"):
        module.unregister_template_ui()

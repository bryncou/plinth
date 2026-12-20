# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth: product visualisation on Blender + Cycles.

The package root deliberately imports its submodules lazily so that pure-Python
modules (``plinth.core``) can be imported and unit-tested without Blender's ``bpy``.
"""

from __future__ import annotations

_MODULES = ("ui",)


def __getattr__(name: str):
    """Expose the glTF importer user extension to Blender's bundled importer."""
    if name == "glTF2ImportUserExtension":
        from .importers.gltf_extension import glTF2ImportUserExtension

        return glTF2ImportUserExtension
    raise AttributeError(name)


def register() -> None:
    """Register the extension. Safe to call more than once."""
    import importlib

    for name in _MODULES:
        importlib.import_module(f"{__name__}.{name}").register()
    # Extensions cannot ship app templates, so the add-on installs/updates the Studio template
    # into the user's bl_app_templates_user folder on enable (idempotent).
    from . import template_installer

    template_installer.ensure_template_installed()


def unregister() -> None:
    """Unregister the extension. Safe to call when not registered."""
    import importlib

    for name in reversed(_MODULES):
        importlib.import_module(f"{__name__}.{name}").unregister()

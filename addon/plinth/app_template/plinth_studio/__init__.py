# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth Studio application template.

Canonical source. Extensions cannot contain app templates (the manifest type is
add-on or theme only), so the template ships inside the extension here and
Stage 01 installs it into the user's ``bl_app_templates_user`` directory.
``app_template/plinth_studio/`` is a development mirror kept in sync by
``tools/make_startup.py``.
"""

from __future__ import annotations


def register() -> None:
    """Called by Blender when the template is loaded (Stage 01 fills this in)."""


def unregister() -> None:
    """Called by Blender when the template is unloaded (Stage 01 fills this in)."""

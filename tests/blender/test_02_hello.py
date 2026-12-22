# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Placeholder operator and N-panel: registration, undoability, headless run."""

from __future__ import annotations

import bpy


def test_hello_operator_runs_headless() -> None:
    assert hasattr(bpy.ops.plinth, "hello")
    result = bpy.ops.plinth.hello()
    assert result == {"FINISHED"}, f"plinth.hello returned {result}"


def test_hello_operator_is_undoable_and_registered() -> None:
    operator = bpy.types.PLINTH_OT_hello
    assert operator.bl_idname == "plinth.hello"
    assert operator.bl_label == "Hello Plinth"
    assert "UNDO" in operator.bl_options
    assert "REGISTER" in operator.bl_options
    rna = bpy.ops.plinth.hello.get_rna_type()
    assert rna.identifier == "PLINTH_OT_hello"


def test_placeholder_n_panel_is_removed() -> None:
    """Stage 01b Step A: PLINTH_PT_hello (the "Plinth" sidebar tab) is gone."""
    assert not hasattr(bpy.types, "PLINTH_PT_hello")
    assert "PLINTH_PT_hello" not in dir(bpy.types)

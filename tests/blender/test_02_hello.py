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


def test_hello_panel_is_an_n_panel_in_plinth_category() -> None:
    panel = bpy.types.PLINTH_PT_hello
    assert issubclass(panel, bpy.types.Panel)
    assert panel.bl_idname == "PLINTH_PT_hello"
    assert panel.bl_space_type == "VIEW_3D"
    assert panel.bl_region_type == "UI"
    assert panel.bl_category == "Plinth"
    assert "Plinth" in panel.bl_label
    assert callable(panel.draw)

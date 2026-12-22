# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene tab Rounded edges panel (layout spec §2.4, §5.5; Stage 05b req. 6).

Prototype drop-in panel for the Plinth addition to the Scene tab (Blender's
Object context, `bl_context = "object"`, unpinned to the active part):

* ``PLINTH_PT_rounded_edges`` — "Rounded edges" header toggle, Radius (mm),
  Quality (Draft 4 / Standard 8 / High 16 samples), the "Minimum edge angle:
  not available" Blender-limit note, and a count of the selected parts the
  values apply to.

Placeholder values live on ``scene.plinth_staging_rounded_edges``
(``PLINTH_PG_staging_rounded_edges``).  The real wiring is per part:
``object.plinth_round_mm`` (plus the metres value Cycles reads through an
Attribute node, type Object) feeding a named, idempotent ``Plinth Rounded
Edges`` Bevel node per material.  The README lists every target.  No drivers,
no mesh edits, no colour literals used as styling, built-in icons only.
"""

from __future__ import annotations

from typing import Any

import bpy

QUALITY_DRAFT = "DRAFT"
QUALITY_STANDARD = "STANDARD"
QUALITY_HIGH = "HIGH"

# Stage 05b / Stage 07 §3: Quality sets the Bevel node's samples.
QUALITY_SAMPLES = {
    QUALITY_DRAFT: 4,
    QUALITY_STANDARD: 8,
    QUALITY_HIGH: 16,
}

_QUALITY_ITEMS = (
    (QUALITY_DRAFT, "Draft", "Draft: 4 Bevel samples (fastest)"),
    (QUALITY_STANDARD, "Standard", "Standard: 8 Bevel samples"),
    (QUALITY_HIGH, "High", "High: 16 Bevel samples (cleanest, slowest)"),
)


class PLINTH_PG_staging_rounded_edges(bpy.types.PropertyGroup):
    """Placeholder values for the Rounded edges panel (real wiring in the README)."""

    plinth_use_rounded_edges: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Rounded edges",
        description=(
            "Round the edges of every selected part with a shader Bevel "
            "(Cycles only; the mesh is never changed)"
        ),
        default=False,
    )
    plinth_radius_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Radius (mm)",
        description=(
            "Shader bevel radius in millimetres (slider range 0.1–5 mm; "
            "stored per part as object custom property plinth_round_mm)"
        ),
        default=1.0,
        min=0.0,
        max=100.0,
        soft_min=0.1,
        soft_max=5.0,
        precision=2,
    )
    plinth_quality: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Quality",
        description="Bevel shader sample count: Draft 4, Standard 8, High 16",
        items=_QUALITY_ITEMS,
        default=QUALITY_STANDARD,
    )


class PLINTH_PT_rounded_edges(bpy.types.Panel):
    """Rounded edges: header toggle, Radius (mm), Quality and the edge-angle note."""

    bl_idname = "PLINTH_PT_rounded_edges"
    bl_label = "Rounded edges"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "object"

    def draw_header(self, context: Any) -> None:
        props = context.scene.plinth_staging_rounded_edges
        self.layout.prop(props, "plinth_use_rounded_edges", text="")

    def draw(self, context: Any) -> None:
        layout = self.layout
        props = context.scene.plinth_staging_rounded_edges
        selected_parts = [obj for obj in context.selected_objects if obj.type == "MESH"]

        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = True
        active = col.column(align=True)
        active.active = props.plinth_use_rounded_edges
        active.prop(props, "plinth_radius_mm", slider=True)

        # Quality as Blender's own expanded enum toggle row (Draft | Standard | High).
        quality_row = layout.row(align=True)
        quality_row.active = props.plinth_use_rounded_edges
        quality_row.label(text="Quality")
        quality_row.prop(props, "plinth_quality", expand=True)

        # Spec §5.5: Bevel has no minimum edge angle; show it as not available.
        limit_row = layout.row()
        limit_row.active = False
        limit_row.label(text="Minimum edge angle: not available", icon="INFO")

        # Stage 05b: the values act on every selected part.
        info_row = layout.row()
        if selected_parts:
            count = len(selected_parts)
            text = "Applies to the 1 selected part" if count == 1 else f"Applies to the {count} selected parts"
            info_row.label(text=text, icon="INFO")
        else:
            info_row.label(text="Select one or more parts", icon="INFO")


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_staging_rounded_edges,
    PLINTH_PT_rounded_edges,
)


def register() -> None:
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_staging_rounded_edges = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_staging_rounded_edges
    )


def unregister() -> None:
    if hasattr(bpy.types.Scene, "plinth_staging_rounded_edges"):
        del bpy.types.Scene.plinth_staging_rounded_edges  # type: ignore[attr-defined]
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)

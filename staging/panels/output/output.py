# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Staging prototype: Output panel for the Image tab (Stage 06 §5, layout spec §5.4).

Not imported by the add-on. Bind it to ``scene.plinth_staging_output``; every property
below is a placeholder whose real drop-in target is listed in ``README.md``.
"""

from __future__ import annotations

from typing import Any

import bpy

_FORMAT_ITEMS = (
    ("PNG", "PNG", "PNG image with optional alpha"),
    ("JPEG", "JPEG", "JPEG image"),
    ("EXR_MULTILAYER", "OpenEXR Multilayer", "Multilayer EXR with render passes"),
)

_DEPTH_ITEMS = (
    ("8", "8-bit", "8 bits per channel (PNG)"),
    ("16", "16-bit", "16 bits per channel (PNG) or half float (EXR multilayer)"),
    ("32", "32-bit", "32-bit float (EXR multilayer)"),
)

_QUALITY_ITEMS = (
    ("DRAFT", "Draft", "Fast preview quality"),
    ("FINAL", "Final", "Final quality"),
    ("PRINT", "Print", "High-quality print quality"),
    ("CUSTOM", "Custom", "Custom samples and bounces"),
)

_JOB_STATUS_ITEMS = (
    ("QUEUED", "Queued", "Waiting to render"),
    ("RUNNING", "Running", "Rendering now"),
    ("DONE", "Done", "Finished"),
    ("CANCELLED", "Cancelled", "Cancelled by the user"),
    ("FAILED", "Failed", "Finished with an error"),
)

_STATUS_ICONS = {
    "QUEUED": "SORTTIME",
    "RUNNING": "PLAY",
    "DONE": "CHECKMARK",
    "CANCELLED": "CANCEL",
    "FAILED": "ERROR",
}


class PLINTH_PG_staging_queue_cell(bpy.types.PropertyGroup):
    """One cell of the Shots × Variants queue checklist."""

    plinth_variant_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Variant",
        default="",
    )
    plinth_selected: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Selected",
        description="Include this Shot × Variant combination when adding to the queue",
        default=True,
    )


class PLINTH_PG_staging_queue_row(bpy.types.PropertyGroup):
    """One Shot row of the queue checklist (cells are the Variants)."""

    plinth_shot_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Shot",
        default="",
    )
    plinth_cells: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        name="Variants",
        type=PLINTH_PG_staging_queue_cell,
    )


class PLINTH_PG_staging_queue_job(bpy.types.PropertyGroup):
    """One render queue job: Shot × Variant with progress, ETA and status."""

    plinth_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Job",
        default="Job",
    )
    plinth_status: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Status",
        items=_JOB_STATUS_ITEMS,
        default="QUEUED",
    )
    plinth_progress: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Progress",
        description="Progress percentage (0–100%)",
        subtype="PERCENTAGE",
        min=0,
        max=100,
        default=0,
    )
    plinth_eta: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="ETA",
        description="Estimated time remaining, e.g. 0:42",
        default="—",
    )


class PLINTH_PG_staging_output(bpy.types.PropertyGroup):
    """Scene-level placeholder for the Output prototype (``scene.plinth_staging_output``)."""

    # Sub-section open states (UI state; the real drop-in keeps these on WindowManager).
    plinth_open_format: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Format Open",
        default=True,
        options={"SKIP_SAVE"},
    )
    plinth_open_passes: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Passes Open",
        default=True,
        options={"SKIP_SAVE"},
    )
    plinth_open_sampling: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Sampling Open",
        default=True,
        options={"SKIP_SAVE"},
    )
    plinth_open_file: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="File Open",
        default=True,
        options={"SKIP_SAVE"},
    )
    plinth_open_queue: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Queue Open",
        default=True,
        options={"SKIP_SAVE"},
    )
    plinth_open_region: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Region Render Open",
        default=True,
        options={"SKIP_SAVE"},
    )

    # Format (Stage 06 §5).
    plinth_format: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Format",
        description="Output file format (render.image_settings.file_format)",
        items=_FORMAT_ITEMS,
        default="PNG",
    )
    plinth_color_depth: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Colour Depth",
        description="Bits per channel (render.image_settings.color_depth)",
        items=_DEPTH_ITEMS,
        default="8",
    )
    plinth_jpeg_quality: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Quality",
        description="JPEG quality percentage (render.image_settings.quality)",
        subtype="PERCENTAGE",
        min=0,
        max=100,
        soft_min=0,
        soft_max=100,
        default=90,
    )
    plinth_transparent: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Transparent",
        description=(
            "Transparent film and alpha channel (render.film_transparent + "
            "image_settings.color_mode = 'RGBA')"
        ),
        default=False,
    )

    # Passes (Stage 06 §5; Stage 05 light groups).
    plinth_pass_beauty: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Beauty",
        description="Beauty (Combined) pass (view_layer.use_pass_combined)",
        default=True,
    )
    plinth_pass_alpha: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Alpha",
        description="Alpha channel in Beauty/RGBA (image_settings.color_mode = 'RGBA')",
        default=True,
    )
    plinth_pass_depth: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Depth",
        description="Depth (Z) pass (view_layer.use_pass_z)",
        default=False,
    )
    plinth_pass_normal: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Normal",
        description="Normal pass (view_layer.use_pass_normal)",
        default=False,
    )
    plinth_pass_cryptomatte_object: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Cryptomatte Object",
        description="Cryptomatte object pass (view_layer.use_pass_cryptomatte_object)",
        default=False,
    )
    plinth_pass_cryptomatte_material: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Cryptomatte Material",
        description="Cryptomatte material pass (view_layer.use_pass_cryptomatte_material)",
        default=False,
    )
    plinth_pass_light_groups: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Light Groups",
        description="Stage 05 light groups included in multilayer EXR (view_layer.lightgroups)",
        default=True,
    )

    # Sampling and quality presets (Stage 06 §5).
    plinth_quality_preset: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Preset",
        description="Draft / Final / Print quality preset (adapt scripts/presets/cycles/*)",
        items=_QUALITY_ITEMS,
        default="FINAL",
    )
    plinth_samples: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Samples",
        description="Maximum render samples (scene.cycles.samples)",
        min=1,
        max=16777216,
        soft_min=1,
        soft_max=1024,
        default=128,
    )
    plinth_time_limit: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Time Limit",
        description="Per-frame time limit in seconds; 0 disables it (scene.cycles.time_limit)",
        unit="TIME_ABSOLUTE",
        min=0.0,
        max=86400.0,
        soft_min=0.0,
        soft_max=300.0,
        default=0.0,
    )
    plinth_use_denoise: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Denoise",
        description="Render denoising (scene.cycles.use_denoising)",
        default=True,
    )

    # File naming and folder (Stage 06 §5).
    plinth_filename_template: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="File Name",
        description=(
            "File naming template with safe-filename sanitising. Tokens: {project}, {shot}, "
            "{variant}, {w}, {h}, {ext}"
        ),
        default="{project}_{shot}_{variant}_{w}x{h}.{ext}",
    )
    plinth_output_dir: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Folder",
        description="Output folder for queue renders (scene.render.filepath directory)",
        subtype="DIR_PATH",
        default="renders/",
    )

    # Region render (Stage 06 §5, layout spec §5.4).
    plinth_region_enabled: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Region Render",
        description="Render only a camera border (scene.render.use_border / view3d.render_border)",
        default=False,
    )
    plinth_region_crop: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Crop to Region",
        description="Crop the test render to the region (scene.render.use_crop_to_border)",
        default=False,
    )
    plinth_region_use_in_queue: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Use in Queue",
        description="Queue jobs ignore the region unless this is ticked",
        default=False,
    )
    plinth_region_left: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Left",
        description="Region left edge in pixels (readout from border_min_x × resolution)",
        min=0,
        max=65536,
        default=640,
    )
    plinth_region_top: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Top",
        description="Region top edge in pixels (readout from border_max_y × resolution)",
        min=0,
        max=65536,
        default=360,
    )
    plinth_region_width: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Width",
        description="Region width in pixels",
        min=0,
        max=65536,
        default=640,
    )
    plinth_region_height: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Height",
        description="Region height in pixels",
        min=0,
        max=65536,
        default=360,
    )

    # Queue checklist and jobs (Stage 06 §5).
    plinth_matrix: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        name="Queue Selection",
        type=PLINTH_PG_staging_queue_row,
    )
    plinth_jobs: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        name="Jobs",
        type=PLINTH_PG_staging_queue_job,
    )
    plinth_active_job_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Job",
        default=0,
        min=0,
    )


class PLINTH_UL_render_queue(bpy.types.UIList):
    """Queue job rows: status icon, job name, progress percentage and ETA."""

    def draw_item(
        self,
        context: Any,
        layout: Any,
        data: Any,
        item: Any,
        icon: int,
        active_data: Any,
        active_propname: str,
        index: int,
    ) -> None:
        row = layout.row(align=True)
        row.label(icon=_STATUS_ICONS.get(item.plinth_status, "RENDER_STILL"))
        shot_name, separator, variant_name = item.plinth_name.partition(" · ")
        row.label(text=shot_name)
        if separator:
            sub = row.row()
            sub.alignment = "RIGHT"
            sub.label(text=variant_name)


class PLINTH_OT_staging_output_add_to_queue(bpy.types.Operator):
    """Add the ticked Shots × Variants combinations to the render queue (staging placeholder)"""

    bl_idname = "plinth.staging_output_add_to_queue"
    bl_label = "Add to Queue"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_output
        added = 0
        for row in group.plinth_matrix:
            for cell in row.plinth_cells:
                if not cell.plinth_selected:
                    continue
                job = group.plinth_jobs.add()
                job.plinth_name = f"{row.plinth_shot_name} \u00b7 {cell.plinth_variant_name}"
                job.plinth_status = "QUEUED"
                job.plinth_progress = 0
                job.plinth_eta = "\u2014"
                added += 1
        group.plinth_active_job_index = max(0, len(group.plinth_jobs) - 1)
        self.report({"INFO"}, f"Staging placeholder: added {added} job(s) to the queue")
        return {"FINISHED"}


class PLINTH_OT_staging_output_render_now(bpy.types.Operator):
    """Render the active Shot now in-process with a progress bar (staging placeholder)"""

    bl_idname = "plinth.staging_output_render_now"
    bl_label = "Render Now"

    def execute(self, context: Any) -> set[str]:
        self.report(
            {"INFO"},
            "Staging placeholder: quick in-process render with a progress bar (Stage 06)",
        )
        return {"FINISHED"}


class PLINTH_OT_staging_output_queue_move(bpy.types.Operator):
    """Move the active queue job up or down (staging placeholder)"""

    bl_idname = "plinth.staging_output_queue_move"
    bl_label = "Move Job"
    bl_options = {"REGISTER", "UNDO"}

    direction: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Direction",
        items=(("UP", "Up", ""), ("DOWN", "Down", "")),
        default="UP",
    )

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_output
        count = len(group.plinth_jobs)
        index = group.plinth_active_job_index
        target = index - 1 if self.direction == "UP" else index + 1
        if not (0 <= index < count and 0 <= target < count):
            return {"CANCELLED"}
        group.plinth_jobs.move(index, target)
        group.plinth_active_job_index = target
        return {"FINISHED"}


class PLINTH_OT_staging_output_queue_cancel(bpy.types.Operator):
    """Cancel the active queue job (staging placeholder)"""

    bl_idname = "plinth.staging_output_queue_cancel"
    bl_label = "Cancel Job"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_output
        jobs = group.plinth_jobs
        if not jobs:
            return {"CANCELLED"}
        index = min(max(group.plinth_active_job_index, 0), len(jobs) - 1)
        job = jobs[index]
        if job.plinth_status in {"QUEUED", "RUNNING"}:
            job.plinth_status = "CANCELLED"
            job.plinth_progress = 0
            job.plinth_eta = "\u2014"
        if index >= len(jobs) - 1 and index > 0:
            group.plinth_active_job_index = index - 1
        return {"FINISHED"}


class PLINTH_OT_staging_output_draw_region(bpy.types.Operator):
    """Draw the region render box in the camera view (staging placeholder)"""

    bl_idname = "plinth.staging_output_draw_region"
    bl_label = "Draw Region"

    def execute(self, context: Any) -> set[str]:
        self.report({"INFO"}, "Staging placeholder: runs view3d.render_border")
        return {"FINISHED"}


class PLINTH_OT_staging_output_render_region(bpy.types.Operator):
    """Render the region with the current Output preset (staging placeholder)"""

    bl_idname = "plinth.staging_output_render_region"
    bl_label = "Render Region"

    def execute(self, context: Any) -> set[str]:
        self.report(
            {"INFO"},
            "Staging placeholder: renders the border only (render.use_border + use_crop_to_border)",
        )
        return {"FINISHED"}


class PLINTH_PT_output(bpy.types.Panel):
    """Image tab: Output settings, Region Render and the Render Queue."""

    bl_idname = "PLINTH_PT_output"
    bl_label = "Output"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    # Staging prototype: keep the panel at the top of the Image tab for the screenshot.
    bl_order = -10

    @staticmethod
    def _section(layout: Any, group: Any, open_prop: str, label: str) -> Any:
        header, panel = layout.panel_prop(group, open_prop)
        header.label(text=label)
        if panel is not None:
            panel.use_property_split = True
            panel.use_property_decorate = False
        return panel

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        group = context.scene.plinth_staging_output

        panel = self._section(layout, group, "plinth_open_format", "Format")
        if panel is not None:
            panel.prop(group, "plinth_format")
            if group.plinth_format == "JPEG":
                panel.prop(group, "plinth_jpeg_quality", slider=True)
            else:
                panel.prop(group, "plinth_color_depth")
                panel.prop(group, "plinth_transparent")

        panel = self._section(layout, group, "plinth_open_passes", "Passes")
        if panel is not None:
            panel.use_property_split = False
            grid = panel.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
            grid.prop(group, "plinth_pass_beauty")
            grid.prop(group, "plinth_pass_alpha")
            grid.prop(group, "plinth_pass_depth")
            grid.prop(group, "plinth_pass_normal")
            grid.prop(group, "plinth_pass_cryptomatte_object", text="Crypto Obj.")
            grid.prop(group, "plinth_pass_cryptomatte_material", text="Crypto Mat.")
            grid.prop(group, "plinth_pass_light_groups")

        panel = self._section(layout, group, "plinth_open_sampling", "Sampling")
        if panel is not None:
            panel.prop(group, "plinth_quality_preset", text="Preset")
            row = panel.row(align=True)
            row.prop(group, "plinth_samples")
            row.prop(group, "plinth_time_limit", text="Time")
            panel.prop(group, "plinth_use_denoise")

        # File naming and destination: drawn directly (no sub-panel header) to fit the
        # default Properties height in the staging screenshot.
        layout.prop(group, "plinth_filename_template", text="File Name")
        layout.prop(group, "plinth_output_dir", text="Folder")

        header, panel = layout.panel_prop(group, "plinth_open_region")
        header.prop(group, "plinth_region_enabled", text="Region Render")
        if panel is not None:
            panel.use_property_split = True
            panel.use_property_decorate = False
            row = panel.row(align=True)
            row.prop(group, "plinth_region_crop", text="Crop")
            row.prop(group, "plinth_region_use_in_queue", text="Queue")
            box = panel.box()
            box.use_property_split = False
            box.label(
                text=(
                    f"X {group.plinth_region_left}  Y {group.plinth_region_top}  "
                    f"W {group.plinth_region_width}  H {group.plinth_region_height} px"
                )
            )
            row = panel.row(align=True)
            row.operator(
                PLINTH_OT_staging_output_draw_region.bl_idname,
                text="Draw Region",
                icon="BORDERMOVE",
            )
            row.operator(
                PLINTH_OT_staging_output_render_region.bl_idname,
                text="Render Region",
                icon="RENDER_STILL",
            )

        panel = self._section(layout, group, "plinth_open_queue", "Render Queue")
        if panel is not None:
            panel.use_property_split = False
            rows = group.plinth_matrix
            if rows and rows[0].plinth_cells:
                columns = len(rows[0].plinth_cells) + 1
                grid = panel.grid_flow(
                    row_major=True, columns=columns, even_columns=False, align=True
                )
                grid.label(text="Shot")
                # Variant column headers wrap onto two lines at " / " so full colourway
                # names ("Black / Sand") fit the narrow Properties width.
                headers: list[tuple[str, str]] = []
                for cell in rows[0].plinth_cells:
                    name = cell.plinth_variant_name
                    if " / " in name:
                        head, tail = name.split(" / ", 1)
                        headers.append((f"{head} /", tail))
                    else:
                        headers.append((name, ""))
                for first, _second in headers:
                    grid.label(text=first)
                grid.label(text="")
                for _first, second in headers:
                    grid.label(text=second)
                for matrix_row in rows:
                    grid.label(text=matrix_row.plinth_shot_name)
                    for cell in matrix_row.plinth_cells:
                        grid.prop(cell, "plinth_selected", text="")
            row = panel.row(align=True)
            row.operator(
                PLINTH_OT_staging_output_add_to_queue.bl_idname, text="Add to Queue", icon="ADD"
            )
            row.operator(
                PLINTH_OT_staging_output_render_now.bl_idname, text="Render Now", icon="RENDER_STILL"
            )
            row = panel.row()
            row.template_list(
                "PLINTH_UL_render_queue",
                "",
                group,
                "plinth_jobs",
                group,
                "plinth_active_job_index",
                rows=2,
            )
            col = row.column(align=True)
            move_up = col.operator(
                PLINTH_OT_staging_output_queue_move.bl_idname, text="", icon="TRIA_UP"
            )
            move_up.direction = "UP"
            move_down = col.operator(
                PLINTH_OT_staging_output_queue_move.bl_idname, text="", icon="TRIA_DOWN"
            )
            move_down.direction = "DOWN"
            col.operator(PLINTH_OT_staging_output_queue_cancel.bl_idname, text="", icon="X")
            jobs = group.plinth_jobs
            if jobs:
                index = min(max(group.plinth_active_job_index, 0), len(jobs) - 1)
                job = jobs[index]
                panel.progress(
                    factor=job.plinth_progress / 100.0,
                    type="BAR",
                    text=f"{job.plinth_progress}% \u00b7 ETA {job.plinth_eta}",
                )


_staging_classes: tuple[type[Any], ...] = (
    PLINTH_PG_staging_queue_cell,
    PLINTH_PG_staging_queue_row,
    PLINTH_PG_staging_queue_job,
    PLINTH_PG_staging_output,
    PLINTH_UL_render_queue,
    PLINTH_OT_staging_output_add_to_queue,
    PLINTH_OT_staging_output_render_now,
    PLINTH_OT_staging_output_queue_move,
    PLINTH_OT_staging_output_queue_cancel,
    PLINTH_OT_staging_output_draw_region,
    PLINTH_OT_staging_output_render_region,
    PLINTH_PT_output,
)


def register() -> None:
    """Register the staging Output panel and its placeholder Scene property (idempotent)."""
    for cls in _staging_classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, "plinth_staging_output"):
        bpy.types.Scene.plinth_staging_output = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_staging_output,
        )


def unregister() -> None:
    """Unregister the staging Output panel and detach its Scene property (idempotent)."""
    if hasattr(bpy.types.Scene, "plinth_staging_output"):
        try:
            del bpy.types.Scene.plinth_staging_output  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_staging_classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

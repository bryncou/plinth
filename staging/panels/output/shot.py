# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the staging Output panel (GUI Blender, factory startup).

Run with::

    /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
        --python staging/panels/output/shot.py

Saves ``screenshot.png`` (Output settings and Region Render) and ``screenshot_queue.png``
(the Render Queue section expanded, with the other sections collapsed).
"""

from __future__ import annotations

import pathlib
import sys
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import render_shot  # noqa: E402


def configure(scene: Any, _module: Any) -> None:
    """Fill the placeholder Output settings, queue checklist and example jobs."""
    group = scene.plinth_staging_output
    group.plinth_format = "PNG"
    group.plinth_color_depth = "16"
    group.plinth_jpeg_quality = 90
    group.plinth_transparent = True
    group.plinth_pass_beauty = True
    group.plinth_pass_alpha = True
    group.plinth_pass_depth = True
    group.plinth_pass_normal = True
    group.plinth_pass_cryptomatte_object = True
    group.plinth_pass_cryptomatte_material = True
    group.plinth_pass_light_groups = True
    group.plinth_quality_preset = "FINAL"
    group.plinth_samples = 128
    group.plinth_time_limit = 0.0
    group.plinth_use_denoise = True
    group.plinth_filename_template = "{project}_{shot}_{variant}_{w}x{h}.{ext}"
    group.plinth_output_dir = "renders/"
    group.plinth_region_enabled = True
    group.plinth_region_crop = True
    group.plinth_region_use_in_queue = False
    group.plinth_region_left = 640
    group.plinth_region_top = 360
    group.plinth_region_width = 640
    group.plinth_region_height = 360

    group.plinth_matrix.clear()
    for shot_name in ("Shot 1", "Detail", "Hero"):
        row = group.plinth_matrix.add()
        row.plinth_shot_name = shot_name
        for variant_name in ("Black / Sand", "Sage / Orange", "Black / Grey"):
            cell = row.plinth_cells.add()
            cell.plinth_variant_name = variant_name
            cell.plinth_selected = True

    group.plinth_jobs.clear()
    for name, status, progress, eta in (
        ("Shot 1 \u00b7 Black / Sand", "DONE", 100, "0:00"),
        ("Detail \u00b7 Sage / Orange", "RUNNING", 42, "0:35"),
        ("Hero \u00b7 Black / Grey", "QUEUED", 0, "\u2014"),
    ):
        job = group.plinth_jobs.add()
        job.plinth_name = name
        job.plinth_status = status
        job.plinth_progress = progress
        job.plinth_eta = eta
    group.plinth_active_job_index = 1

    # Main screenshot state: settings expanded, Render Queue collapsed to its header.
    group.plinth_open_format = True
    group.plinth_open_passes = True
    group.plinth_open_sampling = True
    group.plinth_open_queue = False
    group.plinth_open_region = False


def configure_queue_view(scene: Any) -> None:
    """Second screenshot state: Render Queue expanded, the other sections collapsed."""
    group = scene.plinth_staging_output
    group.plinth_open_format = False
    group.plinth_open_passes = False
    group.plinth_open_sampling = False
    group.plinth_open_queue = True
    group.plinth_open_region = True


render_shot.run(
    panel_module_path=str(HERE / "output.py"),
    tab_context="OUTPUT",
    configure=configure,
    active="none",
    output_path=str(HERE / "screenshot.png"),
    module_name="plinth_staging_output",
    extra_shots=[(str(HERE / "screenshot_queue.png"), configure_queue_view)],
)

<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Output prototype (Image tab)

Spec: **Stage 06 §5** (Render queue and Output), layout spec §5.4 / §5.6.

- `output.py` — `PLINTH_PT_output` (`bl_context="output"`, `bl_order=-10`), sub-sections
  Format, Passes, Sampling, File naming, Region Render and Render Queue; `UIList`
  `PLINTH_UL_render_queue`; operators add to queue / render now / reorder / cancel /
  draw region / render region.
- `shot.py` — example scene (3 shots × 3 variants matrix, 3 jobs, region 640×360 at
  640,360) and screenshot runner.
- `screenshot.png` — Output settings with **Region Render** expanded inline beneath its
  checkbox and **Render Queue** collapsed to its header.
- `screenshot_queue.png` — **Render Queue** expanded and **Region Render** inline, other
  sections collapsed.

Drop-in: call `register()` (from the add-on's panel registration) and bind the panel to
the real state instead of `scene.plinth_staging_output`. The panel is a whitelisted
Properties panel, so set `bl_category`/`bl_context` as the Plinth Studio layout expects.

## Property → real Blender target

| Placeholder | UI | Real drop-in target |
| --- | --- | --- |
| `plinth_format` | Format | `scene.render.image_settings.file_format` (PNG, JPEG, OPEN_EXR_MULTILAYER; label EXR Multilayer) |
| `plinth_color_depth` | Colour Depth (PNG/EXR) | `render.image_settings.color_depth` (`8` / `16`; EXR `16`/`32`) |
| `plinth_jpeg_quality` | JPEG quality | `render.image_settings.quality` (0–100) |
| `plinth_transparent` | Transparent | `render.film_transparent` (RGBA PNG/EXR alpha) |
| `plinth_pass_beauty` | Beauty | `view_layer.use_pass_combined` |
| `plinth_pass_alpha` | Alpha | `view_layer.use_pass_alpha` (or `render.film_transparent`) |
| `plinth_pass_depth` | Depth | `view_layer.use_pass_z` |
| `plinth_pass_normal` | Normal | `view_layer.use_pass_normal` |
| `plinth_pass_cryptomatte_object` | Crypto Obj. | `view_layer.use_pass_cryptomatte_object` |
| `plinth_pass_cryptomatte_material` | Crypto Mat. | `view_layer.use_pass_cryptomatte_material` |
| `plinth_pass_light_groups` | Light Groups | `view_layer.use_pass_light_groups` (Stage 05 light groups) |
| `plinth_quality_preset` | Preset | Cycles presets `scripts/presets/cycles/*` (Draft / Final / Print; apply sample/time/denoise values) |
| `plinth_samples` | Samples | `scene.cycles.samples` (0–1024, soft max 1024) |
| `plinth_time_limit` | Time limit (own row) | `scene.cycles.time_limit` (seconds; 0 = off, `unit="TIME_ABSOLUTE"`) |
| `plinth_use_denoise` | Denoise | `scene.cycles.use_denoising` (+ `denoiser` from preset) |
| `plinth_filename_template` | File Name | naming template for `scene.render.filepath`; default `{project}_{shot}_{variant}_{w}x{h}.{ext}`, sanitised (safe filename) before writing |
| `plinth_output_dir` | Folder | folder part of `scene.render.filepath` (e.g. `//renders/`); chosen with `window_manager.fileselect_add` |
| `plinth_region_enabled` | Region Render | `scene.render.use_border` (per-Shot setting; toolbar toggle from Stage 01b) |
| `plinth_region_crop` | Crop | `scene.render.use_crop_to_border` (for the region test render) |
| `plinth_region_use_in_queue` | Queue (region in queue) | per-Shot flag: queue jobs ignore the region unless ticked |
| `plinth_region_left/top/width/height` | X/Y/W/H px readout | `scene.render.border_min_x`, `border_max_y`, `border_max_x − border_min_x`, `border_max_y − border_min_y` (0–1 UV, readout in image pixels using `render.resolution_x/y × resolution_percentage`) |
| `plinth_matrix` rows/cells | Shot × Variant matrix | Shots (`plinth_shots` collection, Stage 06 §2) × Variants (`plinth_variants`, Stage 06 §3); `plinth_selected` checkbox state |
| `plinth_jobs` | Queue list | the background worker's job queue (JSON status file / socket from `templates_py/background_job.py`); `plinth_name`, `plinth_status` (QUEUED/RUNNING/DONE/CANCELLED/ERROR), `plinth_progress` %, `plinth_eta` |
| `plinth_active_job_index` | selected job | worker's active job / selection |
| `plinth_open_*` | sub-panel open state (Format / Passes / Sampling / File / Render Queue) | UI-only (`SKIP_SAVE`), real drop-in stores on `WindowManager` |

## Operators

| Operator | Behaviour in the prototype | Real drop-in |
| --- | --- | --- |
| `plinth.staging_output_add_to_queue` | Appends a job for every ticked matrix cell | enqueue jobs, start the background Blender process |
| `plinth.staging_output_render_now` | Reports placeholder | in-process quick still with progress bar (current Shot/output preset) |
| `plinth.staging_output_queue_move` | Moves the active job up/down | reorder queue jobs (`UP`/`DOWN`) |
| `plinth.staging_output_queue_cancel` | Reports placeholder | cancel active/queued job (worker stops within 5 s) |
| `plinth.staging_output_draw_region` | Reports placeholder | modal box draw in camera view → sets `render.border_min/max_*` |
| `plinth.staging_output_render_region` | Reports placeholder | test render of the border box with the current preset |

## Layout notes / limits

- The Output panel is dense: at the default 266-logical-pixel Properties column, the
  screenshot uses two states (`screenshot.png` with Region Render inline and Render Queue
  collapsed to its header; `screenshot_queue.png` with Render Queue expanded) so nothing
  clips.
- File naming and Folder are drawn directly under Sampling to fit the default height;
  the real Studio layout (340 px wide) can wrap them in a `File` sub-panel.
- Sampling shows `Samples` and `Time limit` on separate labelled rows (the second field
  used to read `0 s` without a label). Region Render is a checkbox row that reveals its
  settings inline instead of a collapsible sub-panel, so no stray expander arrow sits at
  its left.
- Panels set `use_property_decorate = False` so no keyframe decorator dots are drawn.
- The queue list shows status icon + Shot (left) + Variant (right); the progress bar and
  `% · ETA` line belong to the active job (`UILayout.progress`). Adding a separate percent
  column clipped the variant names at this width.
- `plinth_output_dir` uses `subtype="DIR_PATH"` but a placeholder PropertyGroup rejects
  the `//` relative prefix; the example uses `renders/`. Real target `render.filepath`
  supports `//renders/`.
- Format EXR Multilayer needs `image_settings.color_depth` 16/32 and
  `exr_codec`; Cryptomatte needs the corresponding passes enabled before rendering.
- Region readout is `X 640  Y 360  W 640  H 360 px` in the prototype; real values come
  from `render.border_min_x/max_x/min_y/max_y` mapped to pixels.

Run: `Blender --factory-startup --python staging/panels/output/shot.py`.

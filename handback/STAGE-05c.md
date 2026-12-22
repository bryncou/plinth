<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 05c Part B handback (backdrop & camera — camera)
Commit: 113b6a18378ce7691d338633641952813a59ddb6   Branch: stage-05c-camera   CI run: https://github.com/bryncou/plinth/actions/runs/51110992981

## Acceptance criteria
| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|---|---|---|
| 1 | **Maths unit tests:** spherical ↔ matrix round trip within 1e-6 for 200 random cameras; tumble keeps distance/target; pan moves camera and target equally; dolly keeps view direction; FOV keeps position; twist keeps position/view direction. | MET | `make test-unit`: 150 passed, 1 skipped (OCP not installed in the local .venv). `tests/unit/test_stage05c_camera.py::test_spherical_matrix_round_trip_200_random_cameras`, `test_tumble_keeps_distance_and_target_fixed`, `test_pan_moves_camera_and_target_by_same_vector`, `test_dolly_keeps_view_direction_and_target`, `test_fov_keeps_camera_position_and_clamps_focal_length`, `test_twist_keeps_position_and_view_direction`, `test_frame_fit_distance_fills_the_camera_frame_without_clipping`. Blender `test_criterion_1_navigation_maths_through_blender_camera_data` PASSED. |
| 2 | **Set target:** Part/Model at bbox centres (1e-6); Point at raycast hit; camera position unchanged; view axis through target (angle < 0.01°). | MET | `test_12_camera.py::test_criterion_2_set_target_point_part_model` PASSED. GUI log: `SET_TARGET mode PART hit Speaker Body target (0.0, 0.0, 0.09) part_centre (0.0, 0.0, 0.09) axis_angle_deg 0.0 camera_unchanged True`. |
| 3 | **Cameras:** Add / Save / Reset / Lock round trip; "(unsaved)" after tumble and after reset; locked camera matrix unchanged after every nav operator; Free camera can't be locked/deleted. | MET | `test_criterion_3_cameras_add_save_reset_lock_round_trip` PASSED. GUI log: `UNSAVED_OK camera Camera 1 camera_row Camera 1 (unsaved)`; `RESET_OK camera Camera 1 matrix_delta 1.2e-07 camera_row Camera 1`; `LOCKED_DRAG_NOOP locked True poll False operators {'tumble': 'poll_blocked: ... Camera is locked', ... all 5} matrix_unchanged True lens_unchanged 57.881`. `sync_lock_gizmo` hides `show_gizmo_navigate` while locked and restores it on unlock (asserted in the same test). |
| 4 | **Keymap:** Studio keymap items exist once after 3 register/unregister cycles; nav poll False outside Studio and in a non-camera view; Layout LMB untouched. | MET | `test_criterion_4_keymap_tool_poll_and_layout_untouched` PASSED. GUI log: `LAYOUT_BOX_SELECT workspace Layout tool builtin.select_box camera_poll False select_box {'FINISHED'} selected ['Camera 1', 'Free Camera', 'Ground', 'Shot Camera', 'Softbox Fill', 'Softbox Key', 'Softbox Top', 'Speaker Body', 'Speaker Driver', 'Speaker Tweeter']`. |
| 5 | **File compatibility:** named, saved and locked cameras open in stock Blender with same `scene.camera`, matrices and lens and render the same; no parents, constraints or drivers. | MET | `test_criterion_5_stock_compat_named_saved_locked_cameras` PASSED; `[camera] stock compat: named, saved and locked cameras open with the same scene.camera, matrices and lens; MAE=0.0000% p99=0.0000%`. |
| 6 | **GUI evidence on Bryn's Mac** (screen recording or 6-shot sequence, no splash): tumble after Set target Part, MMB pan, wheel dolly, Alt+wheel FOV, Ctrl+Alt+wheel twist, Add camera + unsaved + Reset, Lock + drag no-op, Layout box select; product clearly visible. | MET | Retaken on Blender 5.2.2 LTS GUI (`/Applications/Blender.app/Contents/MacOS/Blender`) with `show_splash False`, `WINDOWS 1 ['Studio']`; log ends `GUI_CAMERA_DONE`. New Blender test `test_criterion_6_free_camera_and_set_target_part_frame_the_sample_product` PASSED: `[camera] sample product frame coverage: free=0.630 part=0.630 added=0.630 distance=0.896 m` (was 11.0 m / 25x rig scale). Every shot B-01..B-09 inspected at 3024x1658 (viewport diff + luminance maps): B-01→B-02 0.0225, B-02→B-03 0.0219, B-03→B-04 0.0168, B-04→B-05 0.0198, B-05→B-06 0.0258, B-06→B-07 0.0252 (Reset returns to the saved Camera 1 view; B-05→B-07 diff 0.0022 is the inspector/camera name), B-07→B-08 0.00022 (locked drag is a visible no-op), B-08→B-09 0.2285 (Layout). Product fills roughly two-thirds of the viewport height in every Studio shot. |
| 7 | Earlier tests still pass, and CI is green on 3 OSes. | PARTIAL | Local suites green: unit 150 passed / 1 skipped (no OCP in local .venv); `PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender` → `[plinth-suite] 59 passed, 0 failed`, `[plinth-harness] OK` on pinned Blender 5.2.6. CI dispatched on this branch (https://github.com/bryncou/plinth/actions/runs/51110992981) but not awaited, per the run instructions. |

## What I built (≤10 bullets)
- Root cause of the 9–11 m camera: `lighting_builder.model_bounds` counted the sample scene's 5 m `Backdrop Floor` mesh as product geometry, so dims were 5×5×0.18 m (camera 11 m away, and the Studio preset scaled the rig 25×). Added `is_model_mesh` (rig objects, `Ground`, `Backdrop Floor`, lights and non-meshes excluded) and used it for model bounds, Model/Part target bounds and selected-part framing. Sample bounds are now 0.12 × 0.09 × 0.18 m and the Clean white preset scale is 0.90.
- Added `core.camera.frame_fit_distance`: exact perspective fit of the product bounding box using the real lens, sensor, sensor fit and rendered frame aspect, filling 65 % of the frame height/width without clipping at any view angle; it never returns less than Stage 05's `core.frame_distance`.
- Free Camera creation (`_default_free_camera_matrix`), Add camera (duplicates the active camera) and `Frame` (`frame_camera`) all use the fit distance. GUI Free camera distance is 0.896 m and the product bbox covers 63.0 % of the camera frame after Free-camera init, after Set target → Part, and on Add camera.
- Added the requested Blender test `test_criterion_6_free_camera_and_set_target_part_frame_the_sample_product` (coverage ≥ 25 % and no clipping after Free init and Set target Part on the sample product) plus the unit test `test_frame_fit_distance_fills_the_camera_frame_without_clipping`.
- Retook the full GUI evidence sequence B-01..B-09 on the 5.2.2 GUI with the product clearly visible and changing at every step; no splash.
- Fixed the GUI script's Set target Part check to match criterion 2 (position unchanged and view axis through the resolved part target, angle < 0.01°) instead of requiring the orientation matrix to be identical when re-aiming.
- `sync_lock_gizmo` hides the Studio navigation gizmo while the camera is locked and restores it on unlock (covers both Studio workspace screens and the current window screen); asserted in the camera round-trip test.
- All navigation still writes native camera `matrix_world` / lens data only: no parents, constraints or drivers.

## Deviations from the prompt and why
- The prompt asked to reuse the Stage 05 framing helper. `core.frame_distance` is still used and is the lower bound, but Stage 05's `frame_view_distance` assumes a 39.6° vertical FOV (its comment says visible height ≈ 0.72 d); on the real 16:9 camera the vertical FOV is 22.9° and that distance clipped the 0.18 m speaker (projected bbox 142 % of frame height). Added `core.frame_fit_distance` on top so the product fills ~65 % of the actual camera frame instead of being cut off. `frame_distance` and `lighting.frame_view_distance` are unchanged and still tested.
- Updated the existing `test_criterion_1` assertion for `frame_camera`'s distance from `core.frame_distance` to `core.frame_fit_distance` (the test now also asserts the new distance is ≥ `core.frame_distance`). No test was removed or loosened.
- The GUI script previously asserted the full camera matrix was unchanged after Set target → Part. With a close camera, re-aiming at the resolved part changes the rotation slightly (target (0,0,0.09) vs model centre (0,-0.005,0.09)); criterion 2 only requires the position unchanged and the view axis through the target, so the script now checks those.
- Spec B1 says to update `docs/DESIGN.md` §5.1/§5.3; `docs/DESIGN.md` does not exist in this repository/worktree, so no edit was made.

## Known issues / not done
- CI was dispatched but not awaited (per instructions), so criterion 7 is PARTIAL until the run finishes.
- The local `make test-unit` run used the repo `.venv` (pytest but no OCP), so `test_stage02_ocp.py` is skipped locally; CI's worker Python has OCP.
- Blender's navigation gizmo (unlocked) cannot honour Stay above ground; it is hidden while the camera is locked so it cannot move a locked camera.
- Two-finger trackpad twist is not possible (Blender has no trackpad rotate event); twist is Ctrl+Alt+wheel / Cmd+Alt+wheel.

## Blender limits hit (spec B5)
- **Trackpad twist:** Blender exposes no trackpad rotate event; two-finger twist is impossible. `TRACKPADPAN` is mapped to dolly and `TRACKPADZOOM` to FOV; twist is Ctrl+Alt+wheel (Cmd+Alt+wheel on macOS).
- **Navigation gizmo:** it does not honour Stay above ground or Lock. `sync_lock_gizmo` sets `show_gizmo_navigate = False` on Studio viewports while the active camera is locked and restores it when unlocked; tested in `test_criterion_3` and visible in `handback/img/STAGE-05c/B-08_locked_drag_noop.png`.
- **Per-workspace keymaps:** only workspace tools are per-workspace. The Navigate tool (`plinth.navigate`) owns LMB drag tumble / LMB click select in Studio; every other camera binding lives in one add-on "3D View" keymap whose poll is False outside Studio, so Layout keeps stock LMB (box-select verified in B-09).

## Test output (make test, last 40 lines)
Unit (`make test-unit`):
```
SKIPPED [1] tests/unit/test_stage02_ocp.py:31: could not import 'OCP'
======================== 150 passed, 1 skipped in 1.31s ========================
```
Blender (`PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`):
```
[lighting] camera backdrop: max sRGB error 0.0082
PASSED test_11_lighting::test_camera_sees_the_designed_backdrop_not_the_hdri (0.00s)
[lighting] background luminance: Dark dramatic 0.001 (< 0.10), High-key 0.952 (> 0.88), Gradient sweep 0.618 -> 0.279
PASSED test_11_lighting::test_dark_dramatic_is_dark_and_high_key_is_bright (0.00s)
[lighting] stock compat: native rig (3 area lights, 4 light groups, packed Backdrop, LightMix compositor) renders the same; MAE=0.0000% p99=0.0000%, 4 LightMix EXR passes written in stock Blender
PASSED test_11_lighting::test_lighting_rig_is_native_and_renders_the_same_in_stock_blender (3.74s)
PASSED test_12_camera::test_criterion_1_navigation_maths_through_blender_camera_data (0.01s)
Info: Camera target set (Part)
PASSED test_12_camera::test_criterion_2_set_target_point_part_model (0.00s)
Info: Applied Clean white (3 softboxes, scale 1.00)
Info: Saved Camera 1
Info: Reset Camera 1
Info: Camera: Camera 2
Info: Camera: Free Camera
Info: Deleted Camera 2
PASSED test_12_camera::test_criterion_3_cameras_add_save_reset_lock_round_trip (0.02s)
Info: Camera target set (Model)
Info: Added Camera 1
Info: Saved Camera 1
Info: Reset Camera 1
Info: Camera: Free Camera
Info: Camera 1 locked
Info: Camera 1 unlocked
Info: Deleted Camera 1
PASSED test_12_camera::test_criterion_4_keymap_tool_poll_and_layout_untouched (0.01s)
PASSED test_12_camera::test_panel_controls_spherical_absolute_lens_shift_and_level (0.01s)
Info: Applied Clean white (3 softboxes, scale 0.90)
[camera] sample product frame coverage: free=0.630 part=0.630 added=0.630 distance=0.896 m
PASSED test_12_camera::test_criterion_6_free_camera_and_set_target_part_frame_the_sample_product (0.02s)
[camera] stock compat: named, saved and locked cameras open with the same scene.camera, matrices and lens; MAE=0.0000% p99=0.0000%
PASSED test_12_camera::test_criterion_5_stock_compat_named_saved_locked_cameras (5.47s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 59 passed, 0 failed
Error: Not freed memory blocks: 140, total unfreed memory 0.010376 MB
[plinth-harness] OK
```

## Screenshots (paths under handback/img/STAGE-05c/)
- `handback/img/STAGE-05c/B-01_set_target_part_tumble.png` — Set target → Part + LMB-drag tumble (distance 0.8955 m, azimuth -15.28°, inclination 49.13°).
- `handback/img/STAGE-05c/B-02_pan.png` — MMB pan (camera and target moved (-0.06001, -0.08263, 0.03125) m).
- `handback/img/STAGE-05c/B-03_dolly.png` — wheel dolly (0.89551 → 0.72537 m).
- `handback/img/STAGE-05c/B-04_fov.png` — Alt+wheel FOV (50.0 → 57.881 mm).
- `handback/img/STAGE-05c/B-05_twist.png` — Ctrl+Alt+wheel twist (0° → 14°).
- `handback/img/STAGE-05c/B-06_add_camera_unsaved.png` — Add camera, tumble, "Camera 1 (unsaved)".
- `handback/img/STAGE-05c/B-07_reset.png` — Reset (matrix delta 1.2e-07, "(unsaved)" gone).
- `handback/img/STAGE-05c/B-08_locked_drag_noop.png` — Lock, drag does nothing (poll blocked, matrix unchanged, gizmo hidden).
- `handback/img/STAGE-05c/B-09_layout_box_select.png` — Layout workspace LMB box-select (10 objects selected).


## Questions for the PM
None.


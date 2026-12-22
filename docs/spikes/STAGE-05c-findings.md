# Stage 05c findings: clean backdrop without the cyc mesh, and KeyShot-style camera

Spiked 21 Dec 2026 in headless `bpy 5.2.6` (Cycles CPU, 48 samples + OIDN, Khronos PBR Neutral). Scripts: `spikes/stage-05c/` (`scene.py` builds the test scene, `ground2.py` the ground overlays). Renders: `img/stage-05c/`. Example file: `spikes/stage-05c/shadow-occlusion-reflections.blend`.

## 1. Clean background: verdict

**Drop the cyclorama.** The world already gives the camera a clean background, and a flat **shadow-catcher** ground gives the shadows. With `film_transparent` off, Cycles 5.2 composites the catcher's shadow straight onto whatever the camera sees behind it (white, grey, a gradient, or the HDRI). No compositor is needed. This answers Stage 05b's spike 1.

![sheet](img/stage-05c/backdrop-sheet.png)

### What was proven

| KeyShot ground option | Mechanism (all native data) | Proof |
|---|---|---|
| Background colour / gradient / HDRI | World: Light Path **Is Camera Ray** mixes the lighting HDRI (all other rays) with a camera background (colour, Window-Y gradient ramp, or the HDRI itself). Stage 05's world already does this | tiles 1–4 |
| **Ground shadows** | Flat plane `is_shadow_catcher = True`, white Principled material | tile 1 |
| Shadow **strength** | Add an Emission to the catcher material, strength = `k × Is Camera Ray`. Higher k gives lighter shadows (k 0 / 0.5 / 2: shadow pixel 208 / 216 / 240 against a background of 238). Gating by camera ray keeps the product unchanged (mean diff 0.39/255; ungated it was 6/255) | tile 5 |
| **Shadows off** | `Ground.visible_camera = False`. The product still reflects and bounces off a white floor, and the camera sees the clean world | `6b-shadows-off-ground-still-reflects.png` |
| **Occlusion** (contact shadow) | A camera-only overlay plane 0.0005 × size above the ground: Mix(Transparent, black Emission) with factor `strength × (1 − AO)` from an Ambient Occlusion node (distance ≈ 0.3 × product height, 16 samples) | tile 6 |
| **Reflections** | A second camera-only overlay just above the ground: Add(Transparent, Glossy × amount, roughness). Plus one world rule: **glossy rays with Transparent Depth > 0 see black**. So the floor shows only the product's reflection, not the HDRI's | tiles 7–9 |
| **Ground size** | Scale of the three ground planes (Stage 05 already auto-scales to 12× the bounding box) | – |
| **Flatten ground** | Only matters when the background is the HDRI. Keep Stage 05b's projection dome plan, unchanged | – |

**Stock Blender:** all saved spike files re-render pixel-identical in a fresh Blender process (MAE 0.000 % on 4 files). No Python, no drivers: shadow catcher, ray visibility flags, Light Path / AO / Glossy nodes only. The build must still run the `tests/compat` add-on-disabled check.

### Limits and dead ends (`img/stage-05c/dead-ends-sheet.png`)

1. **The shadow catcher cannot catch reflections** in Blender 3.2 and later ([blender#120689](https://projects.blender.org/blender/blender/issues/120689), still open). A glossy or mirror catcher shows nothing (`X-catcher-cannot-reflect.png`). That is why reflections use the overlay plane.
2. **"White" is not #FFFFFF under PBR Neutral.** A camera background of 1.0 displays as **238** (#EEEEEE) under Khronos PBR Neutral, and as 255 under Standard. Pushing the background strength up to reach 255 crushes the shadow, because the catcher multiplies before the tone map (`X-boosted-white-crushes-shadow.png`). Options:
   - (a) Accept #EEEEEE as "white" in the live view (recommended default; KeyShot's look is similar).
   - (b) An optional **Pure white output** compositor step: render with a transparent film, apply the PBR Neutral tone map in the compositor (Convert Colorspace → `Khronos PBR Neutral sRGB`), alpha-over the exact sRGB colour, convert back, and set view transform = Standard. Tested: the background is 255 and the product is unchanged (253,161,158 vs 253,161,159). But the overlays still leave a faint floor edge band (`X-exact-white-compositor-wip.png`). It needs tuning, so it's a stretch goal in the prompt, and render-only unless the viewport compositor shows it.
3. **Light-linking tricks for occlusion fail.** Excluding the ground from the softboxes' receivers gives a wrong dark band. Stopping the product from blocking softbox light leaves almost no contact shadow. Use the AO overlay instead.
4. The reflection overlay is additive, so on a pure white background a reflection reads faint. That's fine, and it's how a glossy white floor looks. Products with Transparent-BSDF parts (alpha decals) would see black in their own world reflections, because of the Transparent Depth rule. This is rare, so document it.
5. All of this needs a **GUI check on the Mac** in the live viewport (rendered mode). Same kernel, so it should match, but it is not yet seen.

## 2. KeyShot-style camera: mapping

KeyShot facts come from the KeyShot 2024/2025 manual (camera list, position and orientation, set camera target, gestures pages). The Blender facts were checked in bpy 5.2.6. Navigation behaviour in a live viewport could not be run headless and is marked **GUI**.

**Core decision:** in Studio, Plinth navigation **moves the active camera object directly** (its own small modal operators write `camera.matrix_world` and lens values), rather than relying on Blender's `view3d.rotate`/`zoom`. The reasons:
- Blender's orbit pivot, zoom-to-mouse and orbit-around-selection are **global user preferences**. Plinth must not change those for the user's other Blender work.
- In camera view, Blender's scroll zooms the 2D camera frame unless lock-camera is on.
- KeyShot always edits the camera. The view never leaves camera view.

`space.lock_camera = True` is still set in Studio, so Blender's own navigation gizmo moves the camera too.

| KeyShot | Plinth / Blender mechanism | Flag |
|---|---|---|
| Tumble (LMB drag) around the camera target | `plinth.cam_tumble` modal, bound to `LEFTMOUSE` value **`CLICK_DRAG`** in the keymap of a Plinth **workspace tool** "Navigate" (`WorkSpaceTool.bl_keymap`), which is the Studio's default tool. Tools are per workspace, so this is the one truly Studio-only keymap Blender has. A plain click in the same tool keymap = `view3d.select`. Rotates the camera about the target (azimuth around world Z, inclination around the camera's X) | GUI: check that it beats box-select |
| Pan (MMB drag) | `plinth.cam_pan`: moves the camera and the target together in the view plane | – |
| Dolly (scroll, Alt+RMB drag) | `plinth.cam_dolly`: changes the distance to the target (ortho: changes `ortho_scale`) | – |
| Field of view (Alt+scroll) | Changes `camera.data.lens` | – |
| Twist (Ctrl+Alt+scroll) | Rolls about the view axis | **No trackpad rotate event in Blender** (only `TRACKPADPAN`/`TRACKPADZOOM`), so two-finger twist can't be done |
| Trackpad: two-finger swipe dolly, pinch FOV | `TRACKPADPAN` → dolly, `TRACKPADZOOM` → lens | GUI |
| Camera target = pivot. Set camera target: Point / Part / Model; right-click "Select camera target"; "look at" | `plinth.cam_set_target`: raycast (`scene.ray_cast` + `view3d_utils`). Point = hit point, Part = object bbox centre, Model = its top-level Model collection's bbox centre. The camera **re-aims** at the target (smooth over ~0.2 s with a timer) and keeps its distance | – |
| Spherical: distance, azimuth, inclination, twist sliders | Plinth props with get/set on the active camera. The target is **derived** from `plinth_target_distance` (custom prop) as `cam.matrix_world @ (0, 0, −d)`. No parent empty and no drivers, so Blender's own navigation can't break it | Replaces layout-spec §5.3's parent-to-empty plan |
| Absolute mode: position + target XYZ, Keep view direction | Same data, shown as XYZ | – |
| Standard views (front/back/left/right/top/bottom/iso; Ctrl/Cmd+Alt+1–7 in KeyShot) | Plinth operator that sets azimuth/inclination (lens unchanged) | – |
| Stay above ground | Plinth ops clamp inclination | Blender's navigation gizmo isn't clamped (Blender limit) |
| Free camera (always there, can't be locked) vs named cameras | **Free camera is a real camera object** `Free Camera` in the Cameras collection (F12 needs `scene.camera`). This changes layout-spec §5.3, which had "Free = leave camera view". Named cameras: **Add camera (P)** copies the active camera. **Save** writes a `plinth_saved` snapshot (matrix, lens, type, shift, DOF) as a custom prop. "(unsaved)" = live data differs from the snapshot. **Reset** restores it. Shift+N cycles cameras | – |
| Lock camera | Plinth's nav operators refuse (poll) when `plinth_locked`. Object transform locks (`lock_location/rotation`) block the gizmo and G/R. Free camera can't be locked | With lock on, Blender's own gizmo orbit can **leave camera view**; the Plinth keymap blocks this, but the gizmo could still need a GUI check |
| Perspective / orthographic / shift / panoramic | `camera.data.type` PERSP / ORTHO / PANO (Cycles `panorama_type` equirect), `shift_x/y`. "Estimate vertical shift" = level the camera (inclination 0) and set `shift_y` to keep the target framed | – |
| Walkthrough | Blender's `view3d.walk` with lock-camera (moves the camera) | GUI |
| Frame / centre and fit | `plinth.cam_frame`: distance from bbox and FOV (Stage 05's framing code) | – |
| Keymap only in Studio | LMB tumble lives in the Navigate tool's keymap (per workspace). Everything else (MMB, scroll, Alt/Ctrl combos, P, Shift+N, views) is in add-on keymap items in "3D View", and each Plinth operator's `poll` is false outside the Plinth Studio workspace, so the event **passes through** to Blender's normal keymap | Blender has no per-workspace keymap for non-tool keys, handled by poll |
| Undo | Nav operators use `UNDO_GROUPED` with one `bl_undo_group`, so a whole drag session is one undo step | GUI |
| Camera animations, panorama Pro features, Match Perspective | Not in this stage | – |

> **Repo note (Stage 05c Part A handback).** The PM's spike scripts (`build-plan/spikes/stage-05c/`) and spike images (`img/stage-05c/`) are not in the repository; the findings text above is copied verbatim. The equivalent pixel evidence was rebuilt from the findings as Stage 05c tests and renders under `handback/img/STAGE-05c/`.

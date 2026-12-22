<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 01b handback — Steps A and B

Commit: 6e9e4d6   Branch: `ui-v3`   CI run: [50871719896](https://github.com/bryncou/plinth/actions/runs/50871719896) — **success** on all three jobs (`ubuntu-latest`, `windows-latest`, `macos-15`)
Step A commits (this handback covers **Step A only**; Steps B–F are still to come):
`ec9165f` (A1 painted UI deleted), `f78f48e` (A1 Studio layout), `ad33d2b` (A1 Asset-Browser Library contract),
`3a75b02` (A1 check_screen_gui.py), `30d1932` (A4 panel whitelist), `5a74545` + `92d66b7` (A5 owner filter),
`40e2501` (A6/A9 keymap locks + asset-shelf poll), `3f5fd6b` (A7/A8 draw hooks + Studio-only layout prefs),
`35dba94` (A3 gate screenshots + capture tool), `6e9e4d6` (A3 tests for criteria 2, 3, 5).

**PM review fix-up** (`reviews/STAGE-01b-v3-A-review.md`, 21 Dec): `c709a79` hides the Library catalog
tree by default (`show_region_toolbar = False` in the Library area contract) and extends the region tests;
`8bdf3cf` re-takes `A-screen.png` (catalog hidden, 2 full columns) and logs the area/region widths in
`tools/take_stage01b_a_shots.py`. The catalog-tree "All / Unassigned" finding is recorded in
[Criterion 6](#catalog-tree-finding-step-b) and under "Known issues": it is Step B work.

**Camera frame** (Bryn, 21 Dec): `c7f4827` adds the KeyShot-style camera frame in the Studio
viewport (camera view fitted with `view_center_camera`, camera `show_passepartout=True` and
`passepartout_alpha=1.0`, overlay `show_camera_passepartout=True`), the four-choice **Surround**
setting on `scene.plinth.surround` (Studio Camera panel in Properties > Scene), the Studio-only
`theme.view_3d.camera_passepartout` override with restore on leaving Studio / unregister / quit
(`ui/surround.py`), `tests/blender/test_13_camera_frame.py` + `probe_camera_frame.py` and
`tools/take_camera_frame_shots.py`; `fd85a4a` stops the surround reading `scene.plinth` from
instantiating the property on ordinary files.

## Step B — Library in the Asset Browser

Step B commits: `2bc8d8f` (B1: register the library at the `assets/` folder), `88ba4a1` (B2: catalog layout and regenerated `blender_assets.cats.txt`), `f958673` (B3: one-row Library header of native widgets), `c74d904` (B4: native drop adapter and the **Drop applies to** setting replacing Shift/Alt drops). Gate screenshots: `B-library-materials.png`, `B-header.png`, `B-library-catalogs.png`, `B-library-lighting.png`, `B-drop-before.png`, `B-drop-after.png` in `handback/img/STAGE-01b/`.

**PM review fix-up** (`reviews/STAGE-01b-v3-B-review.md`, 21 Dec, items 1–3 only):
- **Item 1 — header row** (`69eae98`): the narrow header is now one aligned row of **icon-only** buttons, nothing overlaps and nothing is clipped. Category buttons are six icon-only `plinth.library_category_<category>` operators in a `row.row(align=True)` (`prop_enum` has no `icon_only` and drew the squeezed enum labels at `text=""`; that plus `scale_x=0.7` made the 17-px buttons draw icons on top of one another), each with a named tooltip (`Show Materials in the Plinth Library`, …). **Drop applies to** is now `row.prop(ui, "drop_mode", text="", icon=<mode icon>, icon_only=True)` (`prop_menu_enum` has no `icon_only`). The search field has a fixed `ui_units_x = 3.1` (124 px: magnifier + full **Search** placeholder; 2.8 clipped it to `Searc`), and the category icon row is scaled `0.85` so each icon-only button is 26 px around a 22-px icon (icons intact, no overlap) while the Display popover, catalog toggle and Import all stay inside the 593-px Library. Measured on the retaken 5.2.2 screenshot (header band y 53–105 of the 2880×1658 PNG): library dropdown icon+arrow x 30–76, six category buttons x 84–249 (26 px each, 22-px icons, 2-px separators, no overlap), Drop icon+arrow x 254–308, search field x 314–437 with the full **Search** text x 360–430, Display popover x 438–503, catalog toggle x 504–541, Import x 544–577 — last ink **x 583, 14 px inside the right edge (`fits True`)**, no clip fade. Also checked at a **400 px Library** (`/tmp/check_header_400.log`, `HEADER_400`: area 801 px = 400.5 pt, same runs, `last_ink 583`, `margin_px 222`, `fits True`).
- **Item 2 — `B-library-materials.png`** (`b4a156b`): the Asset Browser asset list reloads asynchronously, so the old screenshot (taken in the same redraw callback as the last draw) captured the previous listing (the All/startup list, whose first assets are the lighting presets). `tools/take_stage01b_b_shots.py` now gives the file-list job more redraw rounds and does one more `redraw_timer` inside `screenshot()` before capturing. Verified against the bundled thumbnails: the new `B-library-materials.png` grid starts `plastic_black_gloss`, `plastic_black_matte` (Materials > Plastics, shader balls); `B-library-lighting.png` starts `clean_white`, `high_key_ecommerce` (the six Lighting presets).
- **Item 3 — `B-header.png`** (`f9cecbb`): a 1186×104 PNG, the nearest-2× crop of just the Library header band (x 4–597, y 53–105) from `B-library-materials.png`; checked pixel-for-pixel against a PIL 2× crop of the header band (max difference 0). `header_extent` now measures up to 4 px before the area edge so a widget clipped into Blender's right-edge fade is reported as `last_ink` instead of being hidden by the old `x1-8` slice.

**PM review fix-up 2** (`reviews/STAGE-01b-v3-B-review.md`, "B fix-up (f9cecbb)", item 1 — the last FAIL):
- **Item 1 — category icons overflowing their buttons** (`7ea7d52`): the category row is no longer scaled down (`NARROW_CATEGORY_SCALE = 1.0`; `scale_x = 1.0` on the aligned row), so every icon-only button is at least one full icon wide: six **38-px** buttons in x 84–321 with 2-px gaps. Measured on the retaken 5.2.2 PNG (header band, 2× `B-header.png`): Materials x 84–121 (pressed, 38 px); Environments icon x 129–156 (28 px inside button 124–161); Lighting x 171–194 (24 px in 164–201); Backplates x 209–236 (28 px in 204–241); Models x 249–276 (28 px in 244–281); Favourites x 294–311 (18 px in 284–321) — every icon has ≥5 px padding inside its own button and none touches a neighbour. Space was freed by moving **Drop applies to** out of the header row into Blender's **Display popover**: `studio_shell._patch_stock_headers` now also wraps the stock `FILEBROWSER_PT_display.draw` (`asset_browser.make_filebrowser_display_draw`, restored with the headers on leaving Studio/unregister) and in Studio appends a separator, the label **Drop applies to** and `layout.prop(ui, "drop_mode", expand=True)` (This part / All parts with the same finish / A new copy). Verified in the 5.2.2 GUI (`/tmp/display_popover.log`): `DISPLAY_PT <class 'bl_ui.space_filebrowser.FILEBROWSER_PT_display'> plinth_filebrowser_display_draw`; `EXTRA_CALLS [('separator',), ('label', 'Drop applies to'), ('prop', 'PLINTH_PG_ui', 'drop_mode', {'expand': True})]`. The header row is now: library dropdown x 20–82 · six category buttons x 84–321 · search field x 324–445 (full **Search** placeholder x 376–442) · Display popover x 446–511 (icon + dropdown arrow) · catalog toggle x 512–549 · Import x 552–589 — last ink **x 591, 6 px inside the 597-px right edge (`fits True`)**, no clip fade. At a **400 px Library** (`/tmp/check_header_400.log`): area 801 px = 400.5 pt, same runs, `last_ink 591`, `margin_px 214`, `fits True`. CI run: [50900946831](https://github.com/bryncou/plinth/actions/runs/50900946831) on `ui-v3` at `7ea7d52` (dispatched with `gh workflow run CI --ref ui-v3`; not waited on, per the task).

### What was built (Step B)

- **B1 — one Plinth asset library at the folder.** `ui/library.py::register_asset_libraries()` registers `Plinth Finishes` with `directory = <extension>/assets/` (the folder, not `assets/finishes.blend`, which is what made Blender ignore `blender_assets.cats.txt` in Step A). `probe_library.check_registration` asserts the entry is the folder, the folder holds `finishes.blend` and `blender_assets.cats.txt`, registering twice does not duplicate, unregistering removes both entries and re-registering restores both.
- **B2 — catalog layout** (`core/catalog.py`, `tools/build_finishes.py` regenerates `addon/plinth/assets/blender_assets.cats.txt`): root catalogs `Materials`, `Environments`, `Lighting`, `Backplates`, `Models` (one per category button) and the sub-catalogs `Materials/<family>` (the seven Stage 03 families with their existing stable UUIDs), `Environments/Studio|Interior|Outdoor|Sun & sky`, `Lighting/Bright|Studio|Moody` (Stage 05's stable UUIDs), `Models/Props|Fixtures`; `Backplates` has its root only until Stage 05b. All UUIDs are unique and stable; a unit test asserts every catalog line, unique UUIDs and unique paths.
- **B3 — one-row Library header** (`ui/asset_browser.py`, `ui/plinth_props.py`, `ui/screen_contract.py`): the stock `FILEBROWSER_HT_header.draw` is replaced in Studio only (restored on leaving Studio / unregister) with one row of Blender's own widgets: library dropdown, the category buttons (`wm.plinth_ui.library_category`: All, Materials, Environments, Lighting, Backplates, Models, Favourites), Blender's search field, Display popover (which also carries the **Drop applies to** setting, `wm.plinth_ui.drop_mode`: This part / All parts with the same finish / A new copy), catalog-tree toggle and Import. The category buttons set `params.catalog_id` to the category root UUID and set the ID-type filter (`FileAssetSelectParams.filter_asset_id` is a struct of booleans in 5.2: Materials → material, Environments/Backplates → world, Lighting → group, Models → object + group, Favourites/All → all). Narrow areas (`NARROW_WIDTH = 1300` px) draw every button icon-only with the name in the tooltip: category buttons are per-category operators (`plinth.library_category_<category>`) in an aligned row at `scale_x = 1.0` (each icon-only button is 38 px wide — at least one full icon — so icons never overlapped; an earlier `0.85`/`0.7` scale was the review FAIL), **Drop applies to** lives inside Blender's Display popover (`FILEBROWSER_PT_display` wrapped in Studio only), the search field is fixed at `3.1` UI units; wide areas show the labelled buttons. In the 593-px Library area (`B-*.png`, 5.2.2 GUI) the narrow row's widgets run x 20–591 with a 6 px right margin (`HEADER_WIDGETS ... last_ink 591, margin_px 6, fits True`).
- **B4 — native drop adapter** (`ui/drop_adapter.py`, registered from `ui/__init__.py`):
  - `native_drop_material(context, library_path, material_name, object_name, slot)` does what Blender's own material drop leaves behind (appends/reuses the material asset, puts it on the slot) and then finishes it through `drops.perform_drop` with the header's mode. It is what the capture tool, the Stage 04 probe and the GUI checks call.
  - `adopt_native_drops(context, force=False)` is the work of the `depsgraph_update_post` handler (`_on_depsgraph_update`, installed by `drop_adapter.register()`): it keeps a snapshot of every mesh part's material-slot pointers and finish identities, and when a slot changes to a Plinth library material while Studio is active it applies the mode using the finish identity the slot had *before* the native drop; a newly dropped Lighting preset collection is replaced by `lighting_builder.apply_studio_preset` (rig auto-scaled, ground, backdrop world, light groups, LightMix). All handlers are `@bpy.app.handlers.persistent` — loading the Studio template or any file clears non-persistent Python handlers, which would otherwise silently kill the adapter (found and fixed in the 5.2.2 GUI). `undo_pre`/`undo_post`/`redo_pre`/`redo_post` make the adapter re-read its snapshot instead of finishing a restored material (an undo/redo is never treated as a drop).
  - `drops.perform_drop` gained `replaced_key` (the target slot's finish before the native drop, so `linked` replaces every slot that used that finish) and an internal-drop guard (`begin_/end_internal_drop`) so the handler never mistakes a scripted drop's material change for a native drop.
  - `plinth.drop_finish`, `plinth.asset_drag`, the Shift-click eyedropper paste and the modal asset drag call `drop_adapter.drop_material_source(context, source, …)`; their `mode` property and the Shift/Alt semantics are gone (`wm.plinth_ui.drop_mode` is the one place the mode comes from). Stage 04's drop rules stay in `core/drops.py` (`plan_drop`, `MODE_REPLACE/LINKED/UNIQUE`, `modifier_mode` kept as a pure function and still unit-tested).
- **66 assets, no 132 duplicate:** `probe_library.check_registration` asserts the Plinth library lists 66 assets with 66 unique keys, 66 unique names, 66 unique `(library, name)` pairs and no duplicate catalog folder entries; the unit test `test_stage03_finishes.py::test_asset_browser_lists_66_finishes_once_never_132` asserts 66 finishes with unique ids, names, asset keys and `Materials/<family>/<name>` paths, unique catalog UUIDs and unique catalog paths.

### Catalog tree finding (Step A, resolved in Step B)

The Step A finding was that `Plinth Finishes` pointed at `assets/finishes.blend`, so Blender never read `blender_assets.cats.txt`. With B1 + B2 the library entry is the `assets/` folder and the catalog file uses the root + `Materials/<family>` layout; the Asset Browser's catalog tree now opens with `Materials / Environments / Lighting / Backplates / Models` and their families, and `B-library-catalogs.png` shows the tree open (the PM review asked for it hidden by default, which stays: `show_region_toolbar=False`). `probe_library` asserts every Plinth finish sits in a `Materials/<family>` catalog.


### Drop tests rewritten through the adapter (not weakened)

- `tests/blender/scripts/probe_library.py`: `check_drops` sets `wm.plinth_ui.drop_mode` (`linked` / `unique`) instead of passing `mode=`; `check_asset_shelf_drag` drops through `wm.plinth_ui.drop_mode` + `plinth.asset_drag`; **new** `check_native_drops` (`LIBRARY_NATIVE_DROPS_OK`): a native-style material append+assign is finished by `adopt_native_drops(force=True)` in all three modes (replace: only the part, locked; linked: both parts sharing the finish, both locked; unique: one private copy, the other part untouched, exactly one unique copy), a second `adopt_native_drops` call is a no-op, and a native-dropped `Soft grey` Lighting collection becomes `apply_studio_preset` (raw collection objects gone, one `Soft grey` rig collection linked, three softboxes with `plinth_preset_id = soft_grey`, `Ground`, backdrop world). Marker added to `tests/blender/test_11_library_rules.py`.
- `tests/blender/gui/gui_stage04.py` (hand-run GUI driver): `drag_finish(..., mode=…)` sets `wm.plinth_ui.drop_mode`; the Shift-drop and Alt-drop steps are now `linked` and `unique` mode steps. (The driver still drives the old painted `ui/library_panel.py` which Step A deleted, so it cannot be run on this branch; the Asset Browser has no Python layout to drive. `tools/take_stage01b_b_shots.py` and `/tmp/gui_handler_check.py` replace it as the GUI evidence.)
- `tests/blender/scripts/probe_lighting.py`: the Stage 05 separate `Plinth Lighting` asset-library assertion is replaced by the single-library assertion (one entry for the `assets/` folder, no `Plinth Lighting` entry that would list the same folder twice).
- Units: `test_stage04_library.py` / `test_stage04_rules.py` unchanged (all still pass); `test_stage03_finishes.py` adds the 66/no-132 test.
- Criterion 6 wording also lists a **world** drop: the Plinth library has no world asset until Stage 05b (Environments/Backplates); `finishes.blend` holds 66 materials and `lighting.blend` holds 6 collection assets (`probe_library` asserts 66; `probe_lighting` asserts 6 collections). The adapter covers the material and Lighting-preset collection drops.

### Undo behaviour (measured in the 5.2.2 GUI)

Checked in Blender 5.2.2 GUI (`/tmp/gui_handler_check.log`, `HANDLER_CHECK_OK`) with a real window, timers and a live depsgraph:

- **Scripted drop** (`plinth.drop_finish`, `plinth.asset_drag`, `drop_adapter.native_drop_material`): **one undo step** — one undo restores the previous finish and the unlocked state.
- **Native drop** (material assigned by Blender, adapter finishes through the depsgraph handler): **two undo steps** — Blender's own undo step for the drop plus the adapter's finish step. The handler only finishes a drop it sees; undo/redo updates are ignored, so the restored state is never re-dropped (in `unique` mode the private copy is gone after undo and no second copy is made).
- Native drops verified by emulating the native end state (material appended + assigned in a live Studio window, real depsgraph updates): replace → locked + toast `Dropped: Red Gloss Plastic`, other parts untouched; linked → both parts sharing `Speaker Driver` become `Black Matte Plastic` and are locked; unique → `White Gloss Plastic (unique)` for the dropped-on part only; a native-dropped `Clean white` collection → `apply_studio_preset` rig (three softboxes `clean_white`, `Backdrop – Clean white` world, `Ground`).
- A true mouse drag in the Asset Browser cannot be automated from Python (Blender exposes no asset-drop operator, and macOS has no synthetic-event API used here), so the native side was reproduced as its documented end state (append + assign) with real depsgraph evaluation.

### 5.2.2 vs 5.2.6 notes (Step B)

- **Header width** was measured from the 5.2.2 screenshots: the 593×52 backing-px Library header fits the narrow icon-only row (six 38-px category buttons, **Drop applies to** moved into the Display popover) with a 6 px right margin (`last_ink 591`); at a 400 px Library (801 px) the same row leaves 214 px. Every labelled row needs ~1290 px, so the icon-only row is what both widths use. `tools/take_stage01b_b_shots.py` logs `HEADER_WIDGETS` (widget runs, `last_ink`, `margin_px`, `fits`) for every shot; the band measurement includes the width up to 4 px before the area edge so a clipped widget (Blender's right-edge clip fade) shows up as `last_ink`.
- **Header widget API (5.2.2):** `UILayout.prop_enum` has no `icon_only` (an empty `text` still draws the enum item label) and `UILayout.prop_menu_enum` has no `icon_only` either; only `UILayout.prop(..., icon_only=True)` and `UILayout.operator(..., text="")` draw icon-only buttons. The category buttons therefore use per-category operators at `scale_x = 1.0` (a scaled-down row shrinks the button but not its icon, so the icons overlapped), and the drop mode lives in the Display popover (`FILEBROWSER_PT_display.draw` wrapped in Studio, `layout.prop(ui, "drop_mode", expand=True)`). `bpy.ops.file.refresh` poll fails from a timer callback (`context is incorrect`), so the shot tool lets the Asset Browser's own asynchronous list reload finish across redraw rounds before capturing.
- **`read_homefile` clears non-persistent Python handlers** (5.2.2 GUI): the adapter's handlers are all `@bpy.app.handlers.persistent`.
- **`bpy.ops.ed.undo_push` called directly from a timer** is itself an undoable operator: it added one undo step per call, and without the internal-drop guard the depsgraph handler added a second, duplicate finish step for scripted drops (two undo presses). With the guard every scripted drop is one undo step.
- **Headless `depsgraph_update_post`:** the handler is a no-op in `-b` (`bpy.app.background`), which is why `adopt_native_drops(force=True)` exists for the headless probe.
- **`FileAssetSelectParams.filter_asset_id`** is a struct of booleans (`filter_material`, `filter_world`, `filter_group`, `filter_object`, …), not an enum; the probe and the capture tool read/write those booleans.

### Nitpicks updated by Step B (`UI-nitpicks.md`)

| # | Issue (short) | Status after Step B |
|---|---|---|
| 5 | "All assets (132)" double count | **Fixed in step B** — 66 unique assets, asserted in `probe_library` and `test_stage03_finishes.py` |
| 6 | Catalog tree cut off after Paint | **Fixed in step B** — native catalog tree with root + family catalogs (`B-library-catalogs.png`) |
| 7 | Thumbnail grid shows only 6 items, no scroll | **Fixed in step B** — Blender's own Asset Browser thumbnail grid (real shader-ball previews) |
| 8 | Redundant "Plinth Finishes > Finishes" nesting | **Fixed in step B** — category catalogs are the roots (`Materials`, `Lighting`, …), no `Finishes` level |
| 9 | Tabs don't match categories; arrow overlap | **Fixed in step B** — one row of native widgets: 6-button category toggle row + Drop applies to + search + Display + Catalog + Import |
| 13 | Painted star on thumbnails | Painted star gone in step A; Favourites sets the all-types filter and leaves Blender's own `Favourite` tag filter to the Asset Browser |
| 50 | Textures tab dead end | **Fixed in step B** — `Materials/Textured` catalog |


## Acceptance criteria

Wording is copied from `stage-01b-v3.md`; the status reflects what Step A covers today.

| # | Criterion | Status | Evidence (Step A) |
|---|---|---|---|
| 1 | **Screenshots** for every step gate (A–E), splash off, 1440×900 or larger, on Bryn's Mac. A reviewer sees real Blender editors arranged left to right as in the mockup. The handback lists every difference from `docs/DESIGN.md` and why. | PARTIAL (Step A only) | `handback/img/STAGE-01b/A-screen.png` re-taken after the PM review in the Blender **5.2.2** GUI (`/Applications/Blender.app/Contents/MacOS/Blender`, no `-b`) with `--window-geometry 20 40 1440 900` and splash off, saved by `tools/take_stage01b_a_shots.py` (2880×1658 PNG = 1440×829 pt ×2 Retina; macOS clamps the window height to the display's usable height, so the PNG is larger than 1440×900). It shows the four real editors: Asset Browser Library left (catalog tree hidden, width 593 backing px = 296.5 pt ≈ spec 300 px, thumbnail grid with **two columns of full names**), one RENDERED camera `VIEW_3D` centre, Outliner top right, Properties below; no region arrows, no N-panel, no tool shelf, no asset shelf, one header strip. `A-keys.png` (unchanged, taken 18:22) is after real N, T and Ctrl+] key presses delivered to the viewport; the capture log is quoted under [Screenshots](#screenshots-handbackimgstage-01b). **Camera frame (21 Dec, `c7f4827`):** `A-screen.png` is re-taken in the 5.2.2 GUI at 1440×900 with the shot camera frame fitted to the region (16:9 frame top at y=405 px of 1658) and the default **Dark grey** surround (sampled `(51, 51, 51)` outside the frame); `A-surround-white.png` (`(254, 254, 254)`) and `A-surround-black.png` (`(0, 0, 0)`) are the White and Black choices, all three from `tools/take_camera_frame_shots.py`. Steps B–E screenshots are pending. Differences from `docs/DESIGN.md` are listed under [Deviations](#deviations-from-the-prompt-and-why). |
| 2 | **No painted UI.** A grep test fails on `blf.draw`, `gpu.shader` or `batch_for_shader` anywhere in `addon/plinth/ui/` except the gizmo modules on an allow-list (`lighting_gizmo.py` and any highlight gizmo). `ui/theme.py` is gone, and no hex or RGB(A) colour literals remain in `addon/`. | MET | `tests/unit/test_stage01b_style.py` (8 tests, all pass in `make test-unit`: 139 passed, 1 skipped): no `blf.`/`gpu.`/`batch_for_shader`/`import blf|gpu` outside `{lighting_gizmo.py, highlight_gizmo.py}`; no hex or RGB(A) colour literals in `ui/` outside gizmos and none in the rest of `addon/` outside documented material/lighting/render data modules (`core/finishes.py`, `core/lighting.py`, `core/colour.py`, `core/rules.py`, `core/colour_books.py`, `ui/finish_rules.py`); `ui/theme.py` and `ui/library_panel.py` absent; `ui/studio_draw.py` has no paint tokens (`blf`, `gpu`, `batch_for_shader`, `def draw`); `plinth.inspector_input` and `PLINTH_PT_hello` are not registered (also asserted by Blender tests `test_01_environment` and `test_02_hello`). |
| 3 | **Region contract.** A headless test opens each Plinth workspace and asserts that each area's `ui_type` and every region's visibility equal `screen_contract.py`, and that there is exactly one `VIEW_3D` per Studio screen. It then turns `show_region_ui`, `show_region_toolbar` and `show_region_asset_shelf` on in the centre view, runs the contract hook, and asserts they are off again. | MET (Studio; Graph/Present arrive in Step E) | `tests/blender/test_12_screen_contract.py::test_screen_contract_areas_regions_and_region_toggles` → `tests/blender/scripts/probe_screen_contract.py`, `PASSED` on 5.2.6 and 5.2.2. It opens every workspace in `studio_shell.PLINTH_WORKSPACE_NAMES` (= `("Studio",)` in Step A), checks the four roles, `ui_type` per `screen_contract.AREA_TABLE`, every `region_visibility()` entry against the table, exactly one `VIEW_3D` (`area.type` and `area.ui_type`), Library `ASSETS`/`FILE_BROWSER`/`browse_mode='ASSETS'`, idempotent second `apply()`, then turns `show_region_ui`, `show_region_toolbar` and `show_region_asset_shelf` on (via `screen.region_toggle` for the asset shelf), calls `contract.apply(screen)` and asserts all three are off with header/HUD true, shading `RENDERED` and camera perspective. It also asserts the Library's catalog region (`TOOLS`) is hidden (`show_region_toolbar=False`, PM review item 1), turns it on and asserts `contract.apply(screen)` hides it again. `probe_studio.py` asserts `library_space.show_region_toolbar is False` (it was `True` before the fix-up). |
| 4 | **Panel whitelist.** For each Project tab, a test lists the panels whose `poll()` passes for that `space.context` (with a part, a camera and a world present) and asserts the list equals the whitelist plus Plinth's panels. A test with a dummy third-party add-on that registers a `VIEW_3D` sidebar panel and a `PROPERTIES` panel asserts neither shows in Studio and both show after Open in Blender. | PARTIAL | Implemented and committed in Step A part 2 (`30d1932`: `ui/panel_whitelist.py`, `bl_app_override` class filter in `studio_shell`, restores on Open in Blender / unregister). The per-tab `poll()` test belongs with the six Project tabs in Step C. |
| 5 | **No double drawing.** After 3 Open in Blender / Back to Studio cycles, each Blender header and menu Plinth touches has exactly one Plinth draw function. | MET | `tests/blender/test_05_studio.py::test_fresh_install_studio_shell_probe` → `probe_studio.py::_check_mode_cycles` (`PASSED`): 3 × `plinth.open_in_blender()` / `plinth.back_to_studio()` cycles; `_assert_one_plinth_draw` counts exactly one Plinth callback on `TOPBAR_MT_window`, `TOPBAR_MT_file`, `TOPBAR_MT_file_import`; `TOPBAR_HT_upper_bar`, `VIEW3D_HT_header` and `STATUSBAR_HT_header` are restored to stock on Open in Blender and re-patched to the single `PLINTH_HT_topbar.draw` / `PLINTH_HT_view3d_header.draw` on Back to Studio; re-registering all three menus is idempotent; disabling the add-on leaves zero callbacks. Unit test `test_stage01b_style.py::test_draw_hooks_attach_once_and_remove_cleanly` covers the `ui/draw_hooks.py` helper. |
| 6 | **Library.** The Plinth library shows 66 materials, and "All" shows each once. The category buttons set the expected catalog and type filter. Native drops of a material, a world and a collection work headless (call the drop operators), and the drop adapter applies a lighting preset and the three drop modes (Stage 04/05 tests rewritten, not weakened). | MET (Step B, `c74d904`) | **Resolved in Step B** (see [Step B — Library in the Asset Browser](#step-b--library-in-the-asset-browser)): the library is registered at the `assets/` folder, lists 66 unique assets (`probe_library` `LIBRARY_REGISTERED 66 finishes; 9 folders` + `test_stage03_finishes.py::test_asset_browser_lists_66_finishes_once_never_132`), category buttons set the root catalog + ID filter, and `probe_library.check_native_drops` (`LIBRARY_NATIVE_DROPS_OK`) drives the drop adapter through replace / linked / unique and a native-dropped Lighting preset collection; there is no world asset in the library until Stage 05b. Stage 04's drop tests drop through `wm.plinth_ui.drop_mode` (not weakened). Step A context: Step A only replaces the Library with Blender's Asset Browser area and points `params.asset_library_reference` at `library.PLINTH_LIBRARY_NAME`. The PM review's catalog-tree question ("All / Unassigned" only) was investigated: the data is present (`addon/plinth/assets/blender_assets.cats.txt` lists 7 Finishes + 3 Lighting catalogs; all 66 materials and 6 lighting collections in the `.blend` assets carry matching `AssetMetaData.catalog_id`s), but the registered library entry points at the file `assets/finishes.blend` instead of the folder `assets/`, so the Asset Browser never loads the folder's catalog definition. Registering the folder and rearranging catalogs to `Materials/<family>` are Step B items 1–2 — see [Catalog tree finding (Step B)](#catalog-tree-finding-step-b). |
| 7 | **Project tabs.** For each tab, a test asserts `space.context` and `pin_id` as in the spec's table, including Camera pinning `scene.camera.data` and Environment pinning `scene.world`. | NOT MET (Step C) | Six tabs not built yet; Properties opens in `context='SCENE'`, unpinned (`test_04_startup` asserts both). |
| 8 | **Theme and fonts untouched** (earlier criterion kept; Bryn's 21 Dec camera-frame revision: theme equals factory default whenever Studio is NOT active; the PROJECT RULE allows the Studio-only surround colour): every `preferences.themes[0]` and `ui_styles[0]` value equals the factory default whenever Studio is not active; `font_path_ui` and `font_path_ui_mono` are empty. | MET | `tests/blender/test_13_camera_frame.py` → `probe_camera_frame.py` snapshots every `preferences.themes[0]` and `ui_styles[0]` value at `--factory-startup` (before the add-on is enabled) and asserts the snapshot equals the live theme **with the add-on enabled and no Studio template (`--factory-startup`)**, **after leaving the Studio workspace** (`temp_override(workspace=Layout)` + the `Window.workspace` msgbus handler), **after the quit `exit_pre` handler** and **after disabling the add-on**; prints `CAMERA_FRAME_OK`. `tests/unit/test_stage01b_style.py::test_no_theme_or_font_preference_writes_in_addon` still forbids `preferences.themes` / `ui_styles` / `font_path_ui*` everywhere except `ui/surround.py` and asserts `surround.py` assigns nothing but `camera_passepartout`. `ui/surround.py` snapshots the user's own value once, restores on leaving Studio, `screen_contract.unregister`, `studio_shell.unregister_template_ui`, Open in Blender and `exit_pre` (before Blender saves preferences), and never writes preferences. No theme XML / fonts ship in `addon/`. |
| 9 | **Kept apart from normal Blender** (earlier criterion kept): with `--factory-startup` and no template, the layout preferences are Blender's defaults. Plus the GUI check `normal-blender.png`. | PARTIAL | Studio-only layout preferences (`show_regions_visibility_toggle=False`, `show_corner_split=False`, `use_region_overlap=True`) are applied in Studio and restored outside (`3f5fd6b`); fresh-install probe passes. The explicit factory-startup preference test and `normal-blender.png` are not retaken yet. |
| 10 | **Icons** (earlier criterion kept): every icon is a valid 5.2 built-in or a documented custom one, and there is no `icon=` literal outside `ui/icons.py`. | NOT MET (Step F) | `ui/icons.py` and the icon audit are Step F work. |
| 11 | **File compatibility.** A file saved from the Studio opens in stock Blender with no add-on, lands on the Layout workspace with normal Blender UI, and renders the same (Stage 01c `tests/compat`). The `wm.plinth_ui` tab property and the toolbar ticks don't change the render. | MET (existing tests re-run) | `test_06_file_compat.py` passes on 5.2.6 and 5.2.2 (stock ↔ Plinth renders MAE 0.0000%, Layout workspace preserved, no Python drivers in saved files). |
| 12 | **Earlier tests still pass,** and CI is green on 3 OSes. Stage 01's Open in Blender / Back to Studio test passes 3 times in a row. | PARTIAL | Local: `make test-unit` 139 passed / 1 skipped (OCP not installed locally); 5.2.6 `make test-blender` 53 passed, 0 failed; 5.2.2 `make test-blender` 52 passed, 1 failed (only the 5.2.6 version pin, see below). The 3-cycle check passes inside `test_05_studio`. CI result is recorded at the top after the run. |


## Step A notes

### The screen contract as built (`addon/plinth/ui/screen_contract.py`)

`AREA_TABLE` is layout-spec §1.1 as data and `apply(screen)` sets every flag and editor setting:

| Role | `ui_type` | Regions shown | Regions hidden | Editor settings |
|---|---|---|---|---|
| `topbar` | `TOPBAR` | header | — | — |
| `library` (left, full height) | `ASSETS` (`type='FILE_BROWSER'`, `browse_mode='ASSETS'`) | `HEADER`, `WINDOW` | `TOOLS` (catalog tree, hidden by default — PM review item 1), `UI`, `TOOL_PROPS` | `asset_library_reference='Plinth Finishes'`, `display_type='THUMBNAIL'`, `asset_catalog_visibility='ALL'`; flags `show_region_header=True`, `show_region_toolbar=False` (catalog tree), `show_region_ui/tool_props=False`; Blender's own **Catalog** toggle in the header can still open the tree |
| `centre` (the only `VIEW_3D`) | `VIEW_3D` | `HEADER`, `WINDOW`, `HUD` | `TOOL_HEADER`, `TOOLS`, `UI`, `ASSET_SHELF`, `ASSET_SHELF_HEADER` | `shading.type='RENDERED'`, `region_3d.view_perspective='CAMERA'`; `show_region_header/hud=True`, `show_region_tool_header/toolbar/ui/asset_shelf=False` |
| `scene` (right, top 35%) | `OUTLINER` | `HEADER`, `WINDOW` | — | `display_mode='VIEW_LAYER'`, eye + selectable columns on, object/collection filters on, object content/children off |
| `project` (right, bottom 65%) | `PROPERTIES` | `HEADER`, `WINDOW` | `NAVIGATION_BAR` | Properties `context`/`pin_id` driven by the six tabs in Step C |

Hooks: template activation, `load_post`, msgbus on `Window.workspace`, Back to Studio, and msgbus on the centre view's `show_region_ui`, `show_region_toolbar`, `show_region_tool_header`, `show_region_asset_shelf`. In headless mode `area.ui_type='ASSETS'` is set directly and asset params are skipped (Blender leaves `SpaceFileBrowser.params` as `None` in `-b`); in the GUI a two-step `bpy.app.timers` sequence sets `ui_type` then the params. `tools/check_screen_gui.py` re-run in 5.2.2 this session: `AREA 1 type=FILE_BROWSER ui_type=ASSETS ... display='THUMBNAIL'`, `LIBRARY_UI_TYPE ASSETS`, `CHECK_SCREEN_OK`.

### Catalog tree finding (Step B)

PM review item 2 asked why the Asset Browser catalog tree shows only "All / Unassigned". Checked in the bundled assets and the library registration (Blender 5.2.2):

- **The catalog definition file exists:** `addon/plinth/assets/blender_assets.cats.txt` (`VERSION 1`) lists 7 `Finishes/<family>` catalogs with stable UUIDs (Plastics, Metals, Rubber & TPU, Paint, Glass, Emissive, Textured) and the 3 `Lighting/...` catalogs.
- **The assets carry catalog ids:** opening `finishes.blend` in Blender shows all 66 material assets have an `AssetMetaData.catalog_id` matching a UUID in that file (Metals 16, Plastics 19, Rubber & TPU 6, Textured 6, Glass 5, Emissive 4, Paint 10); all 6 collection assets in `lighting.blend` match the Lighting UUIDs (2 each).
- **The library entry points at the file, not the folder:** `ui/library.py::register_asset_libraries()` calls `libraries.new(name="Plinth Finishes", directory=str(finishes_library_file()))` = `…/assets/finishes.blend`. `UserAssetLibrary.path` stores that `.blend` path unchanged when created through `libraries.new` (assigning `.path` to a `.blend` path instead normalises it to the parent folder `…/assets/`). The Asset Browser shows the bundled thumbnails from that entry, but Blender reads `blender_assets.cats.txt` from the asset library **folder**, so with a file path no catalog definition is loaded and the tree falls back to Blender's built-in All / Unassigned.
- **Why this is Step B, not Step A:** Step B item 1 is "The Library area browses the Plinth asset library (registered by the add-on in `preferences.filepaths.asset_libraries`; check how Stage 04 does it and reuse that)" and Step B item 2 is the `Materials/<family>` catalog layout (and keeping Stage 04's UUIDs). Changing the registration to a folder now would also break Stage 04's `tests/blender/scripts/probe_library.py` assertion (`plinth_path.endswith("assets/finishes.blend")`) and the `Finishes/...` catalog assertions in `tests/unit/test_stage04_library.py`, which Step B must update together. The screen contract's `params.asset_library_reference = "Plinth Finishes"` is the right library name.

### Panel whitelist as built (`addon/plinth/ui/panel_whitelist.py`)

`bl_app_override` `class_filter` unregisters every stock/add-on `PROPERTIES` (WINDOW) panel not listed here and every `VIEW_3D` (UI) sidebar panel, keeping Plinth's own classes; everything returns on Open in Blender or add-on disable.
`object`: `OBJECT_PT_transform`, `OBJECT_PT_visibility`; `scene`: (none); `material`: `CYCLES_PT_context_material`; `data` (camera): `DATA_PT_lens`, `DATA_PT_camera_dof`, `DATA_PT_camera_dof_aperture`, `DATA_PT_camera`, `DATA_PT_camera_safe_areas`, `DATA_PT_camera_stereoscopy`; `world`: `CYCLES_WORLD_PT_surface`, `CYCLES_WORLD_PT_settings`; `render`: `CYCLES_RENDER_PT_light_paths` + max bounces/clamping/caustics/fast GI, `CYCLES_RENDER_PT_sampling`; `output`: `RENDER_PT_format`, `RENDER_PT_output`.

### Owner ids (Blender 5.2.2)

`studio_shell.workspace_owner_ids()` = `(plinth_owner_id(), "cycles")`; `plinth_owner_id()` resolves the enabled extension module id (`bl_ext.user_default.plinth` in the test/GUI installs, any `*.plinth` module) and `CYCLES_OWNER_ID = "cycles"`. Every Plinth workspace gets `use_filter_by_owner = True` and those two `owner_ids`.

### Studio keymap and other Step A items

- `plinth.studio_locked` swallows TAB, N, T, Ctrl+], Ctrl+Alt+Space in the Studio 3D View only; Ctrl+Space (maximise) stays. Normal Blender keeps the stock keys (items removed on unregister).
- Plinth's Asset Shelf `poll()` returns False while Studio is active (`40e2501`).
- Layout preferences: `show_regions_visibility_toggle=False`, `show_corner_split=False`, `use_region_overlap=True` inside Studio, restored outside.
- All menu appends/prepends go through `ui/draw_hooks.py` (`append_draw` / `prepend_draw` / `remove_draw` / `detach_all`); header replacements are stored in `studio_shell._PATCHED_HEADERS` and restored on teardown.

### 5.2.2 vs 5.2.6 (and Blender limits hit)

- **Version pin:** `tests/blender/test_01_environment.py::test_blender_version_matches_tools_pin` fails on Bryn's 5.2.2 because it asserts the CI pin `5.2.6` (not weakened). On the pinned 5.2.6 the suite is 53 passed, 0 failed; on 5.2.2 it is 52 passed, 1 failed (that test only).
- **Asset Browser library path:** Stage 04 registered `Plinth Finishes` as the file `assets/finishes.blend` (see [Catalog tree finding (Step B)](#catalog-tree-finding-step-b)). Blender 5.2.2 displays its assets but does not load `blender_assets.cats.txt` for a file-path library; the catalog tree shows only All / Unassigned. Registering the folder `assets/` and the `Materials/<family>` catalogs is Step B (and Stage 04's `probe_library.py` asserts the `.blend` path, so that change belongs with Step B).
- **`bpy.ops.screen.screenshot`** captures the whole window at Retina backing size. `Window.width`/`height` are read-only in RNA; `--window-geometry 20 40 1440 900` gives a 1440-pt-wide window, and macOS clamps the height to 829 pt (1658 px at 2×). The PNGs are 2880×1658, larger than 1440×900.
- **Key presses:** macOS has no Blender API for synthetic events; `tools/take_stage01b_a_shots.py` posts real CoreGraphics key events after activating Blender and logs `front=Blender after=Blender` for each of N, T, Ctrl+]. The 18:52 re-take of `A-screen.png` could not repeat the key delivery because the Mac's screen was locked (`front=loginwindow`, `WINDOW_BOUNDS 0 0 0 0`), so `A-keys.png` is kept from the 18:22 run where Blender was frontmost; its log is quoted under [Screenshots](#screenshots-handbackimgstage-01b).
- **Headless `ASSETS`:** as recorded earlier, setting `area.ui_type='ASSETS'` in `-b` leaves `params=None`; the startup file saves the Library as an `OUTLINER` placeholder and the GUI contract converts it. `tools/check_screen_gui.py` reopens the saved file with `-b` and after `--factory-startup` the saved `asset_library_reference` reads back as `LOCAL` (preferences are not loaded); the live GUI reads `Plinth Finishes`.

### Camera frame and Surround as built (`ui/surround.py`, `ui/screen_contract.py`)

- **Camera view (item 1):** `screen_contract._apply_camera_frame` sets `region_3d.view_perspective='CAMERA'`, `overlay.show_camera_passepartout=True`, `camera.data.show_passepartout=True` and `camera.data.passepartout_alpha=1.0` (idempotent, every mode). In the GUI it then fits the frame with `bpy.ops.view3d.view_center_camera()` under `temp_override(window, screen, area, region=WINDOW)`; the fit is cached per `(screen, area, width, height, resolution_x, resolution_y, camera)` in `_CAMERA_FIT`, so it runs once and again only when the area resizes or the resolution changes. Re-fit triggers: msgbus on `RenderSettings.resolution_x` / `resolution_y`, the existing `Window.workspace` / region-flag msgbus, `load_post`, and a 0.5 s GUI frame-watch timer that notices the area size changing. Headless (`-b`) sets the flags only (the operator polls false there).
- **Surround colour (item 2):** tested first whether the area outside the camera frame can be coloured without the theme. It cannot: `view3d.render_border` only restricts the render region, and the viewport background (world or theme gradient) sits behind the render inside the frame. So `theme.view_3d.camera_passepartout` is used, allowed by the PROJECT RULE **only while the Studio workspace is active**: `ui/surround.py` snapshots the user's own value once (`bpy.context.preferences.themes[0].view_3d.camera_passepartout`, default `(0,0,0)`) and restores it when the active workspace is not Studio (`Window.workspace` msgbus → `_workspace_changed` → `apply` → `surround.sync`), on Open in Blender, on `unregister` (add-on disabled) and on quit (`exit_pre`, before Blender saves preferences). Nothing is written to user preferences.
- **The four colours are Blender's own**, documented in `ui/surround.py` (theme colours in RNA are sRGB byte / 255 — confirmed: the built-in default theme's viewport gradient reads back as 61/255 and 48/255): **White** = bundled `Blender_Light.xml` ThemeSpaceGradient `text_hi=#ffffff` (1.0); **Light grey** = bundled `Blender_Light.xml` ThemeView3D space gradients `gradient`/`high_gradient=#646464` (100/255 = 0.392157); **Dark grey** = built-in default dark theme (`Blender_Dark.xml` is empty) ThemeView3D space gradients `gradient=(0.1882353, 0.1882353, 0.1882353)` = `#303030` (48/255), the default 3D Viewport background grey; **Black** = `Blender_Light.xml` ThemeView3D `camera_passepartout=#000000` (also the default theme's value, 0.0). The palette is stored as single grey levels, so no RGB(A) or hex literal is added to `addon/` (criterion 2).
- **Setting and UI:** `scene.plinth.surround` is a plain `EnumProperty` on `PLINTH_PG_scene` (items White, Light grey, Dark grey, Black; default `DARK_GREY`), shown as a native `layout.prop` row in `PLINTH_PT_surround` ("Studio Camera", `PROPERTIES` / `WINDOW` / `bl_context='scene'`), which polls true only while the Studio workspace is active. The Studio template's startup already stores `scene.plinth`; reading or drawing the surround never instantiates `scene.plinth` on an ordinary file (`fd85a4a`, `plinth_props.stored_plinth_group` check).
- **Displayed values:** the viewport draws the surround through its colour management, so the theme value 0.1882353 appears as `(51, 51, 51)` in the 5.2.2 GUI screenshot, White as `(254, 254, 254)` and Black as `(0, 0, 0)`; the sample pixels are outside the 16:9 camera frame.
- **5.2.2 notes:** the Viewport Overlays "Passepartout" toggle (`space.overlay.show_camera_passepartout`) must be True for the area outside the camera frame to be drawn at all; `camera.data.show_passepartout` / `passepartout_alpha` alone drew nothing in RENDERED mode, and `studio_shell._apply_space_studio` used to turn that overlay flag off (now left on, owned by the camera-frame contract). Headless Blender cannot change `window.workspace` (assigning it is ignored in `-b`), so the probe switches the active workspace with `bpy.context.temp_override(workspace=...)`, which is how Blender's own context exposes the selected workspace; `ui/surround.py` reads `bpy.context.workspace` first for that reason. GUI screenshots of theme changes must be taken in a later timer tick after Blender's event loop has repainted the tagged areas (`tools/take_camera_frame_shots.py` waits 2 s per step); `wm.redraw_timer` alone returned the previous frame.

## The 51 nitpicks (`build-plan/reviews/UI-nitpicks.md`), status after Step A

"Fixed in step A" means the Step A change is in this branch; later steps (B–F) pick up the controls that moved into native panels.

| # | Issue (short) | Status after Step A |
|---|---|---|
| 1 | Painted imitations of Blender widgets | **Fixed in step A** — painting deleted (`studio_draw.py`, `library_panel.py`, `theme.py`); columns are real Blender editors |
| 2 | Region toggle arrows on area edges | **Fixed in step A** — `show_regions_visibility_toggle=False` in Studio + explicit region contract |
| 3 | Ghost 3D geometry through panels | **Fixed in step A** — no hidden 3D views under panels; one `VIEW_3D` |
| 4 | Scene tree in the Library column | **Fixed in step A** — Outliner top right; Library is `ASSETS` |
| 5 | "All assets (132)" double count | Painted listing removed in step A; 66-count Asset Browser test in **step B** |
| 6 | Catalog tree cut off after Paint | Painted tree removed in step A; native catalog tree in **step B** |
| 7 | Thumbnail grid shows only 6 items, no scroll | Painted grid removed in step A; native Asset Browser grid in **step B** |
| 8 | Redundant "Plinth Finishes > Finishes" nesting | **Step B** (catalog layout) |
| 9 | Tabs don't match categories; arrow overlap | Painted tabs removed in step A; category row in **step B** |
| 10 | Unclear "Folders" button | **Fixed in step A** — painted control gone; Blender's catalog toggle |
| 11 | Custom "Size 72px" slider | **Fixed in step A** — painted control gone; Blender's Display popover |
| 12 | "Save to My Finishes" bar | Bar gone in step A; moves to Material tab in **step C** |
| 13 | Painted star on thumbnails | Painting gone in step A; asset tag/filter in **step B** |
| 14 | Unlabelled refresh button | **Fixed in step A** — painted button gone; Blender's View menu refresh |
| 15 | Preview scene framing cropped / emissive flat | **Remains** — Stage 03 preview tool, not a Stage 01b UI change |
| 16 | Painted circle/square eye/select toggles | **Fixed in step A** — Outliner's own hide/select columns via the contract |
| 17 | No type icons or hierarchy | **Fixed in step A** — native Outliner |
| 18 | Product parts cut off, no scroll | **Fixed in step A** — native Outliner scroll |
| 19 | Studio rig mixed with camera; no Model/Cameras/Studio collections | **Step C** (Outliner collections on import/preset) |
| 20 | Painted HUD box overlaps "Rendering Done" | **Fixed in step A** — HUD painting deleted, Blender's own engine info shows; device/EV labels in **step D** |
| 21 | EV formats disagree | Painted HUD gone in step A; one native exposure display in **step C/D** |
| 22 | No sample progress while running | **Fixed in step A** — painted HUD gone, native samples/time text visible |
| 23 | Not looking through the camera | **Fixed in step A camera frame** (`c7f4827`): the Studio VIEW_3D is always in camera view, fitted to the region with `view3d.view_center_camera`, `camera.data.show_passepartout=True`, `passepartout_alpha=1.0` and `overlay.show_camera_passepartout=True` (flat surround at the shot's own aspect ratio); the Surround setting chooses White / Light grey / Dark grey / Black |
| 24 | Hard floor horizon / reflection bands | **Remains** — Stage 05b environment rig / ground size |
| 25 | Painted Home/zoom buttons overlap and clip | Painted navigation removed in step A; Blender's own navigation gizmo in **step D** (Plinth's Gizmo `PLINTH_GGT_navigation` is a real viewport gizmo, still present until then) |
| 26 | No undo/redo buttons in the top bar | **Step D** (top bar) |
| 27 | Viewport region arrows at left/right edges | **Fixed in step A** — `show_regions_visibility_toggle=False` in Studio |
| 28 | Two big stacked Inspector titles | Painted Inspector gone in step A; native collapsible panel headers return with the Project tabs in **step C** |
| 29 | "Scene / Output" sub-header clipped | **Fixed in step A** — painted Inspector removed |
| 30 | Custom blue slider fill / row height | Painted Inspector gone in step A; native `layout.prop(slider=True)` controls in **steps C–D** |
| 31 | Two rows per light, toggle far from slider | **Step C** (Lighting tab lights `UIList`) |
| 32 | Flat grey checkboxes with no tick | Painted checkboxes gone in step A; native checkboxes in **step C** |
| 33 | Light names disagree (Back/Fill/Key/Rim vs object names) | **Step C** (one name from the Outliner object) |
| 34 | Backdrop negative EV slider draws no fill | Painted slider gone in step A; native slider with soft range in **step C** |
| 35 | Exposure / white balance / view transform lumped under Scene | **Step C** (Image tab) |
| 36 | Per-light Size / Kelvin / Spread hidden until viewport select | **Step C** (expandable light rows) |
| 37 | Lower half of Inspector empty; Camera/Environment/Image have no home | **Step C** (six Project tabs) |
| 38 | 130-px Shots/Variants strip with dead buttons | **Fixed in step A** — no bottom strip; the Studio screen has four editors only |
| 39 | No project name in the top bar | **Step D** |
| 40 | Top-bar menus and tools share one row | **Step D** (tools move to the VIEW_3D header strip) |
| 41 | Unclear "Search" button | Native `wm.search_menu` operator is already used in the top bar (step A clean-up); full top bar in **step D** |
| 42 | Render button runs into the right edge | **Step D** (right padding) |
| 43 | No workspace switcher on main | **Step E** (Studio, Graph, Present + Layout dropdown) |
| 44 | 8–10 px gaps / double border | **Fixed in step A** — real Blender editors with Blender's own area borders |
| 45 | Bryn runs 5.2.2 while the plan/CI pin 5.2.6 | **Recorded in this handback** (5.2.2 vs 5.2.6 notes); CI stays on the pin, screenshots are 5.2.2; PM decision pending |
| 46 | Four live 3D views | **Fixed in step A** — exactly one `VIEW_3D` per Studio screen (contract + test) |
| 47 | Painted drop toast / drag label | **Fixed in step A** — `_draw_toast` / `_draw_drag_label` deleted with the painting; Blender's own drag/report used |
| 48 | N-panel sidebar leaks Blender tabs, third-party add-ons and "Plinth" | **Fixed in step A** — `show_region_ui=False` + contract/msgbus, N/T/Ctrl+]/Ctrl+Alt+Space locked in Studio, `use_filter_by_owner` with Plinth + cycles owner ids, `PLINTH_PT_hello` removed, 3D sidebar panels unregistered while Studio is active |
| 49 | Ghost backdrop plane behind Library / Scene tree / Inspector | **Fixed in step A** — no painted panels over 3D views; only the centre is a 3D view |
| 50 | Textures tab dead end | Painted tab gone in step A; Textured becomes a `Materials` catalog in **step B** |
| 51 | HUD text clips against Blender's text | **Fixed in step A** — custom HUD box removed (same as #20) |

## What I built (Step A, ≤10 bullets)

- Deleted the painted Studio UI: `ui/theme.py`, `ui/library_panel.py`, the panel/toast/HUD/banner painting in `ui/studio_draw.py`, `plinth.inspector_input` and `PLINTH_PT_hello`; the remaining `studio_draw.py` helpers are geometry/scene helpers with no drawing.
- Rebuilt `startup.blend` (`tools/make_startup.py`) as four real editors: Library placeholder (left, full height), one centre `VIEW_3D`, Scene Outliner (top 35% right), Properties below; no bottom strip.
- Wrote `ui/screen_contract.py`: `AREA_TABLE` from layout-spec §1.1 as data, `apply(screen)` sets every `show_region_*` flag, editor type and settings; called on activation, `load_post`, workspace change, Back to Studio and centre-view region-flag msgbus changes; hides Properties `NAVIGATION_BAR`.
- Added the Studio Properties panel whitelist (`ui/panel_whitelist.py`) through `bl_app_override`'s class filter; stock and third-party panels return on Open in Blender.
- Restricted Plinth workspaces to their own owner ids (`bl_ext…plinth`, `cycles`) with `use_filter_by_owner=True`.
- Locked TAB/N/T/Ctrl+]/Ctrl+Alt+Space in the Studio 3D View (`plinth.studio_locked`), left Ctrl+Space alone, and made Plinth's Asset Shelf `poll()` False in Studio.
- Routed every header/menu append through idempotent `ui/draw_hooks.py`; header replacements are restored on teardown.
- Applied the Studio-only layout preferences (`show_regions_visibility_toggle`/`show_corner_split` off, `use_region_overlap` on) and restored them outside Studio.
- Added `tests/unit/test_stage01b_style.py` (criterion 2 + draw-hook idempotency), `tests/blender/test_12_screen_contract.py` + `probe_screen_contract.py` (criterion 3), and extended `probe_studio.py` for criterion 5; replaced the old single-`VIEW_3D` asserts in `probe_finishes.py` and `plinth_eevee_probe.py` with new-layout / no-painted-banner asserts.
- Added `tools/take_stage01b_a_shots.py` and the Step A gate screenshots (`A-screen.png`, `A-keys.png`) taken in the 5.2.2 GUI.
- Camera frame (`c7f4827`, `fd85a4a`): `ui/screen_contract.py` always looks through the scene camera, fitted with `view3d.view_center_camera`, `camera.data.show_passepartout=True`, `passepartout_alpha=1.0` and `overlay.show_camera_passepartout=True`, re-fitting on area resize (frame-watch timer) and resolution change (msgbus on `render.resolution_x/y`); `ui/surround.py` adds the White / Light grey / Dark grey / Black Surround (`scene.plinth.surround`, native row in the Studio Camera Properties panel), coloured with Blender's own theme values only while the Studio workspace is active and restored on leaving Studio, disabling the add-on and quit; `tests/blender/test_13_camera_frame.py` + `probe_camera_frame.py` (camera view, passepartout on at alpha 1, the four colours, restore after leaving Studio / quit / disable, criterion 8 theme snapshot at `--factory-startup`); `tools/take_camera_frame_shots.py` takes `A-screen.png`, `A-surround-white.png`, `A-surround-black.png`.

## Deviations from the prompt and why

- **Library catalog tree hidden by default:** layout-spec §1.1 lists the Library's `TOOLS` region (catalog tree) as shown; PM review `STAGE-01b-v3-A-review.md` item 1 asks for it hidden so the 300 px Library column shows full thumbnail columns. `screen_contract.py` now sets `show_region_toolbar=False` (`TOOLS` hidden); Blender's own **Catalog** toggle in the Asset Browser header can still open the tree. The screen geometry is unchanged: `tools/make_startup.py` splits with `LEFT_FRACTION = 300/1440` and `RIGHT_FRACTION = 340/1440` (spec §1), and the 5.2.2 GUI logs the Library area as `w 593` backing px of a 2880-px window (= 296.5 pt; the 3.5 pt is Blender's area border), centre `w 1593`, right column `w 672`.
- **Screen contract asset reference on the Library area:** Step A's contract sets `params.asset_library_reference='Plinth Finishes'`, which is Stage 04's `.blend` library entry. The catalog tree stays empty until Step B registers the folder and the `Materials/<family>` catalogs (see [Catalog tree finding (Step B)](#catalog-tree-finding-step-b)).
- **Window height:** a 1440×900-point window cannot be created on this 1512×982 display (macOS clamps usable height to 829 pt). The saved PNGs are 2880×1658 pixels, above 1440×900; width is exactly 1440 pt.
- **N/T/Ctrl+] proof:** real CoreGraphics key events are posted from `tools/take_stage01b_a_shots.py`; the script refuses to claim success silently (log records `front=Blender after=Blender` per key and prints the centre view's region flags and widths before/after each key).
- **Version-pin test on 5.2.2:** left failing on Bryn's 5.2.2 as designed; CI and 5.2.6 are green.

## Known issues / not done (Step A boundary)

- Steps B–F are not started: Library asset browser content/category row/drops (B), Project tabs and native Plinth panels (C), toolbar strip/HUD-free top bar (D), Graph/Present workspaces (E), icons/splash/docs (F).
- **Catalog tree shows only All / Unassigned** — Step B: the catalog file and asset catalog ids are present and valid; the `Plinth Finishes` asset-library entry is registered at the `.blend` file rather than a folder (see [Catalog tree finding (Step B)](#catalog-tree-finding-step-b)).
- **Preview samples 1024 is heavy for a live viewport** (PM review item 3): Step D sets a sensible preview sample count.
- `ui/icons.py` does not exist yet (Step F); criterion 10 is open.
- `normal-blender.png` is not retaken yet (criterion 9 partial); the runtime factory-default theme check is now in `tests/blender/test_13_camera_frame.py` (criterion 8).
- Stage 04/05 drop tests still use the old Library panel path in `tests/blender/gui/gui_stage04.py` (a hand-run GUI script, not part of `make test`); Step B rewrites it through the drop adapter.


## Test output (local, pinned Blender 5.2.6)

`make test-unit` (repo `.venv/bin/python`; OCP not installed in this dev venv):
```
tests/unit/test_stage05_lighting.py ...............                      [ 95%]
tests/unit/test_vendor_notices.py ......                                 [100%]

=========================== short test summary info ============================
SKIPPED [1] tests/unit/test_stage02_ocp.py:31: could not import 'OCP'
======================== 139 passed, 1 skipped in 1.24s ========================
```

`make test-blender` (pinned 5.2.6, `BLENDER=~/.cache/plinth/blender/blender-5.2.6-macos-arm64/Blender.app/Contents/MacOS/Blender`, `PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python`), last 40 lines:
```
[library] LIBRARY_RULES_OK [('Bracket', 'aluminium_bead_blast'), ('Insert', 'aluminium_bead_blast')]
[library] LIBRARY_FOREIGN_OK ['Stock Vinyl'] dropped 5x once; rule target applied
[library] LIBRARY_MY_FINISHES_OK Black Matte Plastic.blend nodes 2 links 1 groups ['PL_Type_Plastic.007']
[library] LIBRARY_STOCK_ROUNDTRIP_OK Custom finish → Open graph #7CAAE7
[library] LIBRARY_PROBE_OK
PASSED test_11_library_rules::test_library_rules_probe (5.63s)
[lighting] LIGHTING_ASSETS_OK
[lighting] LIGHTING_LIBRARY_TAB_OK
[lighting] LIGHTING_APPLY_OK
[lighting] LIGHTING_GROUND_OK
[lighting] LIGHTING_LIGHTMIX_OK
[lighting] LIGHTING_TONE_INSPECTOR_OK
[lighting] LIGHTING_CYCLORAMA_OK
[lighting] LIGHTING_BACKDROP_OK clean_white
[lighting] LIGHTING_BACKDROP_OK soft_grey
[lighting] LIGHTING_BACKDROP_OK dark_dramatic
[lighting] LIGHTING_BACKDROP_OK gradient_sweep
[lighting] LIGHTING_BACKDROP_OK high_key_ecommerce
[lighting] LIGHTING_BACKDROP_OK glossy_product
[lighting] LIGHTING_BACKDROP_ALL_OK
[lighting] LIGHTING_LOOK clean_white top=0.838 bottom=0.849
[lighting] LIGHTING_LOOK soft_grey top=0.398 bottom=0.546
[lighting] LIGHTING_LOOK dark_dramatic top=0.000 bottom=0.211
[lighting] LIGHTING_LOOK gradient_sweep top=0.279 bottom=0.618
[lighting] LIGHTING_LOOK high_key_ecommerce top=0.952 bottom=0.942
[lighting] LIGHTING_LOOK glossy_product top=0.003 bottom=0.135
[lighting] LIGHTING_LOOKS_OK
[lighting] LIGHTING_GIZMO_SCROLL_UI_OK
[lighting] LIGHTING_HIGHLIGHT_OK
[lighting] LIGHTING_PROBE_OK
[lighting] Softbox size/aim Gizmo registered; 12 Studio keymap items (H Place Highlight, wheel EV, Ctrl+wheel size, ...)
[lighting] place highlight: sphere rendered peak 0.23% median, coarse sphere 0.34% interpolated vs 5.17% face-normal baseline
PASSED test_11_lighting::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight (47.22s)
[lighting] camera backdrop: max sRGB error 0.0082
PASSED test_11_lighting::test_camera_sees_the_designed_backdrop_not_the_hdri (0.00s)
[lighting] background luminance: Dark dramatic 0.001 (< 0.10), High-key 0.952 (> 0.88), Gradient sweep 0.618 -> 0.279
PASSED test_11_lighting::test_dark_dramatic_is_dark_and_high_key_is_bright (0.00s)
[lighting] stock compat: native rig (3 area lights, 4 light groups, packed Backdrop, LightMix compositor) renders the same; MAE=0.0000% p99=0.0000%, 4 LightMix EXR passes written in stock Blender
PASSED test_11_lighting::test_lighting_rig_is_native_and_renders_the_same_in_stock_blender (3.76s)
PASSED test_12_screen_contract::test_screen_contract_areas_regions_and_region_toggles (0.53s)
[plinth-suite] 53 passed, 0 failed
[plinth-harness] OK
```

Bryn's Blender 5.2.2 (`BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`): **52 passed, 1 failed** — `FAILED test_01_environment::test_blender_version_matches_tools_pin` ("Blender 5.2.2 LTS does not match tools/BLENDER_VERSION 5.2.6"), the expected 5.2.2 difference recorded above.

PM review fix-up re-run (21 Dec, after hiding the Library catalog tree and updating the probes): `make test-unit` 139 passed, 1 skipped; pinned 5.2.6 `make test-blender` **53 passed, 0 failed** (`[plinth-suite] 53 passed, 0 failed` / `[plinth-harness] OK`); Blender 5.2.2 `make test-blender` **52 passed, 1 failed** (only `test_01_environment::test_blender_version_matches_tools_pin`). `test_05_studio::test_fresh_install_studio_shell_probe`, `test_12_screen_contract::test_screen_contract_areas_regions_and_region_toggles` and `test_04_startup` all PASSED on both versions. `make lint` passed (ruff, mypy, REUSE, notices).

Camera-frame run (21 Dec, commits `c7f4827` + `fd85a4a`, `make test-unit`: **139 passed, 1 skipped**; Blender **5.2.2** `BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`: **53 passed, 1 failed** — only `FAILED test_01_environment::test_blender_version_matches_tools_pin`, the expected 5.2.2-vs-5.2.6 pin; `PASSED test_13_camera_frame::test_camera_view_passepartout_surround_and_theme_restore (0.58s)`, `PASSED test_12_screen_contract::test_screen_contract_areas_regions_and_region_toggles (0.58s)`, `PASSED test_06_file_compat::test_save_hook_adds_factory_layout_when_missing (2.61s)` after `fd85a4a` stopped the surround reading `scene.plinth` on ordinary files; `[plinth-suite] 53 passed, 1 failed`). `make lint` (ruff, mypy, REUSE lint, notices check) passed. Note the Makefile's variable is `BLENDER`, so `PLINTH_BLENDER=... make test-blender` alone ran the fetched 5.2.6; the command above sets both.

Step B run (21 Dec, commits `2bc8d8f` + `88ba4a1` + `f958673` + `c74d904`): `make test-unit` **140 passed, 1 skipped** (adds `test_stage03_finishes.py::test_asset_browser_lists_66_finishes_once_never_132`); `make lint` (ruff, mypy, REUSE lint, notices check) passed. Pinned **5.2.6** `BLENDER=~/.cache/plinth/blender/blender-5.2.6-macos-arm64/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`: **54 passed, 0 failed** (`[plinth-suite] 54 passed, 0 failed` / `[plinth-harness] OK`), including `[library] LIBRARY_REGISTERED 66 finishes; 9 folders; search 0.09 ms`, `LIBRARY_SHELF_DRAG_OK replace/linked/unique via wm.plinth_ui.drop_mode + plinth.asset_drag`, `LIBRARY_NATIVE_DROPS_OK replace/linked/unique material drops + soft_grey preset collection`, `LIBRARY_PROBE_OK`, `PASSED test_11_library_rules::test_library_rules_probe (4.79s)`, `[lighting] LIGHTING_PROBE_OK`, `PASSED test_11_lighting::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight (50.11s)`. Bryn's **5.2.2** (`BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`): **53 passed, 1 failed** — only `FAILED test_01_environment::test_blender_version_matches_tools_pin` (the expected 5.2.2-vs-5.2.6 pin); `[library] LIBRARY_NATIVE_DROPS_OK ...`, `LIBRARY_PROBE_OK`, `PASSED test_11_library_rules::test_library_rules_probe (4.55s)`, `[lighting] LIGHTING_PROBE_OK`, `PASSED test_11_lighting::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight (47.46s)` all pass on 5.2.2. GUI (5.2.2, not part of `make test`): `tools/take_stage01b_b_shots.py` → `STAGE01B_B_SHOTS_OK`; `/tmp/gui_handler_check.py` → `HANDLER_CHECK_OK` (native-drop handler, three modes, preset collection, undo behaviour above).

Step B PM-review fix-up run (21 Dec, commits `69eae98` + `b4a156b` + `f9cecbb`): `make test-unit` (`.venv/bin/python -m pytest tests/unit`) **140 passed, 1 skipped**; `make lint` (ruff, mypy, REUSE lint, notices check) passed — ruff flagged `zip()` without `strict=` in the new category loop, fixed with `strict=True`. Bryn's **5.2.2** (`BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`, log `/tmp/stage01b_b_fix_testblender.log`): **53 passed, 1 failed** — only `FAILED test_01_environment::test_blender_version_matches_tools_pin` (the expected 5.2.2-vs-5.2.6 pin); `[library] LIBRARY_PROBE_OK`, `LIBRARY_NATIVE_DROPS_OK replace/linked/unique material drops + soft_grey preset collection`, `PASSED test_11_library_rules::test_library_rules_probe (4.44s)`, `[lighting] LIGHTING_PROBE_OK`, `PASSED test_11_lighting::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight (47.25s)`, `PASSED test_12_screen_contract::test_screen_contract_areas_regions_and_region_toggles (0.52s)`, `[plinth-suite] 53 passed, 1 failed`. GUI (5.2.2, not part of `make test`): `tools/take_stage01b_b_shots.py` → `STAGE01B_B_SHOTS_OK` (`/tmp/stage01b_b_shots_fix3.log`); `/tmp/check_header_400.py` → `CHECK_400_DONE` (`/tmp/check_header_400.log`).

B fix-up 4 run (21 Dec, commit `7ea7d52` — full-width icon-only category buttons, **Drop applies to** in the Display popover): `make test-unit` (`.venv/bin/python -m pytest tests/unit`) **140 passed, 1 skipped**; `make lint` (ruff, mypy, REUSE lint, notices check) **passed**. `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender make test-blender` with `PLINTH_WORKER_PYTHON=<repo>/.worker-venv/bin/python` (the Makefile variable is `BLENDER`, so this ran the pinned **5.2.6**; without `PLINTH_WORKER_PYTHON` the CAD-worker tests fail with "Plinth's CAD worker is not installed", an environment setting, not a code failure): **54 passed, 0 failed** (`[plinth-suite] 54 passed, 0 failed` / `[plinth-harness] OK`, log `/tmp/blender_final2.log`), including `[library] LIBRARY_PROBE_OK`, `LIBRARY_NATIVE_DROPS_OK replace/linked/unique material drops + soft_grey preset collection`, `PASSED test_11_library_rules::test_library_rules_probe`, `PASSED test_12_screen_contract::test_screen_contract_areas_regions_and_region_toggles`, `PASSED test_13_camera_frame::test_camera_view_passepartout_surround_and_theme_restore`. Bryn's **5.2.2** (`BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=<repo>/.worker-venv/bin/python make test-blender`, log `/tmp/blender_522_final.log`): **53 passed, 1 failed** — only `FAILED test_01_environment::test_blender_version_matches_tools_pin` (the expected 5.2.2-vs-5.2.6 pin; `[plinth-suite] 53 passed, 1 failed`). GUI (5.2.2, not part of `make test`): `tools/take_stage01b_b_shots.py` → `STAGE01B_B_SHOTS_OK` (`/tmp/stage01b_b_shots_fix4.log`); `/tmp/check_header_400.py` → `CHECK_400_DONE` (`/tmp/check_header_400.log`); `/tmp/probe_display_popover.py` → `EXTRA_CALLS [('separator',), ('label', 'Drop applies to'), ('prop', 'PLINTH_PG_ui', 'drop_mode', {'expand': True})]` (`/tmp/display_popover.log`).

## Screenshots (handback/img/STAGE-01b/)

- `A-screen.png` — re-taken 21 Dec 18:52 in Blender 5.2.2, splash off, 2880×1658 (1440×829 pt ×2): Asset Browser Library left (Plinth Finishes selected, catalog tree hidden, 300 px column per spec §1, thumbnail display `display_size 96` with **two columns of full names**: Anodised Black/Blue, Anodised Red/Silver, Bead-blasted Aluminium / Black Gloss Plastic, Black Matte Plastic / Black Rubber, Black Satin Plastic / Black Soft-touch), one RENDERED camera 3D view centre, Outliner top right, Properties below. Capture log (`/tmp/stage01b_a_shots.log`):
  ```
  AREA VIEW_3D VIEW_3D x 604 y 5 w 1593 h 1600 ... shading RENDERED perspective CAMERA ...
  AREA FILE_BROWSER ASSETS x 4 y 5 w 593 h 1600 library Plinth Finishes display THUMBNAIL display_size 96 show_ui False show_toolbar False ... regions [('HEADER', 593, 52), ('TOOLS', 1, 1), ('UI', 1, 1), ('EXECUTE', 1, 1), ('TOOL_PROPS', 1, 1), ('WINDOW', 593, 1548)]
  AREA PROPERTIES PROPERTIES x 2204 y 5 w 672 h 1037 ... regions [('HEADER', 672, 52), ('NAVIGATION_BAR', 1, 1), ('WINDOW', 672, 985)]
  AREA OUTLINER OUTLINER x 2204 y 1049 w 672 h 556 ... regions [('HEADER', 672, 52), ('WINDOW', 672, 504)]
  ```
  (`TOOLS` width 1 = hidden, so the grid has the full 593 backing px = 296.5 pt of the Library area; at 2× Retina that is the spec's 300 px column inside Blender's area border.)
- `A-keys.png` — unchanged from the 18:22 run: same window after real N, T and Ctrl+] presses in the viewport, with the event log quoted here (the screen was locked during the 18:52 re-take, so the genuine earlier capture is kept):
  ```
  WINDOW_BOUNDS 20 33 1440 861
  VIEW3D_CENTRE area 604 5 1593 1600 win 20 0 1440 829 scale 2.0 1.941 global 720.25 479.24238657551274
  BEFORE_KEY_0 ui False toolbar False tool_header False asset_shelf False shading RENDERED perspective CAMERA regions [('HEADER', 1593, 52), ('TOOL_HEADER', 1, 1), ('ASSET_SHELF', 1, 1), ('ASSET_SHELF_HEADER', 1, 1), ('TOOLS', 1, 1), ('UI', 1, 1), ('HUD', 1, 1), ('WINDOW', 1593, 1600)]
  KEY N 0 KEY_SENT front=Blender after=Blender
  BEFORE_KEY_1 ui False toolbar False tool_header False asset_shelf False shading RENDERED perspective CAMERA regions [('HEADER', 1593, 52), ('TOOL_HEADER', 1, 1), ('ASSET_SHELF', 1, 1), ('ASSET_SHELF_HEADER', 1, 1), ('TOOLS', 1, 1), ('UI', 1, 1), ('HUD', 1, 1), ('WINDOW', 1593, 1600)]
  KEY T 0 KEY_SENT front=Blender after=Blender
  BEFORE_KEY_2 ui False toolbar False tool_header False asset_shelf False shading RENDERED perspective CAMERA regions [('HEADER', 1593, 52), ('TOOL_HEADER', 1, 1), ('ASSET_SHELF', 1, 1), ('ASSET_SHELF_HEADER', 1, 1), ('TOOLS', 1, 1), ('UI', 1, 1), ('HUD', 1, 1), ('WINDOW', 1593, 1600)]
  KEY Ctrl+] 0 KEY_SENT front=Blender after=Blender
  BEFORE_KEY_3 ui False toolbar False tool_header False asset_shelf False shading RENDERED perspective CAMERA regions [('HEADER', 1593, 52), ('TOOL_HEADER', 1, 1), ('ASSET_SHELF', 1, 1), ('ASSET_SHELF_HEADER', 1, 1), ('TOOLS', 1, 1), ('UI', 1, 1), ('HUD', 1, 1), ('WINDOW', 1593, 1600)]
  AFTER_KEYS
  AFTER_KEYS ui False toolbar False tool_header False asset_shelf False shading RENDERED perspective CAMERA regions [('HEADER', 1593, 52), ('TOOL_HEADER', 1, 1), ('ASSET_SHELF', 1, 1), ('ASSET_SHELF_HEADER', 1, 1), ('TOOLS', 1, 1), ('UI', 1, 1), ('HUD', 1, 1), ('WINDOW', 1593, 1600)]
  ```
  Keys sent: N, T, Ctrl+] (`KEY_SENT front=Blender after=Blender` for each). Centre view's UI, toolbar (T shelf), tool header and asset shelf stay `False`; `TOOLS`, `TOOL_HEADER`, `UI`, `ASSET_SHELF`, `ASSET_SHELF_HEADER` regions stay width/height 1 (hidden); `HEADER` 1593×52 and `WINDOW` 1593×1600 unchanged, perspective still `CAMERA`, `RENDERED`.
- `A-screen.png` **camera frame re-take** (21 Dec 19:5x, Blender 5.2.2 GUI, `--window-geometry 20 40 1440 900`, splash off, 2880×1658) plus `A-surround-white.png` and `A-surround-black.png`, saved by `tools/take_camera_frame_shots.py` (log `/tmp/stage01b_camera_frame_shots.log`):
  ```
  WINDOW 20 0 1440 829
  DARK_GREY workspace Studio perspective CAMERA camera_zoom 28.945838928222656 show_passepartout True passepartout_alpha 1.0 surround DARK_GREY theme_camera_passepartout (0.1882353127002716, 0.1882353127002716, 0.1882353127002716) resolution (1920, 1080)
  SHOT A-screen.png {'FINISHED'} 2478778
  WHITE ... surround WHITE theme_camera_passepartout (1.0, 1.0, 1.0)
  SHOT A-surround-white.png {'FINISHED'} 2543253
  BLACK ... surround BLACK theme_camera_passepartout (0.0, 0.0, 0.0)
  SHOT A-surround-black.png {'FINISHED'} 2056428
  CAMERA_FRAME_SHOTS_OK
  ```
  Sampled PNG pixels 200 px from the top of the viewport (outside the 16:9 camera frame, whose top edge is at y=405): `A-screen.png` `(51, 51, 51)`, `A-surround-white.png` `(254, 254, 254)`, `A-surround-black.png` `(0, 0, 0)`; the product render in the centre is identical in all three (`(193, 218, 233)` at its highlight).

- **Step B gate shots** (`B-library-materials.png`, `B-header.png`, `B-library-catalogs.png`, `B-library-lighting.png`, `B-drop-before.png`, `B-drop-after.png`), **re-taken after the PM review fix-up 2** 21 Dec in Blender **5.2.2** GUI (`/Applications/Blender.app/Contents/MacOS/Blender --factory-startup --window-geometry 20 40 1440 900 --python tools/take_stage01b_b_shots.py`, `BLENDER_USER_RESOURCES=/tmp/plinth-user`), 2880×1658 each (`B-header.png` 1186×104), splash off. Log (`/tmp/stage01b_b_shots_fix4.log`, taken with the full-icon category row and **Drop applies to** in the Display popover, ends `STAGE01B_B_SHOTS_OK`):
  ```
  AREA FILE_BROWSER ASSETS x 4 y 5 w 593 h 1600 regions [('HEADER', 593, 52), ('TOOLS', 1, 1), ('UI', 1, 1), ('EXECUTE', 1, 1), ('TOOL_PROPS', 1, 1), ('WINDOW', 593, 1548)]
  SET_CATEGORY MATERIALS
  SELECT_PLASTICS True
  PARAMS_MATERIALS ... catalog 5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e01 ... id_filter {'material': True} ... category MATERIALS drop_mode replace
  SHOT B-library-materials.png {'FINISHED'} 2466761
  HEADER_WIDGETS B-library-materials.png {'right_edge': 597, 'area_width': 593, 'runs': [[20, 447], [453, 480], [492, 504], [510, 591]], 'last_ink': 591, 'margin_px': 6, 'fits': True}
  HEADER_CROP B-header.png 1186 104 14455
  PARAMS_CATALOGS ... catalog 5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e01 ... id_filter {'material': True} ... category MATERIALS drop_mode replace
  SHOT B-library-catalogs.png {'FINISHED'} 2144472
  HEADER_WIDGETS B-library-catalogs.png {'right_edge': 597, 'area_width': 593, 'runs': [[20, 447], [453, 480], [492, 504], [510, 591]], 'last_ink': 591, 'margin_px': 6, 'fits': True}
  SET_CATEGORY LIGHTING
  PARAMS_LIGHTING ... catalog 7f3a1c20-5b6d-4e8a-9c01-2d4e6f8a0000 ... id_filter {'group': True} ... category LIGHTING drop_mode replace
  SHOT B-library-lighting.png {'FINISHED'} 2269031
  HEADER_WIDGETS B-library-lighting.png {'right_edge': 597, 'area_width': 593, 'runs': [[20, 447], [453, 480], [492, 504], [510, 591]], 'last_ink': 591, 'margin_px': 6, 'fits': True}
  SET_CATEGORY MATERIALS
  PARAMS_DROP_BEFORE ... catalog 5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e01 ... id_filter {'material': True} ... category MATERIALS drop_mode replace
  BEFORE_SLOTS [('Speaker Shell', 'Speaker Shell')]
  SHOT B-drop-before.png {'FINISHED'} 2469196
  HEADER_WIDGETS B-drop-before.png {'right_edge': 597, 'area_width': 593, 'runs': [[20, 447], [453, 480], [492, 504], [510, 591]], 'last_ink': 591, 'margin_px': 6, 'fits': True}
  DROP_SUMMARY {'mode': 'replace', 'source': 'plastic_red_gloss', 'material': 'Red Gloss Plastic', 'label': 'Red Gloss Plastic', 'target_part': 'Speaker Body', 'target_slot': 0, 'hit_location': [0.0, 0.0, 0.0], 'replaced_key': 'material:Speaker Shell', 'changed': [{'part': 'Speaker Body', 'slot': 0, 'material': 'Red Gloss Plastic', 'unique': False}], 'locked': ['Speaker Body'], 'toast': 'Dropped: Red Gloss Plastic', 'native': True, 'drop_mode': 'replace'}
  AFTER_SLOTS [('Red Gloss Plastic', 'Red Gloss Plastic')]
  AFTER_FINISH Red Gloss Plastic plastic_red_gloss True
  SHOT B-drop-after.png {'FINISHED'} 2476452
  HEADER_WIDGETS B-drop-after.png {'right_edge': 597, 'area_width': 593, 'runs': [[20, 447], [453, 480], [492, 504], [510, 591]], 'last_ink': 591, 'margin_px': 6, 'fits': True}
  STAGE01B_B_SHOTS_OK
  ```
  `B-library-materials.png` — Plinth Finishes, **Materials > Plastics** (`catalog 5c3d…e01`, `id_filter {'material': True}`), native thumbnail grid with real shader-ball previews; grid identity checked against the bundled thumbnails (`thumbnails/plastic_black_gloss.png`, `plastic_black_matte.png` match the first two cells). Header (pixel-measured on the PNG, band y 53–105, 2× zoom in `B-header.png`): library dropdown (icon x 30–57, arrow x 64–76) in x 20–82 · six **38-px** icon-only category buttons x 84–321, 2-px gaps, icons x 129–156 / 171–194 / 209–236 / 249–276 / 294–311 each inside its own button with ≥5 px padding, no overlap · search field x 324–445 with the complete **Search** placeholder x 376–442 · Display popover x 446–511 (image icon x 453–465 + dropdown arrow) · **Catalog** tree toggle x 512–549 · **Import** x 552–589 (tray/arrow icon x 558–583) — one row, no overlap, last ink x 591 = **6 px inside the 597-px area edge (`fits True`)**, no right-edge clip fade. `B-header.png` — the 1186×104 nearest-2× crop of just that header band (from `B-library-materials.png`; compared pixel-for-pixel with a PIL 2× crop: max difference 0). `B-library-catalogs.png` — the same Materials > Plastics view with Blender's catalog tree open. `B-library-lighting.png` — Lighting category (`catalog 7f3a…0000`, `id_filter {'group': True}`), the six preset collection assets (first cells match `lighting/clean_white.png`, `lighting/high_key_ecommerce.png`). `B-drop-before.png` / `B-drop-after.png` — Speaker Body before (material `Speaker Shell`) and after the drop adapter's `Red Gloss Plastic` (`plinth_finish_id plastic_red_gloss`, `plinth_finish_locked True`); the Library area is unchanged in the pair and the changes are confined to the centre 3D view's product region.
- **Header at a 400 px Library** (5.2.2 GUI, `/tmp/check_header_400.py`, log `/tmp/check_header_400.log`, ends `CHECK_400_DONE`, re-run with the full-icon header): `bpy.ops.screen.area_move(x=599, y=1205, delta=208)` widens the Library from 593 px (296.5 pt) to **801 px (400.5 pt)**; the same icon-only header row is unchanged (`runs [[20, 447], [453, 480], [492, 504], [510, 591]]`, `last_ink 591`, `margin_px 214`, `fits True`). Screenshot kept at `/tmp/B-library-400.png` (not a gate image).
- **Native drop handler check** (5.2.2 GUI, `/tmp/gui_handler_check.log`, ends `HANDLER_CHECK_OK`): live Studio window, real timers and depsgraph updates; the native drop end state is emulated (material appended + assigned) because a real Asset Browser drag cannot be scripted. Key lines:
  ```
  IS_STUDIO_MODE True
  T1_AFTER Speaker Body ('Red Gloss Plastic', 'plastic_red_gloss', False) locked True toast 'Dropped: Red Gloss Plastic'
  T1_AFTER_UNDO1 Speaker Body ('Red Gloss Plastic', 'plastic_red_gloss', False) locked True
  T1_AFTER_UNDO2 Speaker Body ('Speaker Shell', '', False) locked False original ('Speaker Shell', '', False)
  T2_AFTER Speaker Body ('White Gloss Plastic (unique)', 'plastic_white_gloss', True) locked True
  T2_AFTER_UNDO2 Speaker Body ('Speaker Shell', '', False) locked False copies []
  T3_AFTER Speaker Driver ('Black Matte Plastic', 'plastic_black_matte', False) locked True
  T3_AFTER Speaker Tweeter ('Black Matte Plastic', 'plastic_black_matte', False) locked True
  T3_RESTORED ['Speaker Driver', 'Speaker Tweeter'] Speaker Driver
  T4_RESTORED 1 undo press(es) for native_drop_material() called from a timer
  T4B_OPERATOR {'FINISHED'} {'slots': [('White Gloss Plastic', 'plastic_white_gloss', False)], 'locked': True}
  T4B_RESTORED 1 undo press(es) for plinth.drop_finish
  T5_AFTER [('Softbox Fill', 'clean_white'), ('Softbox Key', 'clean_white'), ('Softbox Top', 'clean_white')] world Backdrop – Clean white ground Ground
  UNDO_BEHAVIOUR native drop: replace undos 2 unique undos 2 linked undos 2 native_drop_material() undo presses 1 plinth.drop_finish undo presses 1
  HANDLER_CHECK_OK
  ```


## Polish pass from PM review notes (21 Dec)

Commits on `ui-v3`: `419d347` (Material percent values), `284cc5c` (Scene Part split rows),
`6ec304a` (Environment Backdrop label), `1c5c88b` (single Ground on preset apply),
`7ccaa1f` + `8f67641` (camera frame 5 % margin), `dab9da6` (re-taken shots), plus this handback
commit. All five items are done; nothing was stopped at the 22:20 cut-off.

1. **Material tab Finish percent values** — `ui/material_tab.py`: the finish-control proxy
   `FloatProperty` rows whose finish spec subtype is `PERCENTAGE` (Gloss, Coat, Clarity,
   Softness, Clearcoat, …) and the plain Principled `gloss` / `metallic` / `transmission` /
   `coat` rows now set `subtype="PERCENTAGE", precision=0`; values stay 0–100, so Gloss 70
   draws as **70 %** instead of `70.00`. `tests/blender/scripts/probe_project_tabs.py` asserts
   the proxy RNA subtype/precision for every percentage finish control (and the Environment
   label, item 3). Shot: `C-tab-material.png`.
2. **Scene tab Part rows** — `ui/scene_tab.py`: Size, Triangles, Finish and Original CAD
   colour now use the same `col.use_property_split = True` column as Name and Blender's own
   custom-row pattern (`split = col.split(factor=0.4); row = split.row();
   row.alignment = "RIGHT"; row.label(...)`, value in `split`), so the right-aligned label
   column and the value column line up with the Name row. Shot: `C-tab-scene.png`.
3. **Environment tab panel name** — `ui/environment_tab.py`: `PLINTH_PT_environment_settings`
   `bl_label` is now **Backdrop** (class idname, `world` context and `bl_order` 10 unchanged),
   so it is not confused with Blender's own `CYCLES_WORLD_PT_settings` ("Settings").
   `probe_project_tabs.py` asserts the label; the Environment shot log records
   `PANELCLS PLINTH_PT_environment_settings label Backdrop order 10`. Shot: `C-tab-environment.png`.
4. **Outliner showed "Ground" twice** — cause was **preset apply**, not the shot script or the
   startup file: `startup.blend` has no Ground object and `take_stage01b_c_shots.py` applies
   the preset once, but `ui/lighting_builder.py::ensure_ground_object` linked the appended
   preset's Ground into the scene master collection as well as its rig collection (because
   `apply_ground_settings` calls it without a preset), so the same object appeared twice in
   the Outliner (under **Clean white** and at the scene root). `ensure_ground_object` now links
   a Ground to the scene master collection only when it is not already linked in any scene
   collection (including `children_recursive`); the rig collection link is unchanged, and a
   preset apply leaves one Ground in its preset collection only. Test:
   `tests/blender/scripts/probe_lighting.py::check_preset_ground_once` applies `clean_white`
   twice (asserts one Ground object, linked only in `Clean white`, not in the scene root) then
   `soft_grey` (one Ground, only in `Soft grey`); its metric `preset_ground_once` is asserted
   in `tests/blender/test_11_lighting.py` and the probe logs `LIGHTING_GROUND_ONCE_OK`.
   Verified headless on the Studio startup template as well:
   `TEMPLATE_AFTER [('Ground', ['Clean white'])]`. Shot re-taken: `C-tab-environment.png`.


5. **Camera frame margin** — `ui/screen_contract.py`: `_fit_camera_frame` still runs
   `view3d.view_center_camera` (and still re-fits on area resize, resolution or camera changes
   through the existing `_CAMERA_FIT` key and 0.5 s frame-watch timer), then reads the fitted
   `region_3d.view_camera_zoom` and zooms back with Blender's own
   `BKE_screen_view3d_zoom_to_fac` mapping `(sqrt(2) + z/50)^2 / 4` so the frame is
   `1 - 2 * CAMERA_FRAME_MARGIN` (90 %) of the fitted frame: `CAMERA_FRAME_MARGIN = 0.05`.
   On the 1440×829 pt Mac window the fitted zoom is 28.94584 and the frame zoom is 23.83179;
   measured on the re-taken `A-screen.png` (2880×1658, centre area x 604–2197, width 1593 px):
   the frame spans x 683–2116 = 1434 px → **4.99 % margin left and right** (vertical margin
   24.7 % because the 16:9 frame sits in the taller viewport). Test:
   `probe_camera_frame.py` asserts `CAMERA_FRAME_MARGIN > 0`, the fitted→frame zoom direction,
   and `camera_frame_margin(...) > 0` and equal to 0.05 for a 0 fit and for the real 28.9458
   fit. Shots re-taken: `A-screen.png`, `A-surround-white.png`, `A-surround-black.png`;
   `A-keys.png` was left at the Step A version (the retake run could not bring Blender
   frontmost — `NOT_FRONT front=loginwindow` — so its key proof was not replaced; the camera
   frame is the only visual change).

**Re-taken screenshots** (Blender 5.2.2 GUI, `--factory-startup --window-geometry 20 40 1440 900`,
splash off, extension installed in a throw-away `BLENDER_USER_RESOURCES`, 2880×1658):
`C-tab-material.png`, `C-tab-scene.png`, `C-tab-environment.png` via
`tools/take_stage01b_c_shots.py` (`PLINTH_C_ONLY=SCENE,MATERIAL,ENVIRONMENT`, same
`PLINTH_C_COLLAPSE` as the Step C shots; log ends `STAGE01B_C_SHOTS_OK`); `A-screen.png`,
`A-surround-white.png`, `A-surround-black.png` via `tools/take_camera_frame_shots.py` (log
`/tmp/stage01b_camera_frame_shots.log` ends `CAMERA_FRAME_SHOTS_OK`; the tool now also logs
the centre area rect). The A shots tool was also run for `A-screen.png`; its `A-keys.png`
capture from that failed-focus run was discarded and the committed Step A `A-keys.png`
restored.

**Tests (this pass)**

- `make test-unit`: `140 passed, 1 skipped` (`OCP` not in the default interpreter, same as
  before); ruff on the changed UI/tests/tools files: all checks passed.
- `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`
  (Bryn's Blender 5.2.2): `[plinth-suite] 54 passed, 1 failed` — the only failure is
  `test_01_environment::test_blender_version_matches_tools_pin` (5.2.2 vs the pinned 5.2.6,
  expected for this run). All new assertions pass: `test_11_lighting` (including
  `LIGHTING_GROUND_ONCE_OK`), `test_13_camera_frame` (margin > 0) and `test_13_project_tabs`
  (Backdrop label, percentage subtype/precision).
- Plain `PLINTH_BLENDER=… make test-blender` without `PLINTH_WORKER_PYTHON` runs every
  non-CAD test (the new lighting, camera-frame and tab assertions pass) but the CAD-worker
  tests and `probe_lighting`'s STEP highlight fixture fail with "Plinth's CAD worker is not
  installed" — the same environment requirement as earlier passes, hence the worker python
  in the run above.
- Pinned Blender 5.2.6 local run, `PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`:
  `[plinth-suite] 55 passed, 0 failed`, `[plinth-harness] OK`, exit 0.
- 5.2.2 vs 5.2.6: no new differences. The camera zoom mapping
  `BKE_screen_view3d_zoom_to_fac = (sqrt(2) + z/50)^2 / 4` was confirmed against measured
  frame widths in 5.2.2 (zoom 23.83 → 1434 px of 1593 px).
- CI (triggered on `ui-v3` after this push): [run 50907974369](https://github.com/bryncou/plinth/actions/runs/50907974369)
  (`gh workflow run CI --ref ui-v3`), dispatched on commit `6b942c3`; per-OS results recorded
  in the follow-up handback commit.

## Questions for the PM

1. **Resolved in Step B (no answer needed):** the `Plinth Finishes` asset library entry was the `.blend` file
   `assets/finishes.blend`, for which Blender 5.2.2 does not load `blender_assets.cats.txt`. Step B now registers the
   `assets/` folder, rearranges the catalogs to `Materials/<family>` + the other category roots/families, and updates
   Stage 04's `probe_library.py` assertions and the catalog unit tests (see [Step B](#step-b--library-in-the-asset-browser)).
   `Plinth Lighting` is no longer registered as a second asset library for the same folder.
2. Window height: 1440×900 points is clamped to 1440×829 on this display (PNGs are 2880×1658). Is that acceptable as "1440×900 or larger", or should screenshots be taken on a larger display?


## ui-v3 KeyShot pass — fixed Outliner, tabs under it, Library tree + two thumbnail columns (22 Dec)

Bryn's decision after the WIP screenshot: keep the Scene Outliner at the top of the Project
column on every tab, but make the six Project tabs impossible to miss.

**1. Outliner fixed at 30% on every tab.** `tools/make_startup.py` sets
`OUTLINER_FRACTION = 0.30` (was 0.40) and `make startup` regenerated both `startup.blend`
copies; `core/studio.py` now has the fixed `PROJECT_OUTLINER_FRACTION = 0.30` and the
collapse / `screen.area_move` machinery (`outliner_column_height`, `outliner_move_delta`,
`outliner_header_fallback`, `apply_outliner_size`, `outliner_target_height`,
`_request_outliner_resize`, `draw_outliner_header`) is removed. 5.2.2 GUI log
(`/tmp/stage01b_ks_shots.log`): `outliner_h 476 properties_h 1117 share 0.2988` on Scene,
Lighting, Environment and Library — identical geometry on every tab. `test_04_startup.py`
now asserts the 30% share; `tests/unit/test_ui3_project_column.py` was replaced with tests
of the fixed layout (30% constant and generator, two rows of three at 340 pt, one row of six
at >= 560 pt, no collapse/area_move code).

**2. Six tabs directly under the Outliner, in the Properties area.** Studio hides Blender's
Properties header/search row and vertical navigation bar (`ROLE_PROJECT` in
`screen_contract.py`: `HEADER False`, `NAVIGATION_BAR False`, `show_region_header False`)
and draws the tabs as the first panel of every Properties context
(`PLINTH_PT_project_tabs_object/scene/material/data/world/render/output`, `bl_order -100`,
`HIDE_HEADER`). No stock Properties or Outliner header is patched any more; `Open in Blender`
and disabling the add-on restore the stock Properties header/nav bar
(`screen_contract.restore_stock_region_flags`), so plain Blender and the stock UI are
untouched. Every tab is an expanded-enum button with icon AND text label (`Scene, Material,
Camera, Environment, Lighting, Image`); at the 1440x900 Project column they are laid out by
`grid_flow(columns=3)` as two rows of three equal-width buttons with `scale_y = 1.4` (never
truncated, never icon-only). Measured in 5.2.2 on all four shots: buttons span x 2220–2859
of the 2204–2876 column (8 pt panel margin each side), each row 56 px (28 pt) tall vs ~20 pt
normal; OCR reads all six labels on Scene, Lighting, Environment and Library. Blender 5.2's
built-in active-context ID row (e.g. `Speaker Body`, `Backdrop – Clean white`) still sits
directly above the tabs: it is drawn in the Properties region by Blender itself and is not a
filterable Python panel (`PROPERTIES_PT_context` is C-side; unregistering
`OBJECT_PT_context_object` does not remove it), so it is left as Blender's own context
selector and the tabs are the first Plinth row under it.

**3. Library: catalog tree plus two thumbnail columns at 1440x900.** The WIP catalog tree
stays (ROLE_LIBRARY `TOOLS True`, `show_region_toolbar True`); the Library column is widened
from 440 to 540 px (`LEFT_FRACTION = 540/1440`, Project 340 px, centre 560 px — centre is
still wider than Library so the existing startup assertion holds). 5.2.2 geometry: Library
1073 px wide with `TOOLS` 481 px (240 pt) and `WINDOW` 592 px (296 pt). `KS-library.png`
shows the tree (`Plinth Finishes / All / Backplates / Environments / Lighting / Materials /
Models / Unassigned`) and two thumbnail columns (OCR: Display Glow + LED White, Red
Indicator + Warm White LED, Clear Glass + Frosted Glass, Lens Glass + Smoked Glass, Tinted
Glass + Anodised Black).

**Gate shots** (Blender 5.2.2 GUI, splash off, `--factory-startup --window-geometry 0 0 1440
900`, throw-away `BLENDER_USER_RESOURCES=/tmp/plinth-ui3-final/user`, 2880x1658 px =
1440x829 pt because this display clamps 900 pt; tool `tools/take_stage01b_ks_shots.py`, log
`/tmp/stage01b_ks_shots.log` ends `STAGE01B_KS_SHOTS_OK`):

- `handback/img/STAGE-01b/KS-scene.png` — Scene tab, part selected, Outliner 30%.
- `handback/img/STAGE-01b/KS-lighting.png` — Lighting tab (Clean white preset), Outliner 30%.
- `handback/img/STAGE-01b/KS-environment.png` — Environment tab (Clean white preset), Outliner 30%.
- `handback/img/STAGE-01b/KS-library.png` — Materials, catalog tree + two thumbnail columns.

**Tests (this pass)**

- `make test-unit` (venv `PYTHON=.venv/bin/python`): `144 passed, 1 skipped` (OCP absent from
  that interpreter); `ruff check addon importer_service tools tests` all checks passed,
  `mypy addon importer_service` success, `reuse lint` compliant, notices check up to date.
- `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender make test-blender`
  (Bryn's 5.2.2, no worker python): `[plinth-suite] 39 passed, 18 failed` — the expected
  5.2.6 version pin plus the CAD-worker tests (and the three lighting probes that import a
  STEP fixture) failing with "Plinth's CAD worker is not installed"; all Studio UI tests
  pass, including `test_12_screen_contract` and `test_13_project_tabs`.
- `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`
  (5.2.2 with worker): `[plinth-suite] 56 passed, 1 failed` — only `test_01_environment::test_blender_version_matches_tools_pin` (5.2.2 vs pinned 5.2.6, expected); every Studio UI test passes, including `test_12_screen_contract` and `test_13_project_tabs`.
- Pinned Blender 5.2.6, `PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`:
  `[plinth-suite] 57 passed, 0 failed`.
- 5.2.2 vs 5.2.6: the startup file committed here was generated with 5.2.2; the layout
  values (30% Outliner, 540 px Library) and the Properties panel/header behaviour are the
  same in both versions.

## ui-v3 KeyShot pass — labelled Library category grid, one-row header, 30% Library (22 Dec)

Bryn's ask: the Library's category buttons get the same treatment as the six Project tabs —
big, obvious buttons with icon AND name — the one-row Library header loses the old icon-only
category buttons, and the Library column is about 30% of the window at 1440x900.

**1. Library categories as a labelled icon + name grid** (`0eb7e84`, tests `2cc5469`).
`addon/plinth/ui/asset_browser.py` now draws `wm.plinth_ui.library_category` (All, Materials,
Environments, Lighting, Backplates, Models, Favourites — the seven enum items, each carrying a
text label and an icon) as a grid with `draw_category_grid`: `layout.grid_flow(row_major=True,
columns=2, even_columns=True, even_rows=True)`, `scale_y = 1.3`, `flow.prop(ui,
"library_category", expand=True)` — the same Blender expanded-enum mechanism as
`project_tabs.draw_tab_row`, never icon-only. It is drawn by `PLINTH_PT_library_categories`:
a `FILE_BROWSER` / `TOOLS` panel with `bl_options = {"HIDE_HEADER"}`, `bl_order = -100` and
`poll` = `is_plinth_asset_browser(context)`, registered with the add-on (unregistered with
it), so the stock Asset Browser and plain Blender draw no Plinth grid. The panel is
the first Plinth panel of the Library's catalog region. One Blender 5.2.2 detail: Blender's
own catalog-tree panel (`FILE_PT_asset_catalog_buttons`, `file_panels.cc`) is a C-registered
headerless panel with order 0 that is always inserted before Python panels (Python
`bl_order` is an unsigned field, so a negative order clamps to 0 and equal-order panels are
inserted after it; the C panel cannot be unregistered from Python and the region draw always
draws it first). The grid therefore sits directly under the catalog tree rather than above
it: in `KS-library.png` the tree spans y 129–494 px and the grid rows are at y 556 / 611 /
664 / 722 px (28 pt rows); all labels are full size and untruncated — OCR reads `All`,
`Materials`, `Environments`, `Lighting`, `Backplates`, `Models`, `Favourites`.

**2. Header: old icon-only category buttons removed** (`0eb7e84`). `draw_asset_header` no
longer loops over `CATEGORY_BUTTONS` / `CATEGORY_OPERATOR_CLASSES`; the one row keeps the
library dropdown, Blender's search field, the Display popover (which still holds **Drop
applies to**), the catalog-tree toggle and **Import** (`NARROW_CATEGORY_SCALE` is gone).
`NARROW_WIDTH` is 800 px so the 30% Library (857 px) uses the wide row: `B-header.png`
(1714×104, 2× crop) OCR reads `Plinth Finishes`, `Search`, `Import` on one row;
`take_stage01b_b_shots.py` `HEADER_WIDGETS` on every B shot: `area_width 857`, runs
`[[20,396],[402,429],[441,453],[459,639]]`, `last_ink 639`, `margin_px 222`, `fits True` — no
clip fade.

**3. Library column at 30% of the window** (`135c9d1`). `tools/make_startup.py`
`LEFT_FRACTION = 0.30` (432 px of 1440; was 540 px) and `make startup` regenerated both
`startup.blend` copies. `screen_contract.AREA_TABLE[ROLE_LIBRARY]` sets `display_size: 64`
(was Blender's default 96) so the narrower thumbnail grid still shows two columns beside the
240 pt catalog tree; `_params_need_update` and `_configure_assets` apply `display_size`.
5.2.2 geometry (log `/tmp/stage01b_ks_shots_final.log`): Library area x 4, w 857 px
(428.5 pt), `TOOLS` 481 px (240 pt), `WINDOW` 376 px (188 pt); centre is 672 pt wide (was
560 px) and Project stays 340 px. `KS-library.png` shows the tree (`Plinth Finishes / All /
Backplates / Environments / Lighting / Materials / Models / Unassigned`) and two thumbnail
columns (OCR: Display Glow + LED White, Red Indicator + Warm White LED, Clear Glass + Frosted
Glass, Lens Glass + Smoked Glass, Tinted Glass + Anodised Black). `KS-environment.png` shows
the same grid and two thumbnail columns (Clean white + Dark dramatic, Gradient sweep +
High-key e-commerce, Soft grey + Glossy product, Display Glow + LED White, Red Indicator +
Warm White LED, Clear Glass + Frosted Glass, Lens Glass + Smoked Glass) and all six Project
tabs (Scene, Material, Camera, Environment, Lighting, Image) readable.


**Gate shots** (Blender 5.2.2 GUI, splash off, `--factory-startup --window-geometry 0 0 1440
900`, throw-away `BLENDER_USER_RESOURCES=/tmp/plinth-user` refreshed with `rsync addon/plinth`
to `extensions/user_default/plinth` and `app_template/plinth_studio` to
`scripts/startup/bl_app_templates_user/plinth_studio`; PNGs 2880×1658 = 1440×829 pt because
this display clamps 900 pt; logs `/tmp/stage01b_ks_shots_final.log` ends
`STAGE01B_KS_SHOTS_OK`, `/tmp/stage01b_b_shots_final.log` ends `STAGE01B_B_SHOTS_OK`):

- `handback/img/STAGE-01b/KS-library.png` — Materials, labelled category grid (Materials
  highlighted: the shot tool sets `wm.plinth_ui.library_category = "MATERIALS"` as well as
  applying the category, `bd7fff9`), catalog tree, two thumbnail columns.
- `handback/img/STAGE-01b/KS-environment.png` — Environment tab (Clean white preset), Library
  grid + tree + two thumbnail columns, Outliner 30%, six labelled Project tabs.
- `handback/img/STAGE-01b/KS-scene.png`, `KS-lighting.png` — refreshed with the same layout.
- `handback/img/STAGE-01b/B-header.png` — 2× crop of the one-row Library header (no category
  buttons). The other `B-*.png` shots were refreshed by the same tool run.

**Tests**

- New `tests/unit/test_ui3_library_categories.py` (4 tests): the `FILE_BROWSER`/`TOOLS`
  headerless `PLINTH_PT_library_categories` panel with `is_plinth_asset_browser` poll and
  `grid_flow` + `expand=True` + `scale_y 1.3` draw; All + six labelled/iconed enum entries;
  the header keeps search, Display and Import with no category buttons in one row; 30%
  `LEFT_FRACTION` (432 px) and `display_size: 64`.
- `tests/blender/scripts/probe_project_tabs.py` extended: panel registered, `FILE_BROWSER`
  region `TOOLS`, `HIDE_HEADER`, `bl_order < 0`, Studio-only poll (Plinth Asset Browser in
  Studio True; stock screen and FILES mode False; False after `Open in Blender`, True again
  after `Back to Studio`), the seven enum items with labels and valid icons, the
  `grid_flow(columns=2, even_columns=True)` draw of `library_category` (`expand=True`, no
  `icon_only`), and the header source without category operators.
- `make test-unit` (venv `PYTHON=.venv/bin/python`): `148 passed, 1 skipped` (OCP absent from
  that interpreter). `ruff check addon importer_service tools tests`: all checks passed;
  `mypy addon importer_service`: success; `reuse lint`: compliant; notices check up to date.
- `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender`
  (Bryn's 5.2.2 + worker): `[plinth-suite] 56 passed, 1 failed` — only
  `test_01_environment::test_blender_version_matches_tools_pin` (5.2.2 vs pinned 5.2.6,
  expected); `test_04_startup`, `test_12_screen_contract` and `test_13_project_tabs` pass.
- 5.2.2 vs 5.2.6: the `FILE_BROWSER` TOOLS region is drawn by `ED_region_panels`; the
  catalog-tree panel comes first in both versions (same C panel), so the grid is directly
  under the tree in both; `display_size 64` gives two thumbnail columns at the 30% Library
  width in both. Pinned 5.2.6 + worker (`PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python
  make test-blender`, log `/tmp/plinth-ui3-suite526.log`): `[plinth-suite] 57 passed, 0 failed`.


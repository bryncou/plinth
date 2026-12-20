# Reuse map: what we take from Blender and other open source

Researched on 17 Dec 2026 against Blender **5.2.6 LTS** (`github.com/blender/blender`, branch `blender-v5.2-release`, commit `7ff2de0bb2c1`). Paths below are relative to that tree unless a URL is given. **[U]** means the path or licence could not be verified from the research sandbox.

## The headline

- **Rendering, viewport, node editor, compositor, asset system, undo, file I/O and animation are 100% reuse.** We write none of it. Plinth is a product layer on top.
- **Of the Python and assets we ship ourselves, about 35–40% is reuse or glue.** That covers Blender's own modules, the glTF importer, cascadio/OCP, CC0 assets, templates, and vendored add-on code.
- **About 60–65% is genuinely new.** That's the finish system and the ~60 finishes, Finish Rules, Shots/Variants, the render queue, update-geometry, decals, the backdrop editor, LiveLinks and onboarding.
- **Stages with the most reuse:** 01 (shell), 02 (STEP), 04 (library), 10 (image styles and web viewer).
- **Stages with the least:** 03, 06, 07, 09.

## The node editor and the rest of Blender's UI

We keep Blender's Shader Editor as the **"Advanced: Open graph"** layer. Each Plinth finish is an ordinary Blender material, usually built on a finish-type node group. Any Blender material works in Plinth, and Plinth finishes open in plain Blender (see the two-way compatibility rule in docs/CONVENTIONS.md). A power user can press *Open graph* and land in the real node editor, with all of Blender's nodes, OSL, node groups and Node Wrangler. That is Principle 4 (progressive disclosure), and it costs us nothing.

The same applies elsewhere:

| Blender editor | How Plinth uses it |
|---|---|
| Compositor | "Image styles" |
| Asset Browser / asset shelf | The library |
| Timeline / graph editor | Animation |
| Geometry Nodes | Labels, patterns, exploded views |

Plinth hides these by default and opens them on demand in a docked area.

**Trade-off for later.** If we ever move to a fully standalone app (Phase 3, embedding Cycles in C++), we **lose** Blender's node editor and all the other editors, because they are GPL Blender UI and not part of Cycles. We would have to rebuild a node editor or use an open one, such as a Qt or web node editor. This is the strongest argument for staying inside Blender for as long as the UX allows, and it goes into the Phase 3 decision.

## Three findings that changed the plan

1. **Extensions can't ship app templates.** `PKG_MANIFEST_TYPE_SUPPORTED = {"add-on", "theme"}` in `scripts/addons_core/bl_pkg/cli/blender_ext.py`. The add-on therefore installs the studio template itself: it copies it into the user's `bl_app_templates_user` on first run, or uses `preferences.app_template_install`. Stage 01 now includes this.
2. **Blender already has a "hide the UI" module for app templates:** `scripts/modules/bl_app_override/` (`AppOverrideState`, `ui_draw_filter_register`, `class_filter`). No shipped template uses it, but it is exactly what Stage 01 needs.
3. **STEP import is mostly solved by existing parts:**
   - **cascadio** (MIT) runs OCCT in a sandboxed worker subprocess with timeout and memory limits, and outputs GLB with optional B-rep face IDs (`TM_brep_faces`).
   - **Blender's bundled glTF importer** (Apache-2.0) has a user-extension hook to read that metadata.
   - **STEPper Reborn** (GPL-3) has good XCAF colour, name and UV code we can vendor into our worker.

## Per stage

| Stage | Reuse (import as-is unless marked) | Licence | New code we still write |
|---|---|---|---|
| 00 Foundations | `blender --command extension build/validate`; `bpy.utils.register_cli_command` (`doc/python_api/examples/bpy.utils.register_cli_command.*.py`); Bonsai's per-platform wheel build layout (IfcOpenShell `src/bonsai`, reference) | GPL-2.0+ / GPL-3.0+ | Harness, CI |
| 01 Studio shell | `bl_app_override`, `bl_app_template_utils.py`; system templates in `scripts/startup/bl_app_templates_system/*` (structure only, not their .blend files); stock UI classes in `scripts/startup/bl_ui/space_view3d.py`, `space_topbar.py`, `space_statusbar.py` (override draws); `scripts/templates_py/UI/*` (vendor and adapt) | GPL-2.0+ | Layout, our panels, template installer |
| 02 STEP import | **cascadio 0.1.x** (PyPI; pin 0.1.1, not 0.2.0rc1); **glTF importer** `scripts/addons_core/io_scene_gltf2/` + `glTF2ImportUserExtension`; **STEPper Reborn** `github.com/RomainGuimbal/STEPper-reborn` @7102940 `importer.py`, `object_generator.py` (vendor into the worker); **OCP** `cadquery-ocp-novtk` 8.0.1 as fallback; `bpy_extras.io_utils` (`ImportHelper`, FileHandler drag-drop); `templates_py/Operator/modal_timer.py`; Mayo `src/base/xcaf.cpp` (reference) | MIT / Apache-2.0 / GPL-3.0+ / BSD-2 | Worker protocol, unit and name fixes, per-face colours, analytic normals, B-rep cache |
| 03 Finishes | `bpy_extras.node_shader_utils.PrincipledBSDFWrapper`, `bpy_extras.node_utils.connect_sockets`; Node Wrangler `addons_core/node_wrangler/operators/add_principled_setup.py` (texture-set detection, vendor); `assets/nodes/shading_nodes_essentials.blend` (**CC0** utility groups; note the Essentials library has **no materials**); preview API `ID.preview_ensure()`; ambientCG / Poly Haven CC0 textures | GPL-2.0+ / CC0 | All ~60 finishes, finish-type groups, inspector, shader-ball scene |
| 04 Library | Native material-asset drag-drop onto objects; `bpy.types.AssetShelf` (`templates_py/UI/asset_shelf.py`); `bpy_extras.asset_utils`; `bl_operators/presets.py` `AddPresetBase` for Finish Rule sets; `UserAssetLibrary.remote_url` for an online library later [maturity U] | GPL-2.0+ | Library panel styling, Finish Rules engine |
| 05 Lighting | Cycles light groups, shadow catcher, light linking (API); bundled HDRIs `release/datafiles/studiolights/world/*.exr` (**CC0**, 1K; fetch 4K from Poly Haven); `templates_py/Operator/modal_view3d_raycast.py` + `bpy_extras.view3d_utils` (click-to-place); `templates_py/Gizmo/*`; **Gaffer** `github.com/gregzaal/Gaffer` @f6633b8 (GPL-2.0+, vendor parts, drop its `addon_updater`) | GPL-2.0+ / CC0 / Apache-2.0 | Studio presets, softbox rigs, Place Highlight tool, LightMix UI |
| 06 Shots/Variants/Output | `scripts/presets/camera/*`, `presets/render/*`, `presets/cycles/*`; `bpy_extras.object_utils.world_to_camera_view`; `templates_py/background_job.py` (render worker); blender-addons `render_copy_settings` (reference) | GPL-2.0+ | Shots/Variants data model, queue, naming |
| 07 Update geometry | cascadio `TM_brep_faces` stable face IDs; `bpy_extras.id_map_utils` | MIT / GPL | Matching (ID + fingerprint), review dialog |
| 08 Labels | `bl_operators/image_as_planes.py`, `bpy_extras.image_utils.load_image`; Geometry Nodes Essentials (CC0) | GPL / CC0 | Projection, face masking, label stack, gizmos |
| 09 Backdrop editor | Gaffer HDRI handling (reference); `doc/python_api/examples/gpu.*.py` (2D drawing); Poly Haven API (respect ToS: unique User-Agent, visible credit) | GPL / ToS | Pins, canvas, bake |
| 10 Presentation | `assets/nodes/compositing_nodes_essentials.blend` (**CC0** image-style building blocks); blender-addons `camera_turnaround.py` (vendor); **model-viewer** (Apache-2.0) or three.js (MIT) for web 360; `reportlab` (BSD) wheel for board PDFs | CC0 / GPL / Apache / MIT / BSD | Style presets, exploded views, board layout |
| 11 LiveLinks | `bpy.app.timers` examples; **import_3dm** `github.com/jesterKing/import_3dm` @77c53bf (MIT) + rhino3dm wheels | MIT | Link server, CAD-side plugins |
| 12 Hardening | `bpy_extras.wm_utils.progress_report`; extension wheel bundling (STEPper and Bonsai manifests as models) | GPL | Onboarding, performance |

## Do not reuse

- **Shipped `startup.blend` files.** Generate ours from a script.
- **Poly Haven's API server code**, which is AGPL. Use the API only.
- **Photographer, Renderset, BlendKit, Light Painter and the "STEP Importer" extension.** No source or licence could be verified, and some are paid. Use them for feature reference only.
- **Gaffer's `addon_updater.py`**, which conflicts with the extensions platform.
- **Private underscore modules** (`_bl_ui_utils`). Read them; don't import them.
- **In-process OCP.** Keep STEPper's code but run it in the worker, so OCCT crashes can't take Blender down.
- **`materials_library_vx`.** Dated.

## Vendoring rules (every stage)

1. Vendored code goes in `addon/plinth/_vendor/<project>/` and vendored data in `addon/plinth/assets/third_party/<project>/`.
2. Every vendored project gets a `VENDOR.toml` with upstream URL, exact commit and date, SPDX licence, original copyright, files taken, and local patches as `.diff` files.
3. Keep upstream SPDX headers. New files are `GPL-3.0-or-later`.
4. REUSE.software compliance: a `LICENSES/` folder, `reuse lint` in CI, and a generated `THIRD_PARTY_NOTICES.md`.
5. **Import rather than copy** anything that ships with Blender 5.2 (`bpy_extras`, `bl_app_override`, `bl_operators`, glTF-IO, Node Wrangler). Vendor only what we modify or what isn't bundled.
6. Binary assets in Blender's git repo are LFS pointers. Take them from the official 5.2.6 build, and record their SHA256 in `VENDOR.toml`.
7. Pin wheels by hash, per platform.
8. No code from a project whose licence file hasn't been verified.

## Pinned commits from the survey

| Project | Commit |
|---|---|
| blender | `7ff2de0bb2c1` |
| blender-addons | `b42d686` (archived) |
| STEPper-reborn | `7102940` |
| cascadio | `042ac2a` (PyPI 0.1.1) |
| import_3dm | `77c53bf` |
| Gaffer | `f6633b8` |
| mayo | `6bc23c0` |
| model-viewer | `b4f3cd8` |
| OCP | `c69f194` |
| IfcOpenShell | `9b0dcc5` |
| Poly-Haven/Public-API | `a279cb8` |

## Stage 02 implementation notes

The Stage 02 worker uses `cadquery-ocp-novtk` 8.0.1.1.0 (OCP/OCCT, BSD-2-Clause /
LGPL-2.1 with exception) directly in the out-of-process `plinth_importer`
package. cascadio 0.1.1 (MIT) is kept as the reference for the GLB
`TM_brep_faces` extension layout and output conventions; it is not required at
runtime. STEPper Reborn (GPL-3.0-or-later) and Mayo informed the XCAF
hierarchy/colour/name/UV handling; no STEPper source is vendored. Blender's
bundled glTF importer `glTF2ImportUserExtension` (Apache-2.0) is used through
its public extension hooks by `addon/plinth/importers/gltf_extension.py`.


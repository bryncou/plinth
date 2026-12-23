<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Plinth conventions

These rules apply to every stage. `make lint` (ruff, mypy, `reuse lint`, notices check) and
`make test` enforce as much as possible; reviewers check the rest. Update this file when a new
convention is agreed.

## 1. Code style

- Python 3.11+ syntax (target `py311`), PEP 8, 100-character lines, 4-space indentation, double
  quotes, trailing commas in multi-line literals. Formatted/checked by **ruff** (`make lint`).
- Imports sorted (ruff `I`): `from __future__ import annotations`, standard library, third
  party, local. Imports of Blender modules (`bpy`, `bpy_extras`, ...) happen inside functions
  where that keeps modules importable outside Blender.
- Use type hints on public functions and methods. Modules that ship inside Blender use
  `from __future__ import annotations` (Blender may run an older Python than the workspace).
- Write docstrings for modules, public classes/functions and operators. Explain *why* for
  workarounds and non-obvious Blender API usage.
- **Every file carries an SPDX header** at the top: a copyright line
  (`SPDX-FileCopyrightText: 2026 Plinth contributors`) and a licence line with the identifier
  `GPL-3.0-or-later` (use the comment syntax of the file type; generated/pasted files are
  covered by `REUSE.toml`). New files are `GPL-3.0-or-later`.
- No `from x import *`. No mutable module-level state without a clear reason. No bare `except`.
- Keep the Blender API surface thin: parse inputs in operators/panels, then call pure Python in
  `core/`. Report user-facing failures with `self.report({"ERROR"}, ...)` and return
  `{"CANCELLED"}`; core raises ordinary exceptions.
- Do not depend on the active UI area, screen, window or workspace in logic; use
  `temp_override` only in narrow adapter code and always restore context.
- Tests are pytest-style: functions named `test_*` with plain `assert`s, no network access, no
  reliance on the user's Blender preferences or files.

## 2. Naming

### Blender (`bpy`) classes and IDs

- All Blender-registered classes (and their `bpy.types` subclasses) use the **`PLINTH_` prefix**,
  uppercase, with a type suffix:

  | Kind | Class name | Example |
  |---|---|---|
  | Operator | `PLINTH_OT_<verb>_<noun>` | `PLINTH_OT_hello`, `PLINTH_OT_place_highlight` |
  | Panel | `PLINTH_PT_<area>` | `PLINTH_PT_hello` |
  | Property group | `PLINTH_PG_<name>` | `PLINTH_PG_finish_settings` |
  | Add-on preferences | `PLINTH_AP_<name>` | `PLINTH_AP_preferences` |
  | Menu | `PLINTH_MT_<name>` | `PLINTH_MT_output` |
  | Gizmo group / gizmo | `PLINTH_GGT_<name>` / `PLINTH_GT_<name>` | Stage 05 |
  | UI list | `PLINTH_UL_<name>` | `PLINTH_UL_shots` |
  | Header / other UI | `PLINTH_HT_<name>` etc. | Stage 01 |

- Operator `bl_idname` uses the `plinth.` namespace and snake_case:
  `plinth.hello`, later `plinth.place_highlight`, `plinth.add_shot`.
- Panel `bl_idname` matches the class name (`PLINTH_PT_hello`); `bl_category = "Plinth"`.
- The extension manifest `id` is `plinth`; the installed module is
  `bl_ext.user_default.plinth`.

### Properties and data

- **Every property we define is prefixed `plinth_`** in snake_case: Blender properties
  (`bpy.props.*Property(name="plinth_...")`), Python attributes, custom-property keys stored on
  scene/object/world data (`obj["plinth_finish_id"]`), and IDs in our own JSON.
- Other Python identifiers in `core/` and `importers/` do not need the prefix; use clear
  snake_case names. Avoid generic names that collide with Blender (`material`, `world`,
  `camera` are acceptable only in API-mapping code, not in product vocabulary).
- Public constants are `UPPER_SNAKE_CASE` (`MM_PER_M`). Private helpers start with `_`.
- Files/modules are lowercase `snake_case.py`; tests are `tests/unit/test_<topic>.py` and
  `tests/blender/test_<topic>.py`.

## 3. No competitor names, terms or assets

**No KeyShot names, terms or assets anywhere** in the repository or shipped product: not in code,
identifiers, file or folder names, UI text, comments, docs, tests, commit messages, presets,
templates, icons or bundled files. Do not imitate its asset formats, naming schemes or presets,
and do not add assets from it (see `assets/LICENSES.md`). Competitor tools may be studied for
feature ideas only, never copied; see `docs/REUSE.md` for the "do not reuse" list.

## 4. User-facing vocabulary

Use these words consistently in UI labels, tooltips, operator names, docs, tests that assert
labels, and commit messages. The left column is the product word; avoid the right column in
user-facing text.

| Use | Avoid in user-facing text | Notes |
|---|---|---|
| **Finish** | material, shader, paint | A Finish is an ordinary Blender material, usually built on a Plinth finish-type node group, with a swatch and ≤6 simple controls. Any Blender material is a valid Finish. "Material" and "Shader Editor" may appear only in the **Open in Blender / Open graph** escape hatch and in bpy-mapping code. |
| **Backdrop** | HDRI, environment, world | The photographic surface/background placed behind the model. **Light Dome** is the lighting part of a Backdrop. "World" may appear only inside Blender's escape hatch; file formats (`.exr`, `.hdr`) are fine in technical docs. |
| **Shots** | cameras, views, renders (for saved compositions) | A Shot is a saved camera composition with its own Output settings. |
| **Variants** | colourways, versions, alternatives | A Variant is a named set of Finish/Label/Backdrop assignments (e.g. a CMF colourway) rendered across Shots. |
| **Setup** | preset, state, configuration | The camera, lighting, image style, model sets and materials, saved together. One click switches the picture to it. |
| **Softbox** | area light, light panel | A photographic light preset/rig. |
| **Place Highlight** | light painter, highlight tool, light placement wizard | The click-where-the-highlight-should-be tool (Stage 05). |
| **Finish Rules** | rules, presets, material rules | The reusable constraints/assignments that map parts to Finishes (Stage 04). |
| **Output** | render settings, export settings, render preset | The named render configuration and its rendered files (Stage 06). |

Other product words: **Library** (Finishes, Lighting, Backdrops, Textures), **Scene tree**,
**Inspector**, **HUD**, **Open in Blender** (the escape hatch), **Open graph** (Advanced → node
graph). "Cycles" is the renderer name and may be used; "Blender" is only named in the escape
hatch and in developer docs.

## 5. Units

- **Millimetres in the UI, metres internally.** Every user-facing dimension (size, position,
  offset, blur, bevel, label height, backdrop dimensions) is entered and displayed in
  millimetres. Every stored value in Blender data and in our own JSON is in metres.
- Use `addon/plinth/core/units.py` (`mm_to_m`, `m_to_mm`, `MM_PER_M`) for conversion. Do not
  hard-code `1000` or `0.001` elsewhere.
- Scene unit settings: `system = "METRIC"`, `scale_length = 1.0`, `length_unit = "MILLIMETERS"`
  (set by `tools/make_startup.py`). Internal coordinates stay in Blender units = metres.
- Do not store millimetres in properties, custom properties, `.blend` data or the worker
  protocol. Convert at the UI boundary only.
- Photographic quantities keep their native units: exposure in **EV**, colour temperature in
  **Kelvin (K)**, focal length in **mm**, aperture in **f-stop** (`f/2.8`), shutter speed in
  seconds or `1/n` fractions. Cycles render samples are an integer, not a user unit.

## 6. Operators, undo and headless testability

- **Every operator is undoable.** Set `bl_options` to include `"UNDO"` (and `"REGISTER"` when it
  should be repeatable). Read-only operators must still accept undo or document why not in the
  docstring. Use Blender's normal data API so undo captures changes; avoid external side effects
  that cannot be undone, or separate them into their own explicitly documented operator.
- **Every operator is testable headless.** Put the decision logic in `core/` and call it from
  `execute()`. An operator must not depend on mouse position, active area/region, screen layout,
  open dialogs or `invoke()` to be testable: `execute()` with explicit properties must work from
  `bpy.ops.<id>()` in `blender -b --factory-startup`.
- Return `{"FINISHED"}` or `{"CANCELLED"}`; use `self.report` for errors/warnings. Register
  properties with `plinth_` names. Provide a headless test in `tests/blender/` for every operator
  (at minimum: exists, registers, runs headless, returns FINISHED, has `UNDO`).
- `register()` / `unregister()` must be idempotent and safe to call repeatedly, including
  enable → disable → enable cycles, with no errors or warnings printed to the console.
- Keep modal/timer operators (`templates_py/Operator/modal_timer.py` pattern) thin: they must
  still offer a non-modal execute path or a core function that tests can call.

## 7. Where logic lives

- **`addon/plinth/core/`** is pure Python: no `bpy`, `bmesh`, `mathutils`, `bpy_extras` imports.
  It holds geometry/maths, Finish Rules, unit conversion, naming, data models, matching and
  protocol helpers, so it can be unit-tested with `pytest` without Blender.
- **`addon/plinth/ui/`** holds Blender classes only (operators, panels, menus, gizmos, UI lists)
  and thin adapters that read/write Blender data and call `core/`.
- **`addon/plinth/importers/`** is the import client: subprocess/stdio protocol and glTF user
  extension hooks (Stage 02). It calls `core/` for parsing and `bpy_extras` / Blender's bundled
  glTF importer rather than copying them.
- **`importer_service/`** is a separate Python package/process. Never import it from the addon;
  talk to it over the documented protocol. Never import OCCT/OCP inside Blender.
- **`tools/`** scripts may import Blender (`make_startup.py`, run inside Blender) or not
  (`fetch_blender.py`, `gen_notices.py`, `package_extension.py`). They stay dependency-free
  beyond the dev requirements.
- Test data generated by tests goes under `tests/data/`; never commit large binary fixtures
  without a licence entry.

## 8. Testing conventions

- `tests/unit/` runs with `pytest` and **must not require Blender**; it must pass with a plain
  Python 3.11+ environment plus `requirements-dev.txt`.
- `tests/blender/` runs inside the pinned Blender via `make test-blender`
  (`blender -b --factory-startup --python tests/blender/run.py`). The harness builds the extension
  from the repo, installs it into a temporary `BLENDER_USER_RESOURCES` directory, and runs
  pytest-style test functions (`test_*`, plain asserts) inside Blender. A failure exits non-zero.
  It must not touch the developer's real Blender preferences or add-ons.
- The headless Cycles smoke render uses 64×64 pixels, 4 samples, CPU only, and must finish well
  under 60 seconds on CI. CI never uses a GPU.
- `startup.blend` is generated by `tools/make_startup.py`; a test regenerates it twice and asserts
  identical object, workspace, screen and area layout, and that committed copies are in sync.
  Never hand-edit a committed `.blend`.
- Tests assert user-visible vocabulary where labels are involved (for example panels are in the
  "Plinth" category, not a stock Blender name).
- Tests must be deterministic and independent of order where practical; the Blender suite runs
  files in filename order and must leave the session usable afterwards.

## 9. Licensing, vendoring and REUSE

- Code is **GPL-3.0-or-later**. `LICENSE` holds the GPL-3.0 text; `LICENSES/` holds the SPDX texts
  for `GPL-3.0-or-later` and `CC0-1.0`; `blender_manifest.toml` declares
  `license = ["SPDX:GPL-3.0-or-later"]`.
- **Import > vendor > write.** Check `docs/REUSE.md` before writing new code. If Blender 5.2
  ships it (`bpy_extras`, `bl_app_override`, `bl_operators`, glTF importer, Node Wrangler,
  Essentials assets), import it at runtime instead of copying or rewriting.
- Vendored source goes in `addon/plinth/_vendor/<project>/`, vendored data in
  `addon/plinth/assets/third_party/<project>/`. Each has a `VENDOR.toml` (schema in the README
  in each directory) recording upstream URL, exact commit, date, SPDX licence, original
  copyright, files taken, `patches/*.diff` and SHA-256 for binaries. Keep upstream SPDX headers;
  new files are `GPL-3.0-or-later`. Never vendor code whose licence file has not been verified.
- Assets are **CC0-1.0 or self-made only** and are recorded in `addon/plinth/assets/LICENSES.md`.
- `make notices` runs `tools/gen_notices.py`, which regenerates `THIRD_PARTY_NOTICES.md` from all
  `VENDOR.toml` files (zero entries is valid). `make lint` checks it is up to date.
- `reuse lint` must pass; it runs in `make lint` and in CI. `REUSE.toml` annotates files that
  cannot carry an in-file header (verbatim brief, generated files, generated `.blend`).
- Blender is pinned in `tools/BLENDER_VERSION` (5.2.6) with checksums in
  `tools/blender-<version>.sha256`; update both together and run the tests.

## 10. Docs, commits and handbacks

- Every stage keeps `docs/BRIEF.md` (verbatim brief plus added context), `docs/CONVENTIONS.md`,
  `docs/ARCHITECTURE.md`, `docs/REUSE.md` and `docs/HANDBACK_TEMPLATE.md` current. Update
  `ARCHITECTURE.md` when the design or stage plan changes.
- Commit messages are imperative and prefixed by stage when useful:
  `stage 00: add headless Blender test harness`. No competitor names or terms in commit messages.
- Branch names: `main` for released stages; work branches `stage-XX-<slug>`.
- Every stage ends with `handback/STAGE-XX.md` filled from `docs/HANDBACK_TEMPLATE.md`, with an
  honest acceptance table, evidence, deviations, known issues, the last 40 lines of `make test`,
  and answers or questions for the PM. Screenshots go under `handback/img/STAGE-XX/`.
- Run `make lint` and `make test` before handback; CI must be green on Ubuntu, Windows and macOS
  (arm64; GitHub retired `macos-14` in 2026, so CI uses `macos-15`). CI uses CPU rendering only.

## 11. Two-way Blender material compatibility (hard rule)

- Plinth Finishes are ordinary Blender materials. There is no Plinth-only material format.
- Any existing Blender material (a user's own, or from any Blender asset library) works in Plinth: assign, drop, render, "Open graph".
- Every Plinth Finish opens and renders the same in plain Blender 5.2 with the Plinth add-on disabled or not installed.
- Use only built-in shader nodes: no custom node types, Python drivers, OSL scripts or handlers that a material needs in order to render.
- `plinth_*` custom properties are optional metadata, never needed to render. Pack images or store them as relative paths.
- Finish libraries are standard Blender material asset libraries (catalogs + previews) that also work in Blender's own Asset Browser.

## 12. File compatibility (hard rule)

> **A Plinth project is a plain .blend file.**
> 1. Any file Plinth saves opens in stock Blender 5.2+ **with Plinth not installed**. It renders the same in Cycles, and nothing is missing or broken.
> 2. Any ordinary `.blend` opens in Plinth. Plinth shows and renders it without changing it, and only adds Plinth data when the user does something Plinth-specific.
> 3. Opening a file in either app and saving it again never loses the other app's data.

### Design constraints every stage must follow

1. **Everything that affects the image is native Blender data.** Finishes (node groups and
   materials), lights and light groups, the world/dome node tree, cameras, the compositor tree,
   labels (projector Empties, images and mesh attributes) and mesh normals/UVs. Plinth is only a
   nicer way to edit that data; the data must never depend on Plinth to render.
2. **Plinth-only data is metadata.** It is stored as registered `PropertyGroup`s or custom ID
   properties, all under the namespace `plinth` (for example part keys, fingerprints, Finish Rule
   sets, Shots, Variants, Dome JSON, label definitions and the schema version). Blender keeps
   unknown ID properties when the add-on isn't installed. A test must prove metadata survives:
   save with Plinth, open and re-save in stock Blender, reopen in Plinth.
3. **No Python at render time.** Plinth's own features never create Python drivers (`#expr`,
   complex `SCRIPTED` expressions or registered functions), no handlers are required to produce
   the image, and there is no `bpy.app.driver_namespace` usage. Simple non-Python drivers
   (variable/averaged) and simple expressions (`driver.is_simple_expression`, such as
   `sin(frame)*0.1`) are allowed. A lint test scans Plinth-saved sample files for Python drivers
   and fails if it finds any.

   **Plinth never deletes or rewrites your data on save. Python drivers are flagged, not removed.**

   Any Python drivers found in a file are reported as a warning and kept unchanged.
4. **The UI layout must not trap stock users.** Plinth's `Studio` workspace and screen can be saved
   in the file, but every Plinth-saved file must also contain a standard `Layout` workspace copied
   from factory settings. In stock Blender without Plinth, Plinth's areas still show usable
   editors and never a blank, broken screen. A test loads the file with UI in a factory-started
   Blender with Plinth disabled and asserts at least one `VIEW_3D` area and the `Layout`
   workspace exist.
5. **External files.** B-rep cache, label images and HDRIs are referenced with relative paths.
   **Save as package** (File menu) packs images and HDRIs into the `.blend`. The B-rep cache is
   optional: without it the file still opens and renders, and only Re-tessellate is disabled, with
   a clear message. Missing external files never stop the file from opening.
6. **Schema versioning.** `scene.plinth.schema_version` holds an int. `core/migrations.py` upgrades
   older Plinth files on load. Opening a file whose schema is newer than the installed Plinth
   shows a warning and makes Plinth data read-only; Blender data stays editable.
   Every operator that writes Plinth metadata must check `scene.plinth.read_only` in `poll()` and say why it is disabled.
7. **Adopting an ordinary `.blend`.** Change nothing on open. Re-saving untouched produces a file
   that renders identically and adds no data, except the Studio workspace if the user saves while
   it is shown (documented in `docs/FILE_COMPATIBILITY.md`). The one documented render exception
   is the Cycles device: when Studio opens an existing file whose `cycles.device` is CPU and a GPU
   is available, it sets `cycles.device = GPU`; nothing else changes. Show every object type
   normally (meshes, curves, text, particles, Geometry Nodes, volumes, Grease Pencil); the
   Inspector shows `Blender object` for types Plinth doesn't edit. Materials that aren't Plinth
   finishes show as `Custom finish → Open graph` (Stage 03). The render engine is respected: an
   EEVEE or Workbench file gets a one-click `Switch to Cycles` banner instead of switching
   silently. Part keys and fingerprints are created lazily, only for objects involved. Add **Open
   .blend…** and **Append from .blend…** (Blender's native append/link) to the File menu, plus
   **Save as package**.
8. **Opening a Plinth file in stock Blender is pleasant.** It shows the product, lights, camera
   and world, the active Shot's camera as the scene camera and the active Variant's finishes
   applied. The on-save hook makes the saved state equal the currently selected Shot and Variant.
   Nothing depends on Plinth to "apply" state at load.

`tools/make_startup.py` and the save hook append the standard factory `Layout` workspace from
`addon/plinth/assets/factory_layout.blend`; `tests/compat/` is the shared round-trip harness
(`run_stock`, `render_compare`, `metadata_survives`) used by later stages.


# Plinth project brief

Plinth is a free, open-source product renderer for industrial designers, built on Blender 5.2 LTS + Cycles.

**Users:**
- consultancy industrial designers (CMF colourways, client reviews);
- freelancers and students on MacBooks;
- in-house CMF leads.

**Principles:**
1. The live path-traced view is the app. There is no preview-vs-render split.
2. Drag-and-drop is the main verb.
3. Place lights by result: click where the highlight should be.
4. Progressive disclosure: swatch → simple finish (≤6 controls) → Advanced → node graph.
5. Photographic language: EV, Kelvin, mm, f-stop.
6. Import is a feature: STEP that just works, and update-geometry that never loses work.
7. Never show Blender unless the user opens the "Open in Blender" escape hatch.

**Layout:** top bar (Import, tools, search, Render) · left: Library (Finishes, Lighting, Backdrops, Textures) above the Scene tree · centre: live Cycles view with a small HUD · right: contextual Inspector · bottom: Shots filmstrip + Variants.

**Licences:**
- Code is GPL-3.0-or-later.
- Assets are CC0 or self-made only, and recorded in `assets/LICENSES.md`.
- OCCT (LGPL) runs in a separate importer process.

---

## Additional context

_This section is maintained by Plinth contributors. The Project Brief above is pasted verbatim
and must not be edited; add clarifications below it._

### Product in one paragraph

Plinth turns Blender 5.2 LTS + Cycles into a product renderer that feels like a dedicated tool:
finishes are dragged onto parts, lights are placed by clicking where the highlight should appear,
and CAD arrives without ceremony. Blender stays underneath as the rendering, node-editor, asset,
undo and file engine, but is never shown unless the user opens the **Open in Blender** escape hatch.

### What the principles mean in practice

- **Live view is the app.** The centre area is a Cycles path-traced viewport. Renders use the same
  scene, camera and settings as the view; there is no separate preview engine to keep in sync.
- **Drag-and-drop first.** Libraries (Finishes, Lighting, Backdrops, Textures) drop onto objects,
  backdrops or the scene. Clicking is for selecting and placing; dialogs are a last resort.
- **Place by result.** Lighting tools ask where the highlight should be (a click on the model),
  then solve light placement, rather than asking the user to rotate a light by degrees.
- **Progressive disclosure.** A Finish shows a swatch, then at most six simple controls, then an
  **Advanced** section, then **Open graph** in Blender's Shader Editor. Each Finish is a node group.
- **Photographic language.** Exposure in EV, colour temperature in Kelvin, focal length in mm,
  aperture in f-stop. Units in the UI are millimetres (see `docs/CONVENTIONS.md`).
- **Import is a feature.** Stage 02 makes STEP import reliable in a worker process. Stage 07 adds
  update-geometry that matches faces across revisions so finishes, labels and shots survive.
- **No Blender UI by default.** The app template hides stock editors; the escape hatch opens the
  real Blender UI on demand.
- **Layout contract.** Top bar: Import, tools, search, Render. Left: Library above Scene tree.
  Centre: live Cycles view with a small HUD. Right: contextual Inspector. Bottom: Shots filmstrip
  plus Variants.
- **File compatibility.** A Plinth project is a plain `.blend` file. Plinth files open and render
  in stock Blender 5.2+ with Plinth not installed; ordinary `.blend` files open in Plinth without
  being changed; and saving in either app never loses the other app's data.

### File compatibility (principle 8)

> **A Plinth project is a plain .blend file.**
> 1. Any file Plinth saves opens in stock Blender 5.2+ **with Plinth not installed**. It renders the same in Cycles, and nothing is missing or broken.
> 2. Any ordinary .blend opens in Plinth. Plinth shows and renders it without changing it, and only adds Plinth data when the user does something Plinth-specific.
> 3. Opening a file in either app and saving it again never loses the other app's data.

Everything that affects the image is native Blender data: Finishes (node groups and materials),
lights and light groups, the world/dome node tree, cameras, the compositor tree, labels
(projector Empties, images and mesh attributes), and mesh normals and UVs. Plinth-only data is
metadata under the `plinth` namespace (for example part keys, fingerprints, Finish Rule sets,
Shots, Variants, Dome JSON, label definitions and the schema version). No Python drivers,
handlers or `bpy.app.driver_namespace` are needed at render time. Every Plinth-saved file also
keeps a standard `Layout` workspace; external files use relative paths or are packed by
**Save as package**. See `docs/CONVENTIONS.md` section 12 and `docs/FILE_COMPATIBILITY.md`.

### Users and primary jobs

| User | Context | Job to be done |
|---|---|---|
| Consultancy industrial designer | CMF colourways, client reviews | Swap finishes fast, make comparable Shots/Variants, present confidently |
| Freelancer / student on a MacBook | Limited time and hardware | Import a STEP model, light it, render a clean product shot without learning Blender |
| In-house CMF lead | Brand libraries and review rounds | Keep a consistent Finish library, rule sets and repeatable Output |

### Licence boundaries

- **Code:** GPL-3.0-or-later (SPDX: `GPL-3.0-or-later`). The extension manifest declares
  `SPDX:GPL-3.0-or-later`; the importer service is a separate GPL-3.0-or-later package.
- **Assets:** CC0-1.0 or self-made only. Track every asset in `assets/LICENSES.md`; third-party
  assets sit under `assets/third_party/<project>/` with a `VENDOR.toml`.
- **OCCT:** LGPL, only ever loaded inside the separate `importer_service` process so its licence
  and its crash/leak behaviour stay out of Blender.
- **Reuse:** follow `docs/REUSE.md`. Import what Blender 5.2 ships; vendor only modified or
  unbundled code with a verified licence.

### Vocabulary

The user-facing vocabulary is defined in `docs/CONVENTIONS.md`: **Finish** (not material),
**Backdrop / Light Dome** (not HDRI/World), **Shots**, **Variants**, **Softbox**,
**Place Highlight**, **Finish Rules**, **Output**. Use it in UI, docs, tests and commit messages.

### Stage map (summary; details in `docs/ARCHITECTURE.md`)

00 Foundations · 01 Studio shell · 02 STEP import · 03 Finishes · 04 Library · 05 Lighting ·
06 Shots/Variants/Output · 07 Update geometry · 08 Labels · 09 Backdrop editor ·
10 Presentation · 11 LiveLinks · 12 Hardening.

### Definition of done for every stage

- Acceptance criteria for the stage are met and evidenced in `handback/STAGE-XX.md`.
- `make lint` and `make test` pass locally and CI is green on Ubuntu, Windows and macOS (arm64).
- New logic lives in `addon/plinth/core/` where it can be unit-tested without Blender.
- Every new operator is undoable and covered by a headless test.
- `docs/REUSE.md` was checked before writing new code; any vendored code/assets have a
  `VENDOR.toml` and are reflected in `THIRD_PARTY_NOTICES.md`.
- User-facing text follows the vocabulary in `docs/CONVENTIONS.md`.

### Stage 00 non-goals (restated explicitly)

Stage 00 ships no product features: only the extension skeleton (placeholder operator and panel),
the app template stub with a generated `startup.blend`, the empty importer service package, the
test harness, CI, tooling and documentation. There is no Finishes, Library, Lighting, import,
Shots/Variants or Output implementation yet, and the placeholder operator exists only to prove
registration.


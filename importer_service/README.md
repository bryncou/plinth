<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Plinth importer service

Stage 02 out-of-process STEP/IGES import worker for Plinth. OCCT (LGPL) runs
only inside this separate Python process: if the CAD kernel crashes or exhausts
memory on a malformed file, Blender stays alive. The add-on in
`addon/plinth/importers/` talks to this package over JSON-lines on stdin/stdout
and never imports OCCT itself.

## What it produces

For an input `.step`, `.stp`, `.iges` or `.igs` file the worker writes:

- `<stem>.glb` — glTF 2.0 binary with one glTF mesh per CAD **part definition**
  (shared by every occurrence), part/assembly hierarchy, per-part and per-face
  materials (`CAD #RRGGBB`), analytic normals and `TM_brep_faces` primitive
  metadata mapping each triangle to a 0-based B-rep face ID. The glTF node
  hierarchy preserves assembly empties, names, transforms and
  `plinth_*` extras (`plinth_part_key`, `plinth_definition_id`,
  `plinth_fingerprint`, `plinth_brep_cache`, `plinth_cad_path`, ...).
- `<stem>.json` — importer sidecar: counts, names, colours, bounding box,
  definitions (part key/definition ID/fingerprint/face colours/triangle and
  vertex counts), part instances and metadata nodes, plus the quality settings
  and unit conversion used.
- `brep/<definition_part_key>.brep` — OCCT B-rep cache per part definition,
  named after the definition's first-occurrence part key (can be disabled with
  `--no-brep`), used by Stage 07 update-geometry. Definitions also carry the
  SHA-256 fingerprint of their cached B-rep.

Units are read from the CAD file's XCAF document (`mm`, `inch`, ...) and
geometry is converted to metres internally (millimetres in the sidecar's
`bbox_size_mm`). The glTF output uses Y-up while CAD is Z-up. Part keys are
stable `sha1(product_path + occurrence_index)` hex digests; definitions are
keyed by a hash of the CAD product path so occurrences of the same definition
share one mesh and one B-rep cache entry.

## Protocol (JSON-lines over stdin/stdout)

Start the worker with `python -m plinth_importer --stdio`. One JSON object per
line; each request may carry an `"id"` echoed back in its response. The first
line is `{"protocol": 1, "id": ..., "ok": true|false, ...}`; diagnostics go to
stderr, never stdout.

| Command | Request fields | Response (besides `protocol`, `id`, `ok`) |
|---|---|---|
| `ping` | — | `capabilities`: formats, quality presets, GLB extension name |
| `import` | `path`, optional `output_dir`, `quality` (`draft`/`standard`/`high`/`ultra`), `linear_mm`, `angular_deg`, `include_brep`, `glb_name`, `sidecar_name` | sidecar contents: `glb_path`, `sidecar_path`, `brep_cache_dir`, `counts`, `units`, `quality`, `bbox_size_mm`, `bbox_min_mm`, `bbox_max_mm`, `color_hexes`, `unique_colors`, `instanced_part`, `face_color_part`, `metadata` |
| `shutdown` | — | `{"shutdown": true}` and the process exits 0 |

Errors are returned as `{"ok": false, "error": {"code", "type", "message",
"traceback"}}` with codes such as `invalid_json`, `unknown_command`,
`bad_request`, `not_found`, `import_failed`. A malformed line does not kill
the worker.

One-shot CLI (prints one JSON object) and diagnostics:

```sh
python -m plinth_importer model.step --output-dir out --quality high --compact
python -m plinth_importer --ping
python -m plinth_importer --version
```

Options: `--linear-mm`, `--angular-deg` override the quality preset per file;
`--no-brep` skips the B-rep cache; `--glb`/`--sidecar` set explicit output
paths. Inputs: STEP AP203/AP214/AP242 and IGES.

## Dependencies and licensing

The package itself is GPL-3.0-or-later and has no mandatory Python
dependencies (`dependencies = []`); install the optional worker environment
with `pip install -e .[occt]` (or `pip install cadquery-ocp-novtk==8.0.1.1.0
numpy`). External runtime libraries are not bundled with the add-on:

- **OCP (`cadquery-ocp-novtk` 8.0.1.1.0)** — BSD-2-Clause, Python bindings to
  OCCT (LGPL-2.1 with exception); run out of process here.
- **cascadio 0.1.1** — MIT; used as the format reference for the
  `TM_brep_faces` extension and GLB conventions (not a runtime dependency).
- **STEPper Reborn** — GPL-3.0-or-later; XCAF hierarchy/colour/name approach
  reference (no STEPper source is vendored in this package).
- **Blender's bundled glTF importer** `glTF2ImportUserExtension` — Apache-2.0;
  consumed by `addon/plinth/importers/gltf_extension.py`, not by this service.

See `docs/ARCHITECTURE.md`, `docs/REUSE.md` and `THIRD_PARTY_NOTICES.md`.

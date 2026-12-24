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

## Worker environment and bootstrap

The worker runs from a private CPython 3.12 or 3.13 virtual environment,
normally created with Blender's bundled Python; the add-on never runs the worker
in Blender's own Python or a random `python3` because those do not contain OCP. `find_worker_python()` resolves in this order:

1. `PLINTH_WORKER_PYTHON` (or `PLINTH_IMPORTER_PYTHON`) override;
2. the bootstrapped venv at `bpy.utils.extension_path_user(...)/worker-venv`;
3. a clear `worker_not_installed` error that says to click Import, which
   sets up CAD import.

`importer_service/requirements.lock` pins the exact versions and SHA-256 hashes
for `cadquery-ocp-novtk==8.0.1.1.0`, `cadquery-ocp-proxy`, `numpy` and the
CPython 3.12 and 3.13 macOS arm64, Windows x64 and Linux x64 wheels. Regenerate it with
`uv pip compile --generate-hashes` (or `pip-compile --generate-hashes`), keeping
the CPython 3.12 wheels for those three platforms, for example:

```sh
uv pip compile --generate-hashes --python-version 3.12 \
  --python-platform aarch64-apple-darwin \
  --python-platform x86_64-pc-windows-msvc \
  --python-platform x86_64-unknown-linux-gnu \
  requirements.in -o requirements.lock
```

A copy of the same lock is shipped beside the add-on as
`addon/plinth/requirements.lock` so installed extensions can read it. Install
it directly with:

```sh
pip install --require-hashes -r importer_service/requirements.lock
```

### Offline bundled wheels

If `<extension>/wheels/` contains the matching `.whl` files for all packages in
the lock, the first import installs them offline:

```sh
<worker-venv>/bin/python -m pip install --require-hashes --no-index \
  --find-links <extension>/wheels -r <extension>/requirements.lock
```

On Windows use `<worker-venv>\Scripts\python.exe` and the same pip arguments.
The bootstrap creates the venv with a real CPython 3.12 (Blender's bundled
Python only if it is 3.12 and its `venv` module works; otherwise `python3.12`
on PATH), runs modally with progress and never blocks Blender's UI.

### PyPI path (with consent)

If no bundled wheels are present, the add-on shows a popup asking for consent
(the extension manifest declares the `network` permission). On consent the
bootstrap runs:

```sh
<worker-venv>/bin/python -m pip install --require-hashes \
  -r importer_service/requirements.lock
```

The add-on Preferences panel shows worker status, the venv path, an
**Set Up CAD Import** button and the worker memory cap (default 8000 MB).

## Progress, cancellation, memory and errors

While importing, the worker emits JSON progress lines before the final
response: `{"event":"progress","stage":"read|heal|mesh|write","done":n,"total":m}`.
The modal operator drains these on a 0.1 s timer, updates the Plinth HUD and
`window_manager.progress_update`. Esc kills the worker process tree, removes
the partial output dir and leaves the scene untouched. The final glTF import
runs on Blender's main thread; a synchronous `import_cad_into_scene()` helper
remains for tests and scripts.

The worker memory cap defaults to 8000 MB (Preferences > Plinth). On Linux the
client sets `RLIMIT_AS`; on macOS and Windows an RSS watchdog polls the child
(with `psutil` when available, `/proc` or `ps` on POSIX, and
`GetProcessMemoryInfo` on Windows) and kills the process tree when over budget.
A memory kill produces `code="out_of_memory"`. Other worker failures show a
friendly popup with **Copy details** (code, stderr tail, command) and **Close**.

## Dependencies and licensing

The package itself is GPL-3.0-or-later and has no mandatory Python
dependencies (`dependencies = []`); install the optional worker environment
with `pip install -e .[occt]` or the hash-locked
`importer_service/requirements.lock`. External runtime libraries are not
bundled with the add-on:

- **OCP (`cadquery-ocp-novtk` 8.0.1.1.0)** — BSD-2-Clause, Python bindings to
  OCCT (LGPL-2.1 with exception); run out of process here.
- **cascadio 0.1.1** — MIT; used as the format reference for the
  `TM_brep_faces` extension and GLB conventions (not a runtime dependency).
- **STEPper Reborn** — GPL-3.0-or-later; XCAF hierarchy/colour/name approach
  reference (no STEPper source is vendored in this package).
- **Blender's bundled glTF importer** `glTF2ImportUserExtension` — Apache-2.0;
  consumed by `addon/plinth/importers/gltf_extension.py`, not by this service.

See `docs/ARCHITECTURE.md`, `docs/REUSE.md` and `THIRD_PARTY_NOTICES.md`.

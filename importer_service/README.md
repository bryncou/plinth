<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Plinth importer service

Out-of-process CAD import worker. Stage 00 ships only the package skeleton and
its own `pyproject.toml`; no CAD import code exists yet.

Why a separate process: OCCT (LGPL) can crash or exhaust memory on malformed
CAD files. Running it in a worker keeps Blender alive. Stage 02 fills this in:

- STEP import via cascadio 0.1.1 (MIT) running OCCT in a sandboxed worker, with a
  fallback to OCP (`cadquery-ocp-novtk` 8.0.1, BSD-2-Clause) if needed;
- XCAF colour/name/UV handling informed by STEPper Reborn (GPL-3.0-or-later,
  vendored into the worker with its licence);
- a JSON-lines protocol over stdio (request/response) consumed by
  `addon/plinth/importers/`;
- GLB output with B-rep face IDs (`TM_brep_faces`) read by Blender's bundled
  glTF importer user extension (Stage 02/07).

See `docs/ARCHITECTURE.md` and `docs/REUSE.md`. The worker is licensed
GPL-3.0-or-later.

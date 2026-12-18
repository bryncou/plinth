<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# File compatibility

**A Plinth project is a plain `.blend` file.** You are never locked in.

- **Open a Plinth file in Blender.** Save a project in Plinth, then open it in stock Blender 5.2+
  without Plinth installed. It renders the same in Cycles: Finishes, lights, camera, Backdrop and
  labels are ordinary Blender data. The file also keeps a standard **Layout** workspace, so stock
  Blender has a familiar place to work.
- **Open any Blender file in Plinth.** Use **File → Open .blend…** (or Ctrl/Cmd+O). Plinth shows
  and renders the file as it is without changing its scene, materials, camera, world or render
  engine. Curves, text, Geometry Nodes, volumes and Grease Pencil objects stay visible in the
  Scene tree; the Inspector calls object types Plinth doesn't edit **Blender object**.
- **EEVEE or Workbench files are respected.** Plinth does not silently switch render engines. It
  shows a **Switch to Cycles** banner; click it only when you want Cycles.
- **Plinth metadata is optional.** Part keys, Shots, Variants and other Plinth data live under
  the `plinth` namespace. Stock Blender keeps that metadata when it re-saves the file, and Plinth
  reads it again when you come back.
- **Saving an untouched Blender file adds almost nothing.** The only UI addition is the **Studio**
  workspace if you save while it is shown; Plinth's on-save hook also adds the standard **Layout**
  workspace when a file has none. Your objects, materials, custom properties and render stay
  unchanged. Plinth-specific data is only created when you use a Plinth feature.
- **Missing external files never block opening.** If a label image or the optional B-rep cache is
  missing, the file still opens and renders; Plinth warns you which paths are missing. Missing
  images use Blender's normal missing-texture colour, and only **Re-tessellate** is unavailable
  until the optional B-rep cache is restored.
- **Pack a project for sharing.** **File → Save as package** packs external label images and
  Backdrops (HDRIs) into the `.blend`. Otherwise external files use relative paths. **File →
  Append from .blend…** uses Blender's native append/link to bring objects or materials into a
  project.
- **Newer Plinth files are protected.** If a file was saved by a newer Plinth than the one
  installed, Plinth shows a warning and keeps Plinth metadata read-only while leaving Blender
  data editable.
- **No Python at render time.** Saved Plinth files never contain Python drivers. If a file has a
  Python (scripted) driver, Plinth removes it with a clear warning before saving; simple
  variable/averaged drivers are kept.

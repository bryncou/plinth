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
  Scene tree; the Inspector calls object types Plinth doesn't edit **Blender object**. The one
  documented exception is the Cycles device: when Studio opens an existing file whose
  `cycles.device` is CPU and a GPU is available, it sets `cycles.device = GPU`; nothing else in
  the scene or render settings is changed.
- **EEVEE or Workbench files are respected.** Plinth does not silently switch render engines. It
  shows a **Switch to Cycles** banner; click it only when you want Cycles.
- **Plinth metadata is optional.** Part keys, Shots, Variants and other Plinth data live under
  the `plinth` namespace. Stock Blender keeps that metadata when it re-saves the file, and Plinth
  reads it again when you come back.
- **Setups travel with the file.** A setup keeps the camera, lighting, image style, model sets and
  materials together. Choosing one writes them to the scene, so stock Blender renders the setup
  that showed when you saved. The other setups are Plinth metadata on the scene; the environment
  and light mix of each one are copies whose names start with a dot, which Blender hides in lists.
- **Finishes are ordinary materials.** Every Plinth Finish is a normal `bpy.types.Material`:
  Material Output ← a group node using the built-in node group `PL_Type_<Name>` (which travels
  inside the `.blend` with its Basic/Advanced interface panels) plus any texture nodes. Only
  built-in shader nodes are used — no custom node classes, OSL script nodes or Python drivers — and
  textures are packed. A `.blend` saved by Plinth opens and renders the same in stock Blender 5.2,
  and any Blender material (including ones from the Asset Browser) works as a Finish in the
  Inspector without being converted or rewritten. `plinth_finish_id`, `plinth_category` and
  `plinth_codes` are optional metadata; removing them only makes the material a "Custom finish".
- **Saving an untouched Blender file adds almost nothing.** Plinth never deletes or rewrites your data on save. Python drivers are flagged, not removed. An ordinary file gets no Plinth schema
  version, no path rewrites and no driver changes; the only UI addition is the **Studio** workspace
  if you save while it is shown, and Plinth's on-save hook adds the standard **Layout** workspace
  when the file contains the Studio workspace and has no Layout. Your objects, materials, custom
  properties and render stay unchanged. Plinth-specific data is only created when you use a
  Plinth feature.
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
- **No Python at render time.** Plinth's own features never create Python drivers; the lint test
  scans Plinth-saved sample files for them and requires zero. If a file arrives with a Python
  (scripted) driver, Plinth flags it with a warning in the Studio top bar (and a popup in stock
  Blender) and keeps it unchanged: Plinth never deletes or rewrites your data on save. Simple
  expressions such as `sin(frame)*0.1`, and variable/averaged drivers, run without Python and are
  allowed.

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Freeze a scene for the render queue, and describe the render to make of it.

A frozen copy is an ordinary .blend holding the scene and what it uses. Blender writes it with
``bpy.data.libraries.write``, which leaves the open file as it is: not marked as changed, no
save hooks, no new paths. Two things it leaves out are added through helper data that exists
only while the copy is written: painted pixels that were never saved, and the project's folder.
"""

from __future__ import annotations

import json
import tempfile
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

import bpy
import numpy as np

from ..core import image_styles as styles_core
from ..core import render_queue as core
from . import picks as picks_module

if TYPE_CHECKING:
    from .picks import Choice
    from .store import Store

# The text in a frozen copy that tells the worker what Blender's own data can't.
NOTE_NAME = "Plinth Frozen Copy"
FOLDER_NAME = "renders"
FALLBACK_FOLDER = Path("Pictures") / "Plinth Renders"
_BLENDER_DEFAULT_OUTPUT = {"", "/tmp/", "/tmp\\"}
# What tells the images of one product apart. The rest is in the queue, not in the file name.
_KINDS_IN_A_NAME = {"camera", "model_set", "multi_material"}


# ---------------------------------------------------------------------------
# Freezing


def _painted_images() -> list[Any]:
    """Images with pixels that are only in memory: Texture Paint edits and new images."""
    return [
        image
        for image in bpy.data.images
        if image.is_dirty and image.source != "VIEWER" and image.library is None
    ]


def _packed_copy(image: Any, folder: str) -> Any:
    """A packed image with the pixels ``image`` has in memory."""
    if image.source == "TILED" or image.channels != 4:
        # Blender only hands out the pixels of one tile, so these go through files.
        path = str(Path(folder) / f"{len(bpy.data.images)}.<UDIM>.png")
        if image.source != "TILED":
            path = path.replace("<UDIM>.", "")
        image.save(filepath=path, quality=100, save_copy=True)
        copy = bpy.data.images.load(path)
        if image.source == "TILED":
            copy.source = "TILED"
            for tile in image.tiles:
                if copy.tiles.get(tile.number) is None:
                    copy.tiles.new(tile.number)
        copy.colorspace_settings.name = image.colorspace_settings.name
    else:
        copy = bpy.data.images.new(
            image.name, *image.size, alpha=True, float_buffer=image.is_float
        )
        copy.colorspace_settings.name = image.colorspace_settings.name
        pixels = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(pixels)
        copy.pixels.foreach_set(pixels)
    copy.alpha_mode = image.alpha_mode
    copy.pack()
    return copy


def freeze(scene: Any, store: Store, ids: Iterable[Any] = ()) -> str:
    """Write a frozen copy of ``scene``, and of ``ids``; returns its uid."""
    # What Blender does before saving: Edit Mode, Sculpt and paint edits go into the data.
    bpy.ops.ed.flush_edits()
    uid = core.new_uid()
    copies: dict[str, Any] = {}
    note = bpy.data.texts.new(NOTE_NAME)
    try:
        with tempfile.TemporaryDirectory() as folder:
            for image in _painted_images():
                copies[image.name] = _packed_copy(image, folder)
        project = bpy.data.filepath
        note.write(
            json.dumps(
                {
                    "project_folder": str(Path(project).parent) if project else "",
                    "painted": {name: copy.name for name, copy in copies.items()},
                }
            )
        )
        bpy.data.libraries.write(
            str(store.snapshot_path(uid)),
            {scene, note, *copies.values(), *ids},
            path_remap="ABSOLUTE",
            fake_user=False,
            compress=True,
        )
    finally:
        for copy in copies.values():
            bpy.data.images.remove(copy)
        bpy.data.texts.remove(note)
    return uid


# ---------------------------------------------------------------------------
# Describing the render


def default_folder() -> str:
    """Beside the project once it is saved, else in the person's Pictures folder."""
    if bpy.data.filepath:
        return str(Path(bpy.data.filepath).parent / FOLDER_NAME)
    return str(Path.home() / FALLBACK_FOLDER)


def _folder(scene: Any) -> str:
    """The folder of the scene's own output path, when the person has set one."""
    path = scene.render.filepath
    if path in _BLENDER_DEFAULT_OUTPUT or (path.startswith("//") and not bpy.data.filepath):
        return default_folder()
    return str(Path(bpy.path.abspath(path) + "_").parent)


def _file_format(scene: Any) -> str:
    chosen = scene.render.image_settings.file_format
    if chosen == "OPEN_EXR_MULTILAYER":
        return "OPEN_EXR"
    return chosen if chosen in {item[0] for item in core.FORMATS} else "PNG"


def _camera_first(choices: Iterable[Choice]) -> list[Choice]:
    return sorted(choices, key=lambda choice: choice.kind != "camera")


def job_for(
    scene: Any,
    snapshot_uid: str,
    *,
    picks: Mapping[str, str] | None = None,
    shown: Iterable[Choice] | None = None,
    named: Iterable[Choice] | None = None,
) -> core.Job:
    """A render of ``scene`` as it is set up now: size, samples, format and folder.

    ``shown`` is what the image shows and ``named`` the part of it that goes into the name.
    Without them both follow from what the scene shows now.
    """
    if shown is None:
        found = picks_module.choices(scene)
        shown = [choice for items in found.values() for choice in items if choice.current]
    if named is None:
        named = [
            choice for choice in shown if core.base_kind(choice.kind) in _KINDS_IN_A_NAME
        ]
    project = Path(bpy.data.filepath).stem
    render = scene.render
    cycles = render.engine == "CYCLES"
    time_limit = scene.cycles.time_limit if cycles else 0.0
    job = core.Job(
        uid=core.new_uid(),
        name=core.job_name(project, [choice.label for choice in _camera_first(named)]),
        snapshot=snapshot_uid,
        scene=scene.name,
        project=project,
        picks=dict(picks or {}),
        labels=[choice.label for choice in _camera_first(shown)],
        width=styles_core.clamp_size(render.resolution_x * render.resolution_percentage // 100),
        height=styles_core.clamp_size(render.resolution_y * render.resolution_percentage // 100),
        samples=scene.cycles.samples if cycles else scene.eevee.taa_render_samples,
        file_format=_file_format(scene),
        folder=_folder(scene),
        added=time.time(),
    )
    if time_limit > 0.0:
        job.quality = core.QUALITY_TIME
        job.minutes = time_limit / 60.0
    return job


def device_settings() -> dict[str, Any]:
    """The processor or graphics cards that this Blender renders with."""
    preferences = bpy.context.preferences.addons["cycles"].preferences
    return {
        "type": preferences.compute_device_type,
        "devices": [device.id for device in preferences.devices if device.use],
    }


# ---------------------------------------------------------------------------
# Adding to the queue


def add_current(context: Any, store: Store) -> core.Job:
    """Add the scene as it looks now."""
    job = job_for(context.scene, freeze(context.scene, store))
    with store.edit() as queue:
        queue.add(job)
    return job


def add_several(
    context: Any, store: Store, chosen: Mapping[str, Sequence[Choice]]
) -> list[core.Job]:
    """Add every combination of ``chosen``; they share one frozen copy."""
    scene = context.scene
    asked = {
        kind: items for kind, items in chosen.items() if len(items) > 1 or not items[0].current
    }
    # A saved setup brings its own camera, model set and so on. What is showing now replaces
    # that only when the person ticked something else of the same kind.
    combinations = core.combinations(asked if "setup" in chosen else chosen)
    ids: set[Any] = set()
    for kind, items in chosen.items():
        for choice in items:
            ids |= picks_module.ids_for(scene, {kind: choice.key})
    uid = freeze(scene, store, ids)
    jobs = []
    for combination in combinations:
        # A setup changes the rest too, so what is showing now has to be picked again after it.
        picks = {
            kind: choice.key
            for kind, choice in combination.items()
            if "setup" in combination or not choice.current
        }
        named = [
            choice for kind, choice in combination.items() if kind in asked or kind == "camera"
        ]
        jobs.append(job_for(scene, uid, picks=picks, shown=combination.values(), named=named))
    with store.edit() as queue:
        for job in jobs:
            queue.add(job)
    return jobs

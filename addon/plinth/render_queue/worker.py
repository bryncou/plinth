# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render one job of the queue. The script that the second, invisible Blender runs.

Run as: blender -b --factory-startup <frozen copy> --python worker.py -- <job folder>

It reads ``job.json``, tells the main Blender how it is getting on through ``status.json``, and
moves the finished image to its folder itself, so the image is safe if the main Blender quits.
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import math
import os
import shutil
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import bpy

PACKAGE = Path(__file__).resolve().parents[1]
STATUS_INTERVAL = 0.35
THUMBNAIL_PX = 256
# More than fits in any time limit, so that time or a clean picture ends the render.
ENDLESS_SAMPLES = 1 << 20
JPEG_QUALITY = 90
IMAGE_STEM = "image"


class CannotRender(Exception):
    """The render can't be made; the message is for the person."""


def _load_plinth() -> None:
    """Load Plinth from beside this file: nothing is installed in a factory-started Blender."""
    spec = importlib.util.spec_from_file_location(
        "plinth", PACKAGE / "__init__.py", submodule_search_locations=[str(PACKAGE)]
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["plinth"] = module
    spec.loader.exec_module(module)
    from plinth import ui

    ui.register()


# ---------------------------------------------------------------------------
# Status


class Status:
    """Writes ``status.json``, a few times a second at most."""

    def __init__(self, path: Path, job: Any) -> None:
        self.path = path
        self.job = job
        # When the first sample came: a time limit leaves out the time to load the scene.
        self.sampling_since: float | None = None
        self.written = 0.0
        self.values: dict[str, Any] = {"progress": 0.0, "remaining": None}

    def write(self, state: str, **values: Any) -> None:
        from plinth.render_queue import store

        store.write_json(self.path, {"state": state, "pid": os.getpid(), **values})

    def show(self, text: str) -> None:
        from plinth.core import render_queue as core

        self.written = time.monotonic()
        self.write(core.RENDERING, **self.values, text=text)

    def on_stats(self, text: Any, *_args: Any) -> None:
        from plinth.core import render_queue as core

        stats = core.parse_stats(str(text))
        # Removing noise can take a while and is announced once, so that is always written.
        if not stats.finishing and time.monotonic() - self.written < STATUS_INTERVAL:
            return
        if stats.sample is not None or stats.finishing:
            if self.sampling_since is None:
                self.sampling_since = time.monotonic()
            elapsed = time.monotonic() - self.sampling_since
            self.values["progress"] = core.progress_of(
                stats, elapsed=elapsed, quality=self.job.quality, minutes=self.job.minutes
            )
            remaining = stats.remaining
            if self.job.quality == core.QUALITY_TIME:
                left = max(0.0, self.job.minutes * 60.0 - elapsed)
                remaining = left if remaining is None else min(left, remaining)
            self.values["remaining"] = remaining
        self.show(self._readable(str(text), stats))

    def _readable(self, text: str, stats: Any) -> str:
        from plinth.core import render_queue as core

        lowered = text.lower()
        # First, because Cycles also loads "denoising kernels", before the first sample.
        if "kernel" in lowered:
            return "Preparing the graphics card. The first time takes a few minutes"
        if "denois" in lowered:
            return "Removing noise"
        if stats.finishing:
            return "Finishing the image"
        if stats.sample:
            part = "Sample"
            if stats.tiles > 1:
                part = f"Part {stats.tile + 1} of {stats.tiles}, sample"
            if self.job.quality == core.QUALITY_TIME:
                return f"{part} {stats.sample}"
            return f"{part} {stats.sample} of {stats.samples}"
        return "Loading the scene"


# ---------------------------------------------------------------------------
# Setting up the scene


def _frozen_scene(name: str) -> Any:
    scene = bpy.data.scenes.get(name)
    if scene is None:
        raise CannotRender(
            "The saved copy of this render is missing or damaged. "
            "Remove it from the queue and add the render again."
        )
    bpy.context.window.scene = scene
    return scene


def _restore_what_blender_leaves_out(job: Any) -> None:
    """Bring back unsaved paint, and the project's folder for relative paths."""
    from plinth.render_queue import snapshot

    note = json.loads(bpy.data.texts[snapshot.NOTE_NAME].as_string())
    for name, painted in note["painted"].items():
        bpy.data.images[name].user_remap(bpy.data.images[painted])
    # Blender makes every path in a frozen copy absolute except those of File Output nodes.
    start = note["project_folder"] or job.folder
    for tree in bpy.data.node_groups:
        for node in tree.nodes:
            if node.bl_idname == "CompositorNodeOutputFile" and node.directory.startswith("//"):
                node.directory = bpy.path.abspath(node.directory, start=start)


def _mute_lightmix_writer(scene: Any) -> None:
    from plinth.ui import lighting_builder

    tree = scene.compositing_node_group
    writer = tree.nodes.get(lighting_builder.LIGHTMIX_WRITER_NAME) if tree is not None else None
    if writer is not None:
        writer.mute = True


def _set_size(scene: Any, job: Any) -> None:
    render = scene.render
    render.resolution_x = job.width
    render.resolution_y = job.height
    render.resolution_percentage = 100


def _set_quality(scene: Any, job: Any) -> list[str]:
    from plinth.core import render_queue as core

    if scene.render.engine != "CYCLES":
        scene.eevee.taa_render_samples = job.samples
        if job.quality == core.QUALITY_TIME:
            return [
                "Only Cycles can render for a set time, so this image was made "
                f"with {job.samples} samples."
            ]
        return []
    cycles = scene.cycles
    if job.quality == core.QUALITY_TIME:
        cycles.samples = ENDLESS_SAMPLES
        # Cycles renders a large image in tiles, and gives each of them the full time limit.
        tiles = math.ceil(job.width / cycles.tile_size) * math.ceil(job.height / cycles.tile_size)
        cycles.time_limit = job.minutes * 60.0 / tiles
    else:
        cycles.samples = job.samples
        cycles.time_limit = 0.0
    return []


def _set_format(scene: Any, job: Any) -> list[str]:
    settings = scene.render.image_settings
    transparent = scene.render.film_transparent
    if settings.file_format != job.file_format:
        settings.media_type = "IMAGE"
        settings.file_format = job.file_format
        if job.file_format == "JPEG":
            settings.quality = max(JPEG_QUALITY, settings.quality)
        else:
            settings.color_mode = "RGBA" if transparent else "RGB"
            settings.color_depth = "8" if job.file_format == "PNG" else "16"
    if job.file_format == "JPEG" and transparent:
        return [
            "JPEG images can't be transparent, so the background is black. "
            "Choose PNG to keep it transparent."
        ]
    return []


def _set_device(scene: Any, device: dict[str, Any]) -> list[str]:
    if scene.render.engine != "CYCLES" or scene.cycles.device != "GPU":
        return []
    wanted = str(device.get("type", "NONE"))
    enabled = set(device.get("devices", ()))
    if wanted == "NONE" or enabled == {"CPU"}:
        # The main Blender has no graphics card switched on either, so nothing is different.
        return []
    preferences = bpy.context.preferences.addons["cycles"].preferences
    available = {item[0] for item in preferences.get_device_types(bpy.context)}
    if wanted in available:
        preferences.compute_device_type = wanted
        preferences.refresh_devices()
        for item in preferences.devices:
            item.use = item.id in enabled
        if any(item.use and item.type == wanted for item in preferences.devices):
            return []
    scene.cycles.device = "CPU"
    return ["The graphics card wasn't available, so the processor made this image."]


def _forget_unused() -> None:
    """Drop what the picks left unused, so that only this image's missing files are reported."""
    for scene in bpy.data.scenes:
        scene.plinth_multi_materials.clear()
    used = {scene.world for scene in bpy.data.scenes}
    bpy.data.batch_remove([world for world in bpy.data.worlds if world not in used])
    bpy.data.orphans_purge(do_recursive=True)


def _is_missing(path: str) -> bool:
    absolute = Path(bpy.path.abspath(path))
    if "<UDIM>" in absolute.name:
        return not any(absolute.parent.glob(absolute.name.replace("<UDIM>", "[0-9]" * 4)))
    return not absolute.is_file()


def _missing_files() -> list[str]:
    images = {
        Path(image.filepath).name
        for image in bpy.data.images
        if image.source in {"FILE", "TILED"}
        and image.packed_file is None
        and image.filepath
        and _is_missing(image.filepath)
    }
    libraries = {
        Path(library.filepath).name
        for library in bpy.data.libraries
        if _is_missing(library.filepath)
    }
    warnings = []
    for names, one, many in (
        (images, "1 image file is missing", f"{len(images)} image files are missing"),
        (libraries, "1 linked file is missing", f"{len(libraries)} linked files are missing"),
    ):
        if names:
            warnings.append(f"{one if len(names) == 1 else many}: {', '.join(sorted(names))}")
    return warnings


# ---------------------------------------------------------------------------
# The image


def _render(scene: Any, out: Path) -> list[Path]:
    render = scene.render
    # Braces in a path are Blender's path templates.
    render.filepath = str(out / IMAGE_STEM).replace("{", "{{").replace("}", "}}")
    render.use_file_extension = True
    try:
        bpy.ops.render.render(write_still=True, scene=scene.name)
    except RuntimeError as error:
        raise CannotRender(_plain_error(str(error))) from error
    files = sorted(out.iterdir())
    if not files:
        raise CannotRender("Blender finished without making an image. Try the render again.")
    return files


def _plain_error(text: str) -> str:
    lowered = text.lower()
    if "out of" in lowered and "memory" in lowered:
        where = "graphics card" if "gpu" in lowered else "computer"
        return (
            f"The {where} ran out of memory. Close other apps, or make the image "
            "or its textures smaller, then render it again."
        )
    if "no space left" in lowered:
        return "The disk is full. Make some space, then render it again."
    first_line = text.strip().partition("\n")[0].removeprefix("Error: ")
    return f"Blender couldn't render this image: {first_line}"


def _move_to_folder(files: list[Path], job: Any) -> tuple[Path, list[str]]:
    """Move the images to the job's folder under a free name; returns where the first one is."""
    from plinth.core import render_queue as core

    folder = Path(job.folder)
    # A stereo camera makes image_L and image_R; they get one name together.
    endings = [file.name.removeprefix(IMAGE_STEM) for file in files]
    arriving: list[Path] = []
    made: list[Path] = []
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stem = core.unique_stem(
            core.safe_stem(job.name),
            lambda name: any((folder / f"{name}{ending}").exists() for ending in endings),
        )
        for file, ending in zip(files, endings, strict=True):
            # Copied, not moved: the original stays until every image has arrived. Under a
            # hidden name, so that a half-written image never looks finished. Without file
            # attributes, which some network disks refuse.
            arriving.append(folder / f".{stem}{ending}.part")
            shutil.copyfile(file, arriving[-1])
        for part, ending in zip(arriving, endings, strict=True):
            made.append(part.replace(folder / f"{stem}{ending}"))
    except OSError as error:
        traceback.print_exc()
        with contextlib.suppress(OSError):
            for unfinished in (*arriving, *made):
                unfinished.unlink(missing_ok=True)
        reason = error.strerror or str(error)
        return files[0], [
            f"The image couldn't be saved in {folder} ({reason}). It is in {files[0].parent}. "
            "Move it from there before you remove this render from the queue."
        ]
    for file in files:
        file.unlink()
    return made[0], []


def _write_thumbnail(scene: Any, picture: Path, path: Path) -> None:
    """A small PNG of the finished picture as it looks on screen, whatever its format."""
    image = bpy.data.images.load(str(picture))
    if picture.suffix == ".exr":
        # An EXR holds plain light; the scene's view settings turn it into what a screen shows.
        scene.render.use_multiview = False
        settings = scene.render.image_settings
        settings.media_type = "IMAGE"
        settings.file_format = "PNG"
        settings.color_mode = "RGBA"
        settings.color_depth = "8"
        settings.color_management = "FOLLOW_SCENE"
        image.save_render(str(path), scene=scene)
        image = bpy.data.images.load(str(path))
    width, height = image.size
    scale = min(1.0, THUMBNAIL_PX / max(width, height))
    image.scale(max(1, round(width * scale)), max(1, round(height * scale)))
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()


# ---------------------------------------------------------------------------


def _run(job: Any, data: dict[str, Any], folder: Path, status: Status) -> dict[str, Any]:
    from plinth.render_queue import picks
    from plinth.ui import environment_tab

    status.show("Loading the scene")
    scene = _frozen_scene(job.scene)
    _restore_what_blender_leaves_out(job)
    before = (scene.render.resolution_x, scene.render.resolution_y)
    missing = picks.apply(scene, job.picks)
    _set_size(scene, job)
    if job.picks or before != (job.width, job.height):
        # The Studio keeps the backplate and the flat floor in step with these.
        bpy.context.view_layer.update()
        environment_tab.follow_scene(scene)
    if scene.camera is None:
        raise CannotRender(
            "There is no camera in this scene. Add a camera, then add the render again."
        )
    warnings = [f"Not in the project any more: {', '.join(missing)}"] if missing else []
    warnings += _set_quality(scene, job)
    warnings += _set_format(scene, job)
    warnings += _set_device(scene, data.get("device", {}))
    _mute_lightmix_writer(scene)
    _forget_unused()
    warnings += _missing_files()

    out = folder / "out"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    bpy.app.handlers.render_stats.append(status.on_stats)
    started = time.monotonic()
    files = _render(scene, out)
    seconds = time.monotonic() - started
    bpy.app.handlers.render_stats.remove(status.on_stats)
    try:
        _write_thumbnail(scene, files[0], Path(data["thumbnail"]))
    except (OSError, RuntimeError):
        # The image itself is fine; the list shows no picture of it.
        traceback.print_exc()
    # Last, so that the image arrives in its folder and the queue hears of it together.
    output, problems = _move_to_folder(files, job)
    return {"output": str(output), "seconds": seconds, "warnings": warnings + problems}


def main() -> int:
    folder = Path(sys.argv[sys.argv.index("--") + 1])
    _load_plinth()
    from plinth.core import render_queue as core

    data = json.loads((folder / "job.json").read_text(encoding="utf-8"))
    job = core.Job.from_dict(data["job"])
    status = Status(folder / "status.json", job)
    try:
        result = _run(job, data, folder, status)
    except CannotRender as error:
        traceback.print_exc()
        status.write(core.FAILED, message=str(error))
        return 1
    except MemoryError:
        traceback.print_exc()
        status.write(core.FAILED, message=_plain_error("out of memory"))
        return 1
    except Exception as error:  # noqa: BLE001 - whatever went wrong, the person must be told
        traceback.print_exc()
        status.write(core.FAILED, message=_plain_error(str(error)))
        return 1
    status.write(core.DONE, **result)
    return 0


if __name__ == "__main__":
    sys.exit(main())

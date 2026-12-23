# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render Queue tab: the renders lined up to run one after another.

The queue lives on disk and belongs to the whole app, not to the project file. So the list on
the window manager holds only each render's id, every field reads the queue that
:mod:`plinth.render_queue.runner` keeps in memory, and changing a field writes to the queue.

None of the operators here use Blender's undo: the queue isn't part of the project file, and an
undo step would mark the project as unsaved.
"""

from __future__ import annotations

import math
import textwrap
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import bpy
import bpy.utils.previews

from ..core import render_queue as core
from ..core.image_styles import SIZE_MAX, SIZE_MIN
from ..render_queue import picks, runner, snapshot
from . import icons

MAX_IMAGES = 100
TITLE = "Render Queue"
TIMES = " \u00d7 "
_TICK_SECONDS = 0.5
_CHOICES_PER_COLUMN = 16

# kind, its heading in Add Several, and its name in a sentence.
_KINDS: tuple[tuple[str, str, str], ...] = (
    ("camera", "Cameras", "cameras"),
    ("model_set", "Model sets", "model sets"),
    ("environment", "Environments", "environments"),
    ("multi_material", "Materials", "materials"),
    ("image_style", "Image styles", "image styles"),
    ("setup", "Saved setups", "saved setups"),
)

# The finished pictures shown in the panel, and when each file was last changed.
_PICTURES: Any = None
_PICTURE_TIMES: dict[str, int] = {}


def _studio_poll() -> bool:
    from . import studio_shell

    return bool(studio_shell.is_studio_mode())


# ---------------------------------------------------------------------------
# The queue as the panels see it


def _state(context: Any) -> Any:
    return context.window_manager.plinth_render_queue


def selected_job(context: Any) -> Any:
    """The selected render of the queue, or None."""
    return runner.queue().find(_state(context).selected)


def selected_row(context: Any) -> Any:
    uid = _state(context).selected
    return next((row for row in _state(context).rows if row.uid == uid), None)


def tab_text() -> str:
    """The text of the tab button: what the queue is doing, readable from every tab."""
    live = runner.live()
    if live is not None:
        return f"{TITLE}: {live.number} of {live.total}, {_percent(live.progress)}"
    waiting = runner.queue().counts().waiting
    return f"{TITLE} ({waiting})" if waiting else TITLE


def _percent(progress: float) -> str:
    return f"{math.floor(progress * 100.0)}%"


def _row_info(job: core.Job) -> str:
    """The dimmed text at the end of a row."""
    if job.state == core.RENDERING:
        live = runner.live()
        return _percent(live.progress) if live is not None and live.uid == job.uid else "Starting"
    if job.state == core.DONE:
        return core.format_duration(job.seconds)
    if job.state == core.FAILED:
        return "Failed"
    return f"{job.width}{TIMES}{job.height}"


def _row_icon(job: core.Job) -> str:
    if job.state == core.DONE and job.warnings:
        return icons.RENDER_WARNING
    return {
        core.WAITING: icons.RENDER_WAITING,
        core.RENDERING: icons.RENDER_RUNNING,
        core.DONE: icons.RENDER_DONE,
        core.FAILED: icons.RENDER_FAILED,
    }[job.state]


def sync(context: Any = None) -> bool:
    """Give the list one row per render, in the queue's order. True when something changed.

    The selection is a render, not a row number, so it follows its render when the order
    changes. When that render is gone, the one that took its place is selected.
    """
    state = _state(context or bpy.context)
    wanted = [job.uid for job in runner.queue().jobs]
    current = [row.uid for row in state.rows]
    if wanted != current:
        position = current.index(state.selected) if state.selected in current else 0
        state.rows.clear()
        for uid in wanted:
            state.rows.add().uid = uid
        if state.selected not in wanted:
            state.selected = wanted[min(position, len(wanted) - 1)] if wanted else ""
    return _load_picture(state.selected) or wanted != current


def _tidy(context: Any) -> None:
    """After taking renders off the list: free the disk space of their frozen scenes."""
    sync(context)
    runner.store().collect_garbage()


def _select(context: Any, uid: str) -> None:
    sync(context)
    _state(context).selected = uid
    _load_picture(uid)


def _load_picture(uid: str) -> bool:
    """Load the finished picture of a render when it is new or was made again."""
    job = runner.queue().find(uid)
    if _PICTURES is None or job is None or job.state != core.DONE:
        return False
    path = runner.store().thumbnail_path(uid)
    if not path.is_file():
        return False
    changed = path.stat().st_mtime_ns
    if _PICTURE_TIMES.get(uid) == changed:
        return False
    if uid in _PICTURES:
        del _PICTURES[uid]
    picture = _PICTURES.load(uid, str(path), "IMAGE")
    # Blender reads the file at the first use; ask for the size here so drawing never does.
    _ = picture.image_size[0]
    _PICTURE_TIMES[uid] = changed
    return True


def _tick() -> float:
    """Follow what the runner read from the disk: finished renders, and other open Blenders."""
    if _studio_poll() and sync():
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "PROPERTIES":
                    area.tag_redraw()
    return _TICK_SECONDS


# ---------------------------------------------------------------------------
# Properties: read the queue in memory, write through the runner


def _get(name: str, default: Any) -> Any:
    def getter(self: Any) -> Any:
        job = runner.queue().find(self.uid)
        return default if job is None else getattr(job, name)

    return getter


def _set(name: str) -> Any:
    def setter(self: Any, value: Any) -> None:
        _write(self.uid, name, value)

    return setter


def _write(uid: str, name: str, value: Any) -> None:
    """Change one field of a render that still waits; the others are history."""
    with runner.edit() as queue:
        job = queue.find(uid)
        if job is not None and job.state == core.WAITING:
            setattr(job, name, value)


def _name_set(self: Any, value: str) -> None:
    """The name is also the file name, so it stays legal and unique in the queue."""
    taken = {job.name.casefold() for job in runner.queue().jobs if job.uid != self.uid}
    stem = core.safe_stem(value)
    _write(self.uid, "name", core.unique_stem(stem, lambda name: name.casefold() in taken))


_QUALITIES = (
    (core.QUALITY_SAMPLES, "Samples", "Stop at a number of samples"),
    (core.QUALITY_TIME, "Time", "Stop after a number of minutes"),
)
_SETTINGS = ("width", "height", "quality", "samples", "minutes", "file_format", "folder")
_FORMATS = tuple((key, label, f"Save the image as {label}") for key, label, _ in core.FORMATS)


def _enum_get(name: str, items: tuple[tuple[str, str, str], ...]) -> Any:
    keys = [item[0] for item in items]

    def getter(self: Any) -> int:
        job = runner.queue().find(self.uid)
        return 0 if job is None else keys.index(getattr(job, name))

    return getter


def _enum_set(name: str, items: tuple[tuple[str, str, str], ...]) -> Any:
    def setter(self: Any, value: int) -> None:
        _write(self.uid, name, items[value][0])

    return setter


def _option_get(name: str) -> Any:
    return lambda _self: getattr(runner.queue().options, name)


def _option_set(name: str) -> Any:
    def setter(_self: Any, value: bool) -> None:
        with runner.edit() as queue:
            setattr(queue.options, name, value)

    return setter


def _index_get(self: Any) -> int:
    return next((i for i, row in enumerate(self.rows) if row.uid == self.selected), 0)


def _index_set(self: Any, value: int) -> None:
    if 0 <= value < len(self.rows):
        self.selected = self.rows[value].uid
        _load_picture(self.selected)


class PLINTH_PG_render(bpy.types.PropertyGroup):
    """One render of the queue; only its id is stored here."""

    uid: bpy.props.StringProperty()  # type: ignore[valid-type]
    name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Name",
        description="Name of this render. The image file gets this name too",
        get=_get("name", ""),
        set=_name_set,
    )
    enabled: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Render this one",
        description="Render this one when the queue runs",
        get=_get("enabled", False),
        set=_set("enabled"),
    )
    width: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Width",
        description="Width of the image in pixels",
        subtype="PIXEL",
        min=SIZE_MIN,
        max=SIZE_MAX,
        get=_get("width", SIZE_MIN),
        set=_set("width"),
    )
    height: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Height",
        description="Height of the image in pixels",
        subtype="PIXEL",
        min=SIZE_MIN,
        max=SIZE_MAX,
        get=_get("height", SIZE_MIN),
        set=_set("height"),
    )
    quality: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Quality",
        description="When the image is good enough",
        items=_QUALITIES,
        get=_enum_get("quality", _QUALITIES),
        set=_enum_set("quality", _QUALITIES),
    )
    samples: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Samples",
        description="More samples give a cleaner image and take longer",
        min=1,
        soft_max=4096,
        max=core.SAMPLES_MAX,
        get=_get("samples", 1),
        set=_set("samples"),
    )
    minutes: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Minutes",
        description="How long to spend on this image. More time gives a cleaner image",
        min=0.1,
        soft_max=120.0,
        max=10080.0,
        precision=1,
        step=50,
        get=_get("minutes", 5.0),
        set=_set("minutes"),
    )
    file_format: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Format",
        description="File type of the image",
        items=_FORMATS,
        get=_enum_get("file_format", _FORMATS),
        set=_enum_set("file_format", _FORMATS),
    )
    folder: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Folder",
        description="Where the finished image is saved",
        get=_get("folder", ""),
        set=_set("folder"),
    )


class PLINTH_PG_render_queue(bpy.types.PropertyGroup):
    """``wm.plinth_render_queue``: the list, its selection and the options."""

    rows: bpy.props.CollectionProperty(type=PLINTH_PG_render)  # type: ignore[valid-type]
    selected: bpy.props.StringProperty()  # type: ignore[valid-type]
    index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Render", description="Show this render below", get=_index_get, set=_index_set
    )
    keep_awake: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Keep the computer awake",
        description="Don't let the computer go to sleep before the queue is finished",
        get=_option_get("keep_awake"),
        set=_option_set("keep_awake"),
    )
    pause_live_view: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Pause the live view",
        description="Stop the live view while the queue runs, so the renders finish sooner",
        get=_option_get("pause_live_view"),
        set=_option_set("pause_live_view"),
    )


class PLINTH_PG_render_choice(bpy.types.PropertyGroup):
    """One tick box of Add Several; its name is the text beside the box."""

    kind: bpy.props.StringProperty()  # type: ignore[valid-type]
    key: bpy.props.StringProperty()  # type: ignore[valid-type]
    chosen: bpy.props.BoolProperty()  # type: ignore[valid-type]


# ---------------------------------------------------------------------------
# Operators


class _QueueOperator:
    """An operator on the selected render."""

    bl_options = {"REGISTER"}
    states: tuple[str, ...] = (core.WAITING, core.RENDERING, core.DONE, core.FAILED)

    @classmethod
    def poll(cls, context: Any) -> bool:
        job = selected_job(context)
        return job is not None and job.state in cls.states


class PLINTH_OT_add_render(bpy.types.Operator):
    """Line up a render of the scene as it looks now. Later changes don't affect it"""

    bl_idname = "plinth.add_render"
    bl_label = "Add to Queue"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        if context.scene is None or context.scene.camera is None:
            cls.poll_message_set("The scene needs a camera first")
            return False
        return True

    def execute(self, context: Any):
        try:
            job = snapshot.add_current(context, runner.store())
        except (OSError, RuntimeError) as exc:
            self.report({"ERROR"}, f"This render could not be added to the queue: {exc}")
            return {"CANCELLED"}
        runner.refresh()
        _select(context, job.uid)
        self.report({"INFO"}, f"Added {job.name} to the render queue")
        return {"FINISHED"}


def _columns(kinds: Iterable[str]) -> list[tuple[str, str, str]]:
    """The rows of _KINDS that ``kinds`` need, in that order; one for each multi-material."""
    present = core.in_order(set(kinds))
    return [
        (kind, heading, many)
        for base, heading, many in _KINDS
        for kind in present
        if core.base_kind(kind) == base
    ]


def _count_line(chosen: dict[str, int]) -> tuple[int, str]:
    """How many images the ticks make, and the sum in words. Kinds without a tick stay as is."""
    images = math.prod(chosen.values()) if chosen else 0
    parts = [f"{chosen[kind]} {many}" for kind, _, many in _columns(chosen) if chosen[kind] > 1]
    total = "1 image" if images == 1 else f"{images} images"
    return images, f"{TIMES.join(parts)} = {total}" if parts else total


class PLINTH_OT_add_several_renders(bpy.types.Operator):
    """Line up a render for every combination of cameras, model sets and more"""

    bl_idname = "plinth.add_several_renders"
    bl_label = "Add Several"
    bl_options = {"REGISTER"}

    choices: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        type=PLINTH_PG_render_choice, options={"SKIP_SAVE"}
    )

    @classmethod
    def poll(cls, context: Any) -> bool:
        return PLINTH_OT_add_render.poll(context)

    def invoke(self, context: Any, _event: Any):
        available = picks.choices(context.scene)
        if not available:
            self.report(
                {"INFO"}, "There is nothing to combine yet. Add another camera or model set first"
            )
            return {"CANCELLED"}
        self.choices.clear()
        columns = 0
        for found in available.values():
            columns += math.ceil(len(found) / _CHOICES_PER_COLUMN)
            # Parts can each show another alternative of one multi-material. Ticking them all
            # would add images that nobody asked for.
            one_current = sum(choice.current for choice in found) == 1
            for choice in found:
                item = self.choices.add()
                item.kind = choice.kind
                item.key = choice.key
                item.name = choice.label
                item.chosen = choice.current and one_current
        return context.window_manager.invoke_props_dialog(
            self, width=max(320, 170 * columns), confirm_text="Add to Queue"
        )

    def _chosen(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.choices:
            if item.chosen:
                counts[item.kind] = counts.get(item.kind, 0) + 1
        return counts

    def draw(self, _context: Any) -> None:
        layout = self.layout
        row = layout.row()
        for kind, heading, _many in _columns(item.kind for item in self.choices):
            items = [item for item in self.choices if item.kind == kind]
            col = row.column()
            col.label(text=heading)
            grid = col.grid_flow(columns=math.ceil(len(items) / _CHOICES_PER_COLUMN), align=True)
            for item in items:
                grid.prop(item, "chosen", text=item.name)
        images, line = _count_line(self._chosen())
        layout.separator(type="LINE")
        if images > MAX_IMAGES:
            line = f"{line}. Tick fewer, {MAX_IMAGES} at most"
        layout.label(text=line, icon=icons.WARNING if images > MAX_IMAGES else "NONE")

    def execute(self, context: Any):
        images, _line = _count_line(self._chosen())
        if images == 0:
            self.report({"ERROR"}, "Nothing is ticked. Tick at least one thing to render")
            return {"CANCELLED"}
        if images > MAX_IMAGES:
            self.report(
                {"ERROR"},
                f"That makes {images} images. Tick fewer, {MAX_IMAGES} at most",
            )
            return {"CANCELLED"}
        ticked = {(item.kind, item.key) for item in self.choices if item.chosen}
        chosen = {
            kind: [choice for choice in found if (choice.kind, choice.key) in ticked]
            for kind, found in picks.choices(context.scene).items()
        }
        try:
            jobs = snapshot.add_several(
                context, runner.store(), {kind: found for kind, found in chosen.items() if found}
            )
        except (OSError, RuntimeError) as exc:
            self.report({"ERROR"}, f"These renders could not be added to the queue: {exc}")
            return {"CANCELLED"}
        runner.refresh()
        _select(context, jobs[0].uid)
        noun = "render" if len(jobs) == 1 else "renders"
        self.report({"INFO"}, f"Added {len(jobs)} {noun} to the render queue")
        return {"FINISHED"}


class PLINTH_OT_move_render(_QueueOperator, bpy.types.Operator):
    """Move this render up or down in the queue"""

    bl_idname = "plinth.move_render"
    bl_label = "Move Render"

    step: bpy.props.IntProperty(default=-1, min=-1, max=1)  # type: ignore[valid-type]

    @classmethod
    def description(cls, _context: Any, properties: Any) -> str:
        return f"Render this one {'earlier' if properties.step < 0 else 'later'}"

    def execute(self, context: Any):
        with runner.edit() as queue:
            queue.move(_state(context).selected, self.step)
        sync(context)
        return {"FINISHED"}


class PLINTH_OT_duplicate_render(_QueueOperator, bpy.types.Operator):
    """Add a copy of this render right after it, to try another size or quality"""

    bl_idname = "plinth.duplicate_render"
    bl_label = "Duplicate Render"

    def execute(self, context: Any):
        with runner.edit() as queue:
            copy = queue.duplicate(_state(context).selected)
        if copy is None:
            self.report({"ERROR"}, "Another open Blender has just removed this render")
            return {"CANCELLED"}
        _select(context, copy.uid)
        return {"FINISHED"}


class PLINTH_OT_remove_render(_QueueOperator, bpy.types.Operator):
    """Take this render out of the queue. A finished image stays in its folder"""

    bl_idname = "plinth.remove_render"
    bl_label = "Remove Render"
    states = (core.WAITING, core.DONE, core.FAILED)

    def execute(self, context: Any):
        with runner.edit() as queue:
            queue.remove(_state(context).selected)
        _tidy(context)
        return {"FINISHED"}


class PLINTH_OT_repeat_render(_QueueOperator, bpy.types.Operator):
    """Put this render back in the queue, to render it again"""

    bl_idname = "plinth.repeat_render"
    bl_label = "Render Again"
    states = (core.DONE, core.FAILED)

    def execute(self, context: Any):
        with runner.edit() as queue:
            queue.reset(_state(context).selected)
        sync(context)
        return {"FINISHED"}


class PLINTH_OT_copy_render_settings(_QueueOperator, bpy.types.Operator):
    """Give every render that waits the size, quality, format and folder of this one"""

    bl_idname = "plinth.copy_render_settings"
    bl_label = "Use These Settings for All"

    def execute(self, context: Any):
        with runner.edit() as queue:
            source = queue.find(_state(context).selected)
            waiting = [job for job in queue.jobs if job.state == core.WAITING and job != source]
            for job in waiting:
                for name in _SETTINGS:
                    setattr(job, name, getattr(source, name))
        noun = "render" if len(waiting) == 1 else "renders"
        self.report({"INFO"}, f"Changed {len(waiting)} waiting {noun}")
        return {"FINISHED"}


class PLINTH_OT_tick_renders(bpy.types.Operator):
    """Tick or untick every render that waits"""

    bl_idname = "plinth.tick_renders"
    bl_label = "Tick All"
    bl_options = {"REGISTER"}

    tick: bpy.props.BoolProperty(default=True)  # type: ignore[valid-type]

    def execute(self, _context: Any):
        with runner.edit() as queue:
            for job in queue.jobs:
                if job.state == core.WAITING:
                    job.enabled = self.tick
        return {"FINISHED"}


class PLINTH_OT_clear_finished_renders(bpy.types.Operator):
    """Take the finished renders out of the list. Their images stay in their folders"""

    bl_idname = "plinth.clear_finished_renders"
    bl_label = "Clear Finished"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return runner.queue().counts().done > 0

    def execute(self, context: Any):
        with runner.edit() as queue:
            queue.clear_finished()
        _tidy(context)
        return {"FINISHED"}


class PLINTH_OT_remove_all_renders(bpy.types.Operator):
    """Empty the queue. Finished images stay in their folders"""

    bl_idname = "plinth.remove_all_renders"
    bl_label = "Remove All"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return bool(runner.queue().jobs)

    def invoke(self, context: Any, event: Any):
        return context.window_manager.invoke_confirm(
            self,
            event,
            title="Remove every render from the queue?",
            message="This can't be undone. Finished images stay in their folders.",
            confirm_text="Remove All",
        )

    def execute(self, context: Any):
        with runner.edit() as queue:
            for uid in [job.uid for job in queue.jobs]:
                queue.remove(uid)
        _tidy(context)
        return {"FINISHED"}


class PLINTH_OT_start_render_queue(bpy.types.Operator):
    """Render everything that is ticked, one after another. You can keep working"""

    bl_idname = "plinth.start_render_queue"
    bl_label = "Render Queue"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, _context: Any) -> bool:
        if runner.queue().next_job() is None:
            cls.poll_message_set("Nothing is ticked and waiting. Add a render first")
            return False
        return not runner.is_running() and not runner.runs_elsewhere()

    def execute(self, context: Any):
        try:
            runner.start()
        except OSError as exc:
            self.report({"ERROR"}, f"The render queue could not start: {exc}")
            return {"CANCELLED"}
        if not runner.is_running():
            self.report({"ERROR"}, "Another open Blender is already running this queue")
            return {"CANCELLED"}
        sync(context)
        return {"FINISHED"}


class PLINTH_OT_stop_render_queue(bpy.types.Operator):
    """Stop rendering. The render in progress goes back to waiting and starts over next time"""

    bl_idname = "plinth.stop_render_queue"
    bl_label = "Stop"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return runner.is_running()

    def execute(self, context: Any):
        runner.stop()
        sync(context)
        return {"FINISHED"}


class PLINTH_OT_set_render_folder(_QueueOperator, bpy.types.Operator):
    """Choose the folder where the finished image is saved"""

    # A folder button of Blender's own would add an undo step to the project.
    bl_idname = "plinth.set_render_folder"
    bl_label = "Choose Folder"
    states = (core.WAITING,)

    directory: bpy.props.StringProperty(subtype="DIR_PATH")  # type: ignore[valid-type]
    filter_folder: bpy.props.BoolProperty(  # type: ignore[valid-type]
        default=True, options={"HIDDEN"}
    )

    def invoke(self, context: Any, _event: Any):
        self.directory = str(Path(selected_job(context).folder) / "")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context: Any):
        folder = Path(bpy.path.abspath(self.directory))
        _write(_state(context).selected, "folder", str(folder))
        return {"FINISHED"}


class _OpenOperator(_QueueOperator):
    """Open something of the selected render with the computer's own app for it."""

    missing = ""

    def path(self, job: core.Job) -> Path:
        raise NotImplementedError

    def execute(self, context: Any):
        path = self.path(selected_job(context))
        if not path.exists():
            self.report({"ERROR"}, f"{self.missing} {path}")  # type: ignore[attr-defined]
            return {"CANCELLED"}
        return bpy.ops.wm.path_open(filepath=str(path))


class PLINTH_OT_show_render(_OpenOperator, bpy.types.Operator):
    """Open the finished image"""

    bl_idname = "plinth.show_render"
    bl_label = "Show Image"
    states = (core.DONE,)
    missing = "The image was moved or deleted. It was saved as"

    def path(self, job: core.Job) -> Path:
        return Path(job.output)


class PLINTH_OT_show_render_folder(_OpenOperator, bpy.types.Operator):
    """Open the folder with the finished image"""

    bl_idname = "plinth.show_render_folder"
    bl_label = "Show in Folder"
    states = (core.DONE,)
    missing = "The folder was moved or deleted. It was"

    def path(self, job: core.Job) -> Path:
        return Path(job.output).parent


class PLINTH_OT_show_render_log(_OpenOperator, bpy.types.Operator):
    """Open the notes Blender wrote while rendering this one"""

    bl_idname = "plinth.show_render_log"
    bl_label = "Show Log"
    states = (core.FAILED,)
    missing = "This render has no log. It would be"

    def path(self, job: core.Job) -> Path:
        return runner.store().log_path(job.uid)


# ---------------------------------------------------------------------------
# Panels


class PLINTH_UL_renders(bpy.types.UIList):
    bl_idname = "PLINTH_UL_renders"

    def draw_item(
        self,
        _context: Any,
        layout: Any,
        _data: Any,
        item: Any,
        _icon: int,
        _active_data: Any,
        _active_property: str,
        _index: int = 0,
        _flt_flag: int = 0,
    ) -> None:
        job = runner.queue().find(item.uid)
        if job is None:
            return
        waiting = job.state == core.WAITING
        row = layout.row(align=True)
        if waiting:
            row.prop(item, "enabled", text="")
        else:
            row.label(text="", icon="BLANK1")
        row.label(text="", icon=_row_icon(job))
        name = row.row(align=True)
        name.active = job.enabled or not waiting
        if waiting:
            name.prop(item, "name", text="", emboss=False)
        else:
            name.label(text=job.name, translate=False)
        info = row.row(align=True)
        info.alignment = "RIGHT"
        info.active = False
        info.label(text=_row_info(job))


class PLINTH_MT_render_queue(bpy.types.Menu):
    bl_idname = "PLINTH_MT_render_queue"
    bl_label = "More"

    def draw(self, _context: Any) -> None:
        layout = self.layout
        layout.operator("plinth.repeat_render", icon=icons.RELOAD)
        layout.operator("plinth.copy_render_settings", icon=icons.COPY_SETTINGS)
        layout.separator()
        layout.operator("plinth.tick_renders", text="Tick All", icon=icons.TICKED).tick = True
        layout.operator("plinth.tick_renders", text="Untick All", icon=icons.UNTICKED).tick = False
        layout.separator()
        layout.operator("plinth.clear_finished_renders", icon=icons.RENDER_DONE)
        layout.operator("plinth.remove_all_renders", icon=icons.DELETE)


class _RenderTabPanel:
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "view_layer"

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return _studio_poll()


class PLINTH_PT_render_queue(_RenderTabPanel, bpy.types.Panel):
    """The list, and the button that runs it."""

    bl_idname = "PLINTH_PT_render_queue"
    bl_label = TITLE
    bl_order = 0

    def draw(self, context: Any) -> None:
        layout = self.layout
        state = _state(context)
        row = layout.row(align=True)
        row.operator("plinth.add_render", icon=icons.ADD)
        row.operator("plinth.add_several_renders", text="Add Several...")

        row = layout.row()
        row.template_list(
            "PLINTH_UL_renders", "", state, "rows", state, "index", rows=5, maxrows=12
        )
        col = row.column(align=True)
        col.operator("plinth.move_render", text="", icon=icons.MOVE_UP).step = -1
        col.operator("plinth.move_render", text="", icon=icons.MOVE_DOWN).step = 1
        col.separator()
        col.operator("plinth.duplicate_render", text="", icon=icons.DUPLICATE)
        col.operator("plinth.remove_render", text="", icon=icons.DELETE)
        col.separator()
        col.menu("PLINTH_MT_render_queue", text="", icon=icons.MORE)

        live = runner.live()
        if live is not None:
            layout.progress(text=_progress_text(context, live), factor=live.progress)
        if runner.runs_elsewhere():
            layout.label(text="Another open Blender is running this queue", icon=icons.INFO)
            return
        button = layout.row()
        button.scale_y = 1.6
        if runner.is_running():
            button.operator("plinth.stop_render_queue", icon=icons.CLEAR)
        else:
            button.operator("plinth.start_render_queue", icon=icons.RENDER)


def _characters(context: Any) -> int:
    """About how many characters fit on one line of the column."""
    return max(20, int(context.region.width / context.preferences.system.ui_scale / 7.0))


def _progress_text(context: Any, live: Any) -> str:
    """The name, how far it is and the time left. A long name is cut, never the time."""
    text = f": {_percent(live.progress)}"
    if live.remaining is not None:
        text = f"{text}, {core.format_remaining(live.remaining)}"
    job = runner.queue().find(live.uid)
    name = job.name if job is not None else TITLE
    room = max(8, _characters(context) - len(text))
    return (name if len(name) <= room else f"{name[: room - 1].rstrip(' -')}\u2026") + text


def _wrap(layout: Any, context: Any, text: str, icon: str = "NONE") -> None:
    """A label over as many lines as the column needs."""
    col = layout.column(align=True)
    col.scale_y = 0.8
    for line in textwrap.wrap(text, _characters(context)):
        col.label(text=line, icon=icon, translate=False)
        icon = "BLANK1" if icon != "NONE" else "NONE"


class PLINTH_PT_render_selected(_RenderTabPanel, bpy.types.Panel):
    """The selected render: its settings while it waits, its picture when it is done."""

    bl_idname = "PLINTH_PT_render_selected"
    bl_label = ""
    bl_order = 10

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and selected_row(context) is not None

    def draw_header(self, context: Any) -> None:
        job = selected_job(context)
        if job is not None:
            self.layout.label(text=job.name, translate=False)

    def draw(self, context: Any) -> None:
        layout = self.layout
        job = selected_job(context)
        if job is None:
            return
        if job.state == core.DONE:
            self._draw_done(context, job)
        elif job.state == core.FAILED:
            self._draw_failed(context, job)
        self._draw_settings(selected_row(context), job)
        shown = ", ".join(job.labels)
        if shown or job.project:
            col = layout.column()
            col.active = False
            text = f"{job.project}: {shown}" if shown and job.project else shown or job.project
            _wrap(col, context, text)

    def _draw_done(self, context: Any, job: core.Job) -> None:
        layout = self.layout
        if job.uid in _PICTURES:
            layout.template_icon(icon_value=_PICTURES[job.uid].icon_id, scale=9.0)
        for warning in job.warnings:
            _wrap(layout, context, warning, icons.WARNING)
        row = layout.row(align=True)
        row.operator("plinth.show_render", icon=icons.IMAGE_STYLE)
        row.operator("plinth.show_render_folder", icon=icons.OPEN_FOLDER)
        layout.operator("plinth.repeat_render", icon=icons.RELOAD)

    def _draw_failed(self, context: Any, job: core.Job) -> None:
        layout = self.layout
        _wrap(layout, context, job.message, icons.RENDER_FAILED)
        row = layout.row(align=True)
        row.operator("plinth.repeat_render", icon=icons.RELOAD)
        row.operator("plinth.show_render_log", icon=icons.LOG)

    def _draw_settings(self, item: Any, job: core.Job) -> None:
        layout = self.layout.column()
        layout.enabled = job.state == core.WAITING
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.prop(item, "name")
        size = layout.column(align=True)
        size.prop(item, "width")
        size.prop(item, "height")
        quality = layout.column(align=True)
        quality.row(align=True).prop(item, "quality", expand=True)
        timed = job.quality == core.QUALITY_TIME
        quality.prop(item, "minutes" if timed else "samples")
        layout.prop(item, "file_format")
        folder = layout.row(align=True)
        folder.prop(item, "folder")
        folder.operator("plinth.set_render_folder", text="", icon=icons.OPEN_FOLDER)


class PLINTH_PT_render_options(_RenderTabPanel, bpy.types.Panel):
    """What else happens while the queue runs."""

    bl_idname = "PLINTH_PT_render_options"
    bl_label = "While Rendering"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 20

    def draw(self, context: Any) -> None:
        state = _state(context)
        self.layout.prop(state, "keep_awake")
        self.layout.prop(state, "pause_live_view")


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_render,
    PLINTH_PG_render_queue,
    PLINTH_PG_render_choice,
    PLINTH_OT_add_render,
    PLINTH_OT_add_several_renders,
    PLINTH_OT_move_render,
    PLINTH_OT_duplicate_render,
    PLINTH_OT_remove_render,
    PLINTH_OT_repeat_render,
    PLINTH_OT_copy_render_settings,
    PLINTH_OT_tick_renders,
    PLINTH_OT_clear_finished_renders,
    PLINTH_OT_remove_all_renders,
    PLINTH_OT_start_render_queue,
    PLINTH_OT_stop_render_queue,
    PLINTH_OT_set_render_folder,
    PLINTH_OT_show_render,
    PLINTH_OT_show_render_folder,
    PLINTH_OT_show_render_log,
    PLINTH_UL_renders,
    PLINTH_MT_render_queue,
    PLINTH_PT_render_queue,
    PLINTH_PT_render_selected,
    PLINTH_PT_render_options,
)


def register() -> None:
    global _PICTURES
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.WindowManager.plinth_render_queue = (  # type: ignore[attr-defined]
        bpy.props.PointerProperty(type=PLINTH_PG_render_queue)
    )
    if _PICTURES is None:
        _PICTURES = bpy.utils.previews.new()
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, persistent=True)


def unregister() -> None:
    global _PICTURES
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if _PICTURES is not None:
        bpy.utils.previews.remove(_PICTURES)
        _PICTURES = None
        _PICTURE_TIMES.clear()
    if hasattr(bpy.types.WindowManager, "plinth_render_queue"):
        del bpy.types.WindowManager.plinth_render_queue
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

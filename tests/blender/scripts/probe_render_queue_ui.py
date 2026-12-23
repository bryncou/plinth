# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe: the Render Queue tab shows and changes the queue, never the project.

Run as: blender -b --factory-startup --python probe_render_queue_ui.py -- <extension module>
Nothing is rendered here. Prints one ``RENDER_QUEUE_UI_<name>_OK`` line for each group of checks.
"""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import bpy

MODULE = sys.argv[sys.argv.index("--") + 1]
FINISHED = {"FINISHED"}
PANELS = ("PLINTH_PT_render_queue", "PLINTH_PT_render_selected", "PLINTH_PT_render_options")


def _module(name: str) -> Any:
    return importlib.import_module(f"{MODULE}.{name}")


class FakeLayout:
    """Records what a draw function asks for, and gives itself for every sub-layout."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.props: list[str] = []
        self.operators: list[str] = []
        self.factors: list[float] = []

    def __getattr__(self, name: str) -> Any:
        def call(*args: Any, **kwargs: Any) -> Any:
            if name in {"prop", "prop_enum"}:
                self.props.append(args[1])
                getattr(args[0], args[1])
            if name == "operator":
                self.operators.append(args[0])
                return SimpleNamespace()
            if name == "progress":
                self.factors.append(kwargs["factor"])
            if "text" in kwargs:
                self.texts.append(kwargs["text"])
            return self

        return call


def _draw(name: str) -> FakeLayout:
    """Draw a panel the way Blender does, header first; empty when it isn't shown."""
    cls = getattr(bpy.types, name)
    layout = FakeLayout()
    context = SimpleNamespace(
        window_manager=bpy.context.window_manager,
        # Without a window Blender's own scale is 0.
        preferences=SimpleNamespace(system=SimpleNamespace(ui_scale=1.0)),
        region=SimpleNamespace(width=340),
    )
    if cls.poll(context):
        panel = SimpleNamespace(layout=layout)
        for method in ("_draw_done", "_draw_failed", "_draw_settings"):
            if hasattr(cls, method):
                setattr(panel, method, getattr(cls, method).__get__(panel))
        if hasattr(cls, "draw_header"):
            cls.draw_header(panel, context)
        cls.draw(panel, context)
    return layout


def _draw_all() -> list[FakeLayout]:
    return [_draw(name) for name in PANELS]


def _names(state: Any) -> list[str]:
    return [row.name for row in state.rows]


def _tick(key: str) -> dict[str, Any]:
    """A ticked camera of Add Several."""
    return {"name": key, "kind": "camera", "key": key, "chosen": True}


def check_empty(tab: Any, state: Any) -> None:
    assert tab.tab_text() == "Render Queue"
    tab.sync()
    assert len(state.rows) == 0 and state.index == 0
    main, selected, _options = _draw_all()
    assert "plinth.start_render_queue" in main.operators
    assert not selected.props and not selected.texts, "nothing is selected"
    for name in ("start_render_queue", "stop_render_queue", "remove_render", "move_render"):
        assert not getattr(bpy.ops.plinth, name).poll(), name
    # Blender's own View Layer panels stay out of the Studio.
    whitelist = _module("ui.panel_whitelist")
    left = [
        cls.__name__
        for cls in whitelist._properties_panels_all()
        if getattr(cls, "bl_context", "") == "view_layer" and not whitelist.is_plinth_class(cls)
    ]
    assert not left, left
    print("RENDER_QUEUE_UI_EMPTY_OK")


def check_add(tab: Any, state: Any, runner: Any) -> None:
    bpy.context.scene.render.resolution_percentage = 50
    assert not bpy.data.is_dirty
    assert bpy.ops.plinth.add_render() == FINISHED
    assert bpy.ops.plinth.add_render() == FINISHED
    assert not bpy.data.is_dirty, "adding to the queue must not mark the project as unsaved"
    assert len(state.rows) == 2 == len(runner.queue().jobs)
    assert state.rows[0].name != state.rows[1].name
    assert state.index == 1, "the render that was just added is selected"
    render = bpy.context.scene.render
    assert state.rows[1].width == render.resolution_x // 2, "the size includes the percentage"
    assert tab.tab_text() == "Render Queue (2)"
    camera = bpy.context.scene.camera
    bpy.context.scene.camera = None
    assert not bpy.ops.plinth.add_render.poll(), "a scene without a camera can't be rendered"
    bpy.context.scene.camera = camera
    print("RENDER_QUEUE_UI_ADD_OK")


def check_several(state: Any, runner: Any) -> None:
    scene = bpy.context.scene
    assert bpy.ops.plinth.cam_add() == FINISHED
    assert bpy.ops.plinth.cam_add() == FINISHED
    found = _module("render_queue.picks").choices(scene)["camera"]
    assert len(found) == 3
    before = len(runner.queue().jobs)
    ticks = [_tick(choice.key) for choice in found]
    assert bpy.ops.plinth.add_several_renders(choices=ticks) == FINISHED
    jobs = runner.queue().jobs[before:]
    assert [job.labels[0] for job in jobs] == [choice.label for choice in found]
    assert len({job.snapshot for job in jobs}) == 1, "they share one frozen copy"
    assert state.index == before

    for choices, reason in (
        ([], "Nothing is ticked"),
        ([_tick(str(number)) for number in range(101)], "101 images"),
    ):
        try:
            bpy.ops.plinth.add_several_renders(choices=choices)
        except RuntimeError as error:
            assert reason in str(error), error
        else:
            raise AssertionError(reason)
    assert len(runner.queue().jobs) == before + 3
    line = _module("ui.render_tab")._count_line
    assert line({"camera": 3, "model_set": 2, "environment": 1}) == (
        6,
        "3 cameras \u00d7 2 model sets = 6 images",
    )
    assert line({"camera": 1}) == (1, "1 image")
    print("RENDER_QUEUE_UI_SEVERAL_OK")


def check_copy_settings(state: Any, runner: Any) -> None:
    first, *others = runner.queue().jobs
    with runner.edit() as queue:
        queue.jobs[0].width, queue.jobs[0].samples = 640, 12
        queue.jobs[1].state = "DONE"
    state.selected = first.uid
    names = [job.name for job in runner.queue().jobs]
    assert bpy.ops.plinth.copy_render_settings() == FINISHED
    jobs = runner.queue().jobs
    assert [job.samples == 12 for job in jobs] == [True, False] + [True] * (len(others) - 1), jobs
    assert [job.name for job in jobs] == names, "each keeps its own name"
    with runner.edit() as queue:
        queue.jobs[1].state = "WAITING"
    print("RENDER_QUEUE_UI_COPY_SETTINGS_OK")


def check_fields(state: Any, runner: Any) -> None:
    state.index = 0
    row = state.rows[0]
    uid = row.uid
    row.name = 'Front: "big"/2'
    assert row.name == runner.queue().find(uid).name
    assert not set(row.name) & set(':"/\\'), (row.name, "the name is a file name too")
    row.name = state.rows[1].name
    assert row.name != state.rows[1].name, "two renders never share a file name"
    row.width, row.height, row.samples = 640, 480, 12
    row.quality, row.minutes = "TIME", 2.5
    row.file_format = "OPEN_EXR"
    row.enabled = False
    with tempfile.TemporaryDirectory() as folder:
        assert bpy.ops.plinth.set_render_folder(directory=folder) == FINISHED
        assert Path(row.folder) == Path(folder)
    job = runner.queue().find(uid)
    assert (job.width, job.height, job.samples) == (640, 480, 12)
    assert (job.quality, job.minutes, job.file_format) == ("TIME", 2.5, "OPEN_EXR")
    assert "minutes" in _draw(PANELS[1]).props and "samples" not in _draw(PANELS[1]).props
    row.quality = "SAMPLES"
    assert "samples" in _draw(PANELS[1]).props and "minutes" not in _draw(PANELS[1]).props
    stored = runner.store().load().find(uid)
    assert (stored.width, stored.enabled) == (640, False), "every change is on disk"
    state.pause_live_view = True
    state.keep_awake = False
    options = runner.store().load().options
    assert options.pause_live_view and not options.keep_awake
    state.pause_live_view, state.keep_awake = False, True
    assert not bpy.data.is_dirty, "changing the queue must not mark the project as unsaved"
    print("RENDER_QUEUE_UI_FIELDS_OK")


def check_list(tab: Any, state: Any, runner: Any) -> None:
    order = [row.uid for row in state.rows]
    state.index = 0
    assert bpy.ops.plinth.move_render(step=1) == FINISHED
    assert state.index == 1 and state.selected == order[0], "the selection follows its render"
    assert [row.uid for row in state.rows][:2] == [order[1], order[0]]
    assert bpy.ops.plinth.move_render(step=-1) == FINISHED
    assert state.index == 0
    assert bpy.ops.plinth.duplicate_render() == FINISHED
    assert state.index == 1 and len(state.rows) == len(order) + 1
    assert bpy.ops.plinth.remove_render() == FINISHED
    assert [row.uid for row in state.rows] == order and state.index == 1
    assert bpy.ops.plinth.tick_renders(tick=False) == FINISHED
    assert tab.tab_text() == "Render Queue" and not bpy.ops.plinth.start_render_queue.poll()
    assert bpy.ops.plinth.tick_renders(tick=True) == FINISHED
    assert tab.tab_text() == f"Render Queue ({len(order)})"
    assert bpy.ops.plinth.start_render_queue.poll()
    # A change from outside, for example another open Blender.
    with runner.edit() as queue:
        queue.jobs.reverse()
    tab.sync()
    assert [row.uid for row in state.rows] == order[::-1]
    assert state.selected == order[1]
    print("RENDER_QUEUE_UI_LIST_OK")


def _set_states(runner: Any, core: Any) -> list[str]:
    """One render of each kind: rendering, done, done with a warning, failed, waiting."""
    with runner.edit() as queue:
        running, done, warned, failed, _waiting = queue.jobs
        running.state = core.RENDERING
        done.state = warned.state = core.DONE
        done.seconds, warned.seconds = 134.0, 45.0
        done.output = warned.output = str(Path(tempfile.gettempdir()) / "gone" / "Front.png")
        warned.warnings = ['The camera "Side" is missing. The picture shows the first one.']
        failed.state = core.FAILED
        failed.message = "The computer ran out of memory. Choose a smaller size and try again."
        return [job.uid for job in queue.jobs]


def _row_texts(uid: str) -> list[str]:
    layout = FakeLayout()
    bpy.types.PLINTH_UL_renders.draw_item(
        None, None, layout, None, SimpleNamespace(uid=uid, enabled=True, name=""), 0, None, ""
    )
    return layout.texts


def check_states(tab: Any, state: Any, runner: Any) -> None:
    core = _module("core.render_queue")
    running, done, warned, failed, waiting = _set_states(runner, core)
    tab.sync()
    runner._live = runner.Live(running, 0.436, 95.0, "Sample 440 of 1024", 2, 5)
    try:
        assert tab.tab_text() == "Render Queue: 2 of 5, 43%"
        assert _row_texts(running)[-1] == "43%"
        main = _draw(PANELS[0])
        assert main.factors == [0.436]
        progress = next(text for text in main.texts if "left" in text)
        assert progress.endswith(": 43%, about 2 min left") and len(progress) <= 48, progress
        state.index = 0
        assert not bpy.ops.plinth.remove_render.poll(), "a render in progress can't be removed"
        runner._elsewhere = True
        main = _draw(PANELS[0])
        assert "Another open Blender is running this queue" in main.texts
        assert not {"plinth.start_render_queue", "plinth.stop_render_queue"} & set(main.operators)
    finally:
        runner._live, runner._elsewhere = None, False
    assert _row_texts(done)[-1] == "2 min 14 s"
    assert _row_texts(failed)[-1] == "Failed"
    size = runner.queue().find(waiting)
    assert _row_texts(waiting)[-1] == f"{size.width} \u00d7 {size.height}"

    state.selected = done
    selected = _draw(PANELS[1])
    assert "plinth.show_render" in selected.operators and "name" in selected.props
    row = tab.selected_row(bpy.context)
    before = row.width
    row.width = 99
    assert row.width == before, "a finished render keeps its settings"
    for name in ("show_render", "show_render_folder"):
        try:
            getattr(bpy.ops.plinth, name)()
        except RuntimeError as error:
            assert "moved or deleted" in str(error), error
        else:
            raise AssertionError(name)
    state.selected = warned
    assert any("Side" in text for text in _draw(PANELS[1]).texts)
    state.selected = failed
    selected = _draw(PANELS[1])
    assert "The computer ran out of memory" in " ".join(selected.texts), selected.texts
    assert "plinth.show_render_log" in selected.operators
    assert bpy.ops.plinth.repeat_render() == FINISHED
    assert runner.queue().find(failed).state == core.WAITING
    print("RENDER_QUEUE_UI_STATES_OK")


def check_picture(tab: Any, state: Any, runner: Any) -> None:
    core = _module("core.render_queue")
    uid = next(job.uid for job in runner.queue().jobs if job.state == core.DONE)
    path = runner.store().thumbnail_path(uid)
    path.parent.mkdir(parents=True, exist_ok=True)
    images = bpy.data.images[:]
    for height in (144, 96):
        image = bpy.data.images.new("Probe", 256, height)
        image.filepath_raw, image.file_format = str(path), "PNG"
        image.save()
        bpy.data.images.remove(image)
        # Blender's own thumbnail cache tells files apart by whole seconds.
        os.utime(path, (height, height))
        state.selected = uid
        assert tab.sync(), "a new picture is loaded"
        assert not tab.sync(), "and loaded only once"
        assert tuple(tab._PICTURES[uid].image_size) == (256, height)
    assert bpy.data.images[:] == images, "the picture isn't added to the project"
    assert bpy.ops.plinth.clear_finished_renders() == FINISHED
    assert all(job.state != core.DONE for job in runner.queue().jobs)
    print("RENDER_QUEUE_UI_PICTURE_OK")


def check_many(tab: Any, state: Any, runner: Any) -> None:
    with runner.edit() as queue:
        for job in queue.jobs:
            job.state = "WAITING"
        while len(queue.jobs) < 200:
            queue.duplicate(queue.jobs[-1].uid)
    tab.sync()
    assert len(state.rows) == 200 == len(set(_names(state)))
    state.index = 199
    _draw_all()
    assert bpy.ops.plinth.remove_all_renders() == FINISHED
    assert not runner.queue().jobs and not state.rows and not state.selected
    _draw_all()
    print("RENDER_QUEUE_UI_MANY_OK")


def check_stock(tab: Any) -> None:
    """Leaving Studio hides the tab and brings Blender's View Layer panels back."""
    assert bpy.ops.plinth.open_in_blender() == FINISHED
    assert bpy.types.VIEWLAYER_PT_layer.is_registered
    assert not bpy.types.PLINTH_PT_render_queue.poll(bpy.context)
    assert bpy.ops.preferences.addon_disable(module=MODULE) == FINISHED
    assert not hasattr(bpy.types.WindowManager, "plinth_render_queue")
    assert tab._PICTURES is None and not bpy.app.timers.is_registered(tab._tick)
    print("RENDER_QUEUE_UI_STOCK_OK")


def main() -> None:
    assert bpy.ops.preferences.addon_enable(module=MODULE) == FINISHED
    assert bpy.ops.plinth.open_studio() == FINISHED
    with tempfile.TemporaryDirectory() as folder:
        # A saved project, so that "unsaved changes" means something.
        project = Path(folder) / "Speaker.blend"
        assert bpy.ops.wm.save_as_mainfile(filepath=str(project)) == FINISHED
        tab, runner = _module("ui.render_tab"), _module("render_queue.runner")
        state = bpy.context.window_manager.plinth_render_queue
        with runner.edit() as queue:  # The tests before this one share the queue.
            queue.jobs.clear()
        check_empty(tab, state)
        check_add(tab, state, runner)
        check_several(state, runner)
        bpy.ops.wm.save_mainfile()
        check_copy_settings(state, runner)
        check_fields(state, runner)
        check_list(tab, state, runner)
        check_states(tab, state, runner)
        check_picture(tab, state, runner)
        check_many(tab, state, runner)
        check_stock(tab)


main()

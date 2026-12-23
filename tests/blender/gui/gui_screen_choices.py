# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Click through Choose What Shows in a real Studio window.

Opens the panel, ticks Move and Place Highlight and then every other top-row button, and
untick Models and Folder list with simulated clicks. Asserts the panel stays open while the
boxes are clicked and the top bar changes before it closes. Saves the default, all-top-row
and folders-off screenshots. Run like ``gui_pick_and_highlight.py``.
"""

import importlib
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gui_pick_and_highlight as gui  # noqa: E402  (also opens the Studio and starts `steps`)

FINISHED = {"FINISHED"}
SHOTS = Path(os.environ.get("PLINTH_GUI_SHOTS", "/tmp/plinth-show-hide-shots"))


def mod(name: str):
    return importlib.import_module(f"{gui.MODULE}.{name}")


def screenshot(path: Path) -> np.ndarray:
    """Window pixels, bottom row first, as window/event coordinates."""
    with bpy.context.temp_override(window=gui.window()):
        result = bpy.ops.screen.screenshot(filepath=str(path))
    assert result == FINISHED, result
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(height, width, 4)[..., :3]


def redraw():
    with bpy.context.temp_override(window=gui.window()):
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception:  # noqa: BLE001
            pass


def open_panel(viewport):
    area, region = viewport
    win = gui.window()
    spot = (region.x + region.width // 2, region.y + region.height // 2)
    win.event_simulate(type="MOUSEMOVE", value="NOTHING", x=spot[0], y=spot[1])
    yield
    with bpy.context.temp_override(window=win, area=area, region=region):
        result = bpy.ops.plinth.screen_choices_show()
    assert result == FINISHED, result
    for _ in range(4):
        redraw()
        yield


def close_panel():
    win = gui.window()
    win.event_simulate(type="ESC", value="PRESS")
    yield
    win.event_simulate(type="ESC", value="RELEASE")
    for _ in range(3):
        yield
        redraw()


def click(spot):
    """A popup click: move, press and release each on a separate timer tick."""
    win = gui.window()
    x, y = spot
    win.event_simulate(type="MOUSEMOVE", value="NOTHING", x=x, y=y)
    yield
    win.event_simulate(type="MOUSEMOVE", value="NOTHING", x=x + 1, y=y)
    yield
    win.event_simulate(type="LEFTMOUSE", value="PRESS", x=x + 1, y=y)
    yield
    win.event_simulate(type="LEFTMOUSE", value="RELEASE", x=x + 1, y=y)
    yield
    redraw()
    yield


def _groups(values):
    groups = []
    for value in values:
        if not groups or value > groups[-1][1] + 1:
            groups.append([value, value])
        else:
            groups[-1][1] = value
    return groups


PANEL_BACKGROUND = 23.0 / 255.0


def _panel_mask(pixels: np.ndarray) -> np.ndarray:
    """Pixels of Blender's dark popup background (the viewport keeps sampling behind it)."""
    tolerance = 2.0 / 255.0
    return np.all(np.abs(pixels - PANEL_BACKGROUND) <= tolerance, axis=2)


def find_panel_rect(pixels: np.ndarray, area) -> tuple[int, int, int, int]:
    """Bounding box (left, bottom, right, top) of the dark popup inside the viewport."""
    mask = _panel_mask(pixels)[
        area.y : area.y + area.height, area.x : area.x + area.width
    ]
    row_counts = mask.sum(axis=1)
    col_counts = mask.sum(axis=0)
    assert row_counts.max() > 50 and col_counts.max() > 50, (
        int(row_counts.max()),
        int(col_counts.max()),
    )
    rows = np.flatnonzero(row_counts > max(30, int(row_counts.max() * 0.2)))
    cols = np.flatnonzero(col_counts > max(30, int(col_counts.max() * 0.2)))
    assert len(rows) > 50 and len(cols) > 50, (len(rows), len(cols))
    return (
        int(area.x + cols[0]),
        int(area.y + rows[0]),
        int(area.x + cols[-1]) + 1,
        int(area.y + rows[-1]) + 1,
    )


def panel_present(pixels: np.ndarray, rect) -> bool:
    """Whether the popup's dark background still fills its rectangle."""
    left, bottom, right, top = rect
    region = pixels[bottom:top, left:right]
    return float(_panel_mask(region).mean()) > 0.15


def checkbox_rows(pixels: np.ndarray, rect, right_column: bool, count: int):
    """Centres of the checkbox rows in one panel column, top to bottom."""
    left, bottom, right, top = rect
    middle = (left + right) // 2
    x0, x1 = (left + 4, middle - 2) if not right_column else (middle + 4, right - 4)
    band = pixels[bottom:top, x0:x1]
    bright = band.mean(axis=2) > 0.35
    row_groups = _groups(np.flatnonzero(bright.any(axis=1)))
    assert len(row_groups) >= count + 1, row_groups
    # Bottom-row-first pixels: the header label is the topmost group.
    row_groups.sort(key=lambda group: group[1], reverse=True)
    chosen = row_groups[1 : count + 1]
    spots = []
    for y0, y1 in chosen:
        columns = np.flatnonzero(bright[y0 : y1 + 1].any(axis=0))
        x_groups = _groups(columns)
        assert x_groups, (y0, y1)
        first = x_groups[0]
        spots.append((x0 + (first[0] + first[1]) // 2, bottom + (y0 + y1) // 2))
    return spots


def _top_changed(first: np.ndarray, second: np.ndarray) -> bool:
    strip = 52
    diff = np.abs(first[-strip:] - second[-strip:]).max(axis=2) > 0.08
    return int(diff.sum()) > 100


def steps():
    win = gui.window()
    viewport = gui.viewport()
    screen_choices = mod("ui.screen_choices")
    choices_core = mod("core.screen_choices")
    contract = mod("ui.screen_contract")
    asset_browser = mod("ui.asset_browser")
    ui = bpy.context.window_manager.plinth_ui
    show = ui.show
    temp_resources = os.environ.get("BLENDER_USER_RESOURCES")
    assert temp_resources, "GUI test needs a throw-away BLENDER_USER_RESOURCES"
    choices_path = screen_choices._path().resolve()
    assert Path(temp_resources).resolve() in choices_path.parents, choices_path
    original_values = dict(screen_choices.choices())
    original_file = (
        choices_path.read_text(encoding="utf-8") if choices_path.is_file() else None
    )
    SHOTS.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="plinth-gui-choices-"))
    counter = [0]

    def capture(name: str) -> np.ndarray:
        counter[0] += 1
        path = work / f"{counter[0]:02d}_{name}.png"
        return screenshot(path)

    try:
        for _ in range(24):
            redraw()
            yield
        assert show.top_move is False, "top row should start with Move off"
        assert show.top_place_highlight is False, "top row should start with Place Highlight off"
        assert show.lib_folders is True and show.lib_models is True

        default_pixels = capture("default_closed")
        yield
        yield from open_panel(viewport)
        opened = capture("opened")
        yield
        rect = find_panel_rect(opened, viewport[0])
        print(f"[screen-choices] popup rect {rect}", flush=True)
        width, height = rect[2] - rect[0], rect[3] - rect[1]
        assert width > 300 and height > 200, rect
        left_spots = checkbox_rows(opened, rect, False, 8)
        right_spots = checkbox_rows(opened, rect, True, 9)

        default_shot = capture("default_open")
        screenshot(SHOTS / "default.png")
        yield
        assert _top_changed(default_pixels, default_shot) is False
        assert panel_present(default_shot, rect), "the panel did not open"

        # Tick Move and Place Highlight with clicks on the popup. Both stay on, so the
        # panel stayed open between the two clicks.
        yield from click(left_spots[1])
        assert show.top_move is True, "clicking Move did not tick it"
        yield from click(left_spots[2])
        assert show.top_place_highlight is True, "clicking Place Highlight did not tick it"
        after_two = capture("after_two")
        yield
        assert panel_present(after_two, rect), "the panel closed on the first click"
        assert _top_changed(default_pixels, after_two), "the top row did not change"

        # Tick the remaining top-row buttons so the screenshot shows all eight.
        for index in (0, 3, 4, 5, 6, 7):
            yield from click(left_spots[index])
        for key in (choice.key for choice in choices_core.choices_in(choices_core.GROUP_TOP)):
            assert getattr(show, key) is True, key
        for _ in range(3):
            redraw()
            yield
        all_top = capture("all_top")
        screenshot(SHOTS / "top-row-all.png")
        yield
        assert panel_present(all_top, rect), "the panel closed while ticking the top row"
        assert _top_changed(default_pixels, all_top), "all top-row buttons did not show"

        # Untick Models while the Library shows only Models: the Library must show everything
        # again, not just move the highlight to All. The headless suite has no params to check.
        params = asset_browser.asset_params()
        ui.library_category = "MODELS"
        assert params.catalog_id, "the Library did not switch to Models"
        yield from click(right_spots[6])
        assert show.lib_models is False, "clicking Models did not untick it"
        assert ui.library_category == "ALL", ui.library_category
        shown = params.asset_catalog_visibility
        assert shown == "ALL", f"the Library still shows only Models: {shown}"
        # Folder list, with a click as well.
        yield from click(right_spots[0])
        assert show.lib_folders is False, "clicking Folder list did not untick it"
        for _ in range(4):
            redraw()
            yield
        folders_off = capture("folders_off")
        screenshot(SHOTS / "folders-off.png")
        yield
        assert panel_present(folders_off, rect), "the panel closed when Folder list was unticked"
        library = contract.library_area(win.screen)
        assert library is not None
        assert library.spaces.active.show_region_toolbar is False, "the column stayed open"
        entries = asset_browser.visible_category_entries()
        assert "ALL" in entries and "MODELS" not in entries, entries
        assert _top_changed(default_pixels, folders_off), "the top row reverted"

        # Close the panel: it goes away and the changed top row and Library stay.
        yield from close_panel()
        after_close = capture("after_close")
        yield
        assert not panel_present(after_close, rect), "the panel did not close"
        assert _top_changed(default_pixels, after_close), "the top row reverted on close"
        assert contract.library_area(win.screen).spaces.active.show_region_toolbar is False
    finally:
        state = screen_choices.choices()
        state.clear()
        state.update(original_values)
        try:
            if original_file is None:
                if choices_path.is_file():
                    choices_path.unlink()
            else:
                choices_path.write_text(original_file, encoding="utf-8")
        except OSError:
            pass
        screen_choices._set_folders_visible(original_values.get("lib_folders", True))
        try:
            ui.library_category = "ALL"
        except Exception:  # noqa: BLE001
            pass
        screen_choices.redraw()
        try:
            import shutil

            shutil.rmtree(work, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass


gui.steps = steps
gui.OK_MESSAGE = "SCREEN_CHOICES_GUI_OK"

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Click through picking and Place Highlight in a real Studio window.

Clicks, keys and drags go through Blender's own event queue, so this catches what the headless
suite cannot: which shortcut wins, what a click picks and whether a tool waits for its click.
Run it with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` directory::

    BLENDER_USER_RESOURCES=<temp user dir> \\
        blender --enable-event-simulate --python tests/blender/gui/gui_pick_and_highlight.py

Blender quits by itself. Exit status 0 and ``PICK_AND_HIGHLIGHT_OK`` mean every step held.
"""

import importlib
import os
import sys
import traceback

import bpy
from bpy_extras import view3d_utils
from mathutils import Vector

MODULE = os.environ.get("PLINTH_MODULE", "bl_ext.user_default.plinth")
STEP_SECONDS = 0.25
OK_MESSAGE = "PICK_AND_HIGHLIGHT_OK"

bpy.context.preferences.view.show_splash = False


def window():
    return bpy.context.window_manager.windows[0]


def viewport():
    area = next(area for area in window().screen.areas if area.type == "VIEW_3D")
    return area, next(region for region in area.regions if region.type == "WINDOW")


def part(name):
    return window().scene.objects[name]


def spot_on(name, across: float, deep: float, up: float):
    """World point in a part's bounding box; each number runs from 0 to 1 along one side."""
    obj = part(name)
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    low = [min(corner[axis] for corner in corners) for axis in range(3)]
    high = [max(corner[axis] for corner in corners) for axis in range(3)]
    return [a + (b - a) * t for a, b, t in zip(low, high, (across, deep, up), strict=True)]


def picked():
    layer = window().view_layer
    return layer.objects.active.name, sorted(obj.name for obj in layer.objects.selected)


def key_light():
    return part("Softbox Key")


def at(point) -> tuple[int, int]:
    """Window position of a world point in the Studio view."""
    area, region = viewport()
    spot = view3d_utils.location_3d_to_region_2d(
        region, area.spaces.active.region_3d, Vector(point)
    )
    return int(region.x + spot.x), int(region.y + spot.y)


def background() -> tuple[int, int]:
    _area, region = viewport()
    return region.x + region.width // 8, region.y + region.height // 2


def move(spot) -> None:
    window().event_simulate(type="MOUSEMOVE", value="NOTHING", x=spot[0], y=spot[1])


def send(kind: str, value: str, spot) -> None:
    window().event_simulate(type=kind, value=value, x=spot[0], y=spot[1])


def tap(kind: str, spot) -> None:
    move(spot)
    send(kind, "PRESS", spot)
    send(kind, "RELEASE", spot)


def steps():
    """Each ``yield`` lets Blender handle the events and redraw before the next check."""
    driver = at(spot_on("Speaker Driver", 0.5, 0.0, 0.5))
    top = at(spot_on("Speaker Body", 0.5, 0.5, 1.0))
    top_further = at(spot_on("Speaker Body", 0.8, 0.8, 1.0))
    driver_picked = ("Speaker Driver", ["Speaker Driver"])

    tap("LEFTMOUSE", driver)
    yield
    assert picked() == driver_picked, picked()
    area, _region = viewport()
    assert area.spaces.active.overlay.show_outline_selected, "the picked part has no outline"

    tap("LEFTMOUSE", background())
    yield
    assert picked()[1] == [], f"a click on the background picked {picked()}"

    tap("LEFTMOUSE", driver)
    yield
    assert picked() == driver_picked, picked()

    tap("TAB", driver)
    yield
    assert bpy.context.mode == "OBJECT", "Tab opened Edit Mode in the Studio"

    start = key_light().location.copy()
    tap("H", top)
    yield
    assert not part("Speaker Driver").hide_get(), "H hid the picked part"
    tap("LEFTMOUSE", background())
    yield
    assert (key_light().location - start).length < 1.0e-6, "a click beside the product counts"
    tap("LEFTMOUSE", top)
    yield
    placed = key_light().location.copy()
    assert (placed - start).length > 1.0e-3, "Place Highlight did not move the light"
    assert picked() == driver_picked, "Place Highlight changed the pick"

    tap("H", top)
    yield
    send("LEFTMOUSE", "PRESS", top)
    yield
    move(top_further)
    yield
    assert (key_light().location - placed).length > 1.0e-3, "the highlight does not slide"
    tap("ESC", top_further)
    yield
    send("LEFTMOUSE", "RELEASE", top_further)
    yield
    assert (key_light().location - placed).length < 1.0e-6, "Esc must put the light back"

    # The tool is over: the next click picks again.
    tap("LEFTMOUSE", background())
    yield
    assert picked()[1] == [], picked()


def finish(status: int) -> None:
    sys.stdout.flush()
    os._exit(status)  # no "save changes?" question


def run(walk):
    try:
        next(walk)
    except StopIteration:
        print(OK_MESSAGE, flush=True)
        finish(0)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        finish(1)
    return STEP_SECONDS


def start_walk():
    walk = steps()
    bpy.app.timers.register(lambda: run(walk), persistent=True)


def open_studio():
    if MODULE not in bpy.context.preferences.addons:
        bpy.ops.preferences.addon_enable(module=MODULE)
    shell = importlib.import_module(f"{MODULE}.ui.studio_shell")
    with bpy.context.temp_override(window=window()):
        bpy.ops.plinth.open_studio()
    assert shell is not None
    # The Studio lays out its editors over the first seconds.
    bpy.app.timers.register(start_walk, first_interval=5.0, persistent=True)


bpy.app.timers.register(open_studio, first_interval=1.0, persistent=True)

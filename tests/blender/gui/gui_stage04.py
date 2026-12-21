# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive the real GUI Blender through the Stage 04 Library panel and capture screenshots.

Not part of the headless suite: this script needs a visible Blender window (it is launched
by hand, e.g. on macOS with a display). It enables the extension, opens Plinth Studio, imports
tests/data/assembly_colours.step with Finish Rules, frames the product, then drives the GPU
Library panel and the drop/eyedropper operators with synthetic events (the same handlers the
modal input operator calls), asserts the resulting material/visibility state and the rendered
viewport pixels, exercises undo/redo (including undoing a unique-copy drop), and saves a
screenshot after each visual step. The drop mode comes from the Library header's
``wm.plinth_ui.drop_mode`` setting (Stage 01b Step B replaced Shift/Alt drops).

The splash screen is turned off before the window opens (``show_splash = False`` at the top of
this script, and the temp user prefs should also store it), so every screenshot shows the
rendered product and the live panel. The drop steps save a before/after pair and compare the
centre RENDERED viewport pixels to prove the new finish actually reached the rendered view.

Run with::

    PLINTH_WORKER_PYTHON=<worker venv python> PLINTH_REPO_ROOT=<repo> \
        BLENDER_USER_RESOURCES=<temp dir with the extension installed> \
        blender --factory-startup --python tests/blender/gui/gui_stage04.py

Environment: PLINTH_GUI_LOG (default /tmp/gui_stage04.log), PLINTH_GUI_SHOTS (default
/tmp/stage04-shots). The log ends with GUI_DONE on success.
"""

import importlib
import json
import os
import time
import traceback
from pathlib import Path

import bpy
import numpy as np
from bpy_extras import view3d_utils

MODULE = os.environ.get("PLINTH_MODULE", "bl_ext.user_default.plinth")
LOG = Path(os.environ.get("PLINTH_GUI_LOG", "/tmp/gui_stage04.log"))
SHOTS = Path(os.environ.get("PLINTH_GUI_SHOTS", "/tmp/stage04-shots"))
REPO = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd()))
STEP_FILE = REPO / "tests" / "data" / "assembly_colours.step"

# No splash popup over the viewport in the captured screenshots.
bpy.context.preferences.view.show_splash = False


def log(*args):
    text = " ".join(str(arg) for arg in args)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(text + "\n")


def mod(name):
    return importlib.import_module(f"{MODULE}.{name}")


class Ev:
    """Stand-in for a bpy event: only the attributes the panel handlers read."""

    def __init__(self, kind, value="PRESS", x=0.0, y=0.0, shift=False, alt=False, text=""):
        self.type = kind
        self.value = value
        self.mouse_x = float(x)
        self.mouse_y = float(y)
        self.mouse_region_x = float(x)
        self.mouse_region_y = float(y)
        self.shift = shift
        self.ctrl = False
        self.alt = alt
        self.oskey = False
        self.unicode = text


def window():
    return bpy.context.window_manager.windows[0]


def view3d_areas(win):
    return [area for area in win.screen.areas if area.type == "VIEW_3D"]


def main_area(win):
    return max(view3d_areas(win), key=lambda area: area.width * area.height)


def region_of(area):
    return next(region for region in area.regions if region.type == "WINDOW")


class Ctx:
    """temp_override around the window (and optionally an area) from a timer callback."""

    def __init__(self, area=None):
        self.area = area

    def __enter__(self):
        win = window()
        overrides = {"window": win, "scene": win.scene, "view_layer": win.view_layer}
        self._cm = bpy.context.temp_override(**overrides)
        self._cm.__enter__()
        self._cm2 = None
        if self.area is not None:
            self._cm2 = bpy.context.temp_override(
                **overrides, area=self.area, region=region_of(self.area)
            )
            self._cm2.__enter__()
        return bpy.context

    def __exit__(self, *exc):
        if self._cm2 is not None:
            self._cm2.__exit__(*exc)
        self._cm.__exit__(*exc)
        return False


def left_geometry(win):
    studio_core = mod("core.studio")
    areas = view3d_areas(win)
    assert len(areas) == 4, [area.type for area in win.screen.areas]
    rects = [(area.x, area.y, area.width, area.height) for area in areas]
    roles = list(studio_core.assign_viewport_roles(rects))
    left = areas[roles.index(studio_core.ROLE_LEFT)]
    return left, region_of(left)


def layout_of(win):
    lp = mod("ui.library_panel")
    left, region = left_geometry(win)
    with Ctx(left) as ctx:
        scale = lp._scale_for(ctx)
        layout = lp.compute_layout(ctx, region.width, region.height, scale)
    return left, region, layout


def to_window(area, region, lx, ly_top):
    # Region.x / Region.y are window coordinates of the region's bottom-left corner.
    return (
        float(region.x + lx),
        float(region.y + (region.height - ly_top)),
    )


def center(rect):
    rx, ry, rw, rh = rect
    return rx + rw * 0.5, ry + rh * 0.5


def redraw(win):
    with Ctx():
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception as exc:  # noqa: BLE001
            log("redraw_timer failed", repr(exc))


def redraw_pump(win, seconds):
    """Redraw + sleep so the Cycles RENDERED viewport renders the latest scene changes."""
    steps = max(1, int(round(float(seconds) / 0.2)))
    for _ in range(steps):
        redraw(win)
        time.sleep(0.2)
    redraw(win)
    redraw(win)


def shot(name, settle=0.6):
    win = window()
    redraw_pump(win, settle)
    path = SHOTS / name
    with Ctx():
        result = bpy.ops.screen.screenshot(filepath=str(path))
    log("SHOT", name, result, path.stat().st_size if path.is_file() else None)


def shot_rendered(name, settle=1.4):
    """Screenshot after the Cycles rendered viewport had time to pick up the change."""
    shot(name, settle=settle)


def _load_pixels(name):
    image = bpy.data.images.load(str(SHOTS / name), check_existing=False)
    try:
        width, height = (int(value) for value in image.size)
        raw = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(raw)
        return width, height, raw.reshape(height, width, 4)[:, :, :3]
    finally:
        bpy.data.images.remove(image)


def viewport_diff(before, after, threshold=0.012):
    """Changed-pixel count and bbox between two screenshots inside the centre viewport."""
    width_a, height_a, pixels_a = _load_pixels(before)
    width_b, height_b, pixels_b = _load_pixels(after)
    assert (width_a, height_a) == (width_b, height_b), (width_a, height_a, width_b, height_b)
    area = main_area(window())
    x0 = max(0, int(area.x))
    y0 = max(0, int(area.y))
    x1 = min(width_a, int(area.x + area.width))
    y1 = min(height_a, int(area.y + area.height))
    delta = np.abs(pixels_a[y0:y1, x0:x1] - pixels_b[y0:y1, x0:x1]).sum(axis=2)
    changed = delta > threshold
    count = int(changed.sum())
    bbox = None
    if count:
        rows, cols = np.nonzero(changed)
        # Screenshot coordinates are top-left based; Blender image pixels are bottom-left.
        bbox = [
            int(cols.min() + x0),
            int(height_a - 1 - (rows.max() + y0)),
            int(cols.max() + x0),
            int(height_a - 1 - (rows.min() + y0)),
        ]
    return {
        "changed": count,
        "bbox": bbox,
        "viewport_px": int(changed.size),
        "width": width_a,
        "height": height_a,
    }


def product_screen_bounds(win):
    """Screen-space bbox of the imported parts (excluding the studio floor/camera)."""
    from mathutils import Vector

    area = main_area(win)
    region = region_of(area)
    rv3d = next(space.region_3d for space in area.spaces if space.type == "VIEW_3D")
    xs = []
    ys = []
    with Ctx(area):
        for obj in win.scene.objects:
            if obj.type != "MESH" or obj.name == "Backdrop Floor":
                continue
            for corner in obj.bound_box:
                world = obj.matrix_world @ Vector(corner)
                local = view3d_utils.location_3d_to_region_2d(region, rv3d, world)
                if local is None:
                    continue
                xs.append(float(local.x))
                ys.append(float(local.y))
    if not xs:
        return None
    return {
        "x0": min(xs),
        "y0": min(ys),
        "x1": max(xs),
        "y1": max(ys),
        "width": max(xs) - min(xs),
        "height": max(ys) - min(ys),
    }


def handle(event, area=None):
    """Send one event through library_panel.handle_event (as plinth.inspector_input does)."""
    lp = mod("ui.library_panel")
    target = area if area is not None else main_area(window())
    with Ctx(target) as ctx:
        return lp.handle_event(ctx, event)


def click_panel(win, lx, ly_top, shift=False, alt=False):
    """Press + release at a panel-local point (top-left origin)."""
    left, region, _layout = layout_of(win)
    wx, wy = to_window(left, region, lx, ly_top)
    handle(Ev("LEFTMOUSE", "PRESS", wx, wy, shift=shift, alt=alt), area=left)
    handle(Ev("LEFTMOUSE", "RELEASE", wx, wy, shift=shift, alt=alt), area=left)


def type_text(text):
    for char in text:
        handle(Ev("TEXTINPUT", "PRESS", 0.0, 0.0, text=char))


def backspace(count):
    for _ in range(count):
        handle(Ev("BACK_SPACE", "PRESS"))


def parts():
    """Every mesh part with its material slots, by object name."""
    info = {}
    for obj in window().scene.objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        slots = []
        for material in obj.data.materials:
            if material is None:
                slots.append({"name": "", "finish_id": "", "asset": "", "unique": False})
                continue
            slots.append(
                {
                    "name": material.name,
                    "finish_id": str(material.get("plinth_finish_id", "")),
                    "asset": str(material.get("plinth_asset_name", "")),
                    "unique": bool(material.get("plinth_unique_copy")),
                }
            )
        info[obj.name] = slots
    return info


def find_drop_point(win, object_name):
    """Find a window point in the main viewport where a raycast hits ``object_name``."""
    drops = mod("ui.drops")
    area = main_area(win)
    region = region_of(area)
    rv3d = next(space.region_3d for space in area.spaces if space.type == "VIEW_3D")
    obj = win.scene.objects.get(object_name)
    if obj is None:
        return None
    step = max(1, len(obj.data.vertices) // 32)
    corners = [obj.matrix_world @ v.co for v in obj.data.vertices[::step]]
    candidates = []
    if corners:
        avg = sum(corners, corners[0] * 0.0) / len(corners)
        candidates.append(avg)
        candidates.extend(corners)
    debug = {"projected": 0, "outside": 0, "miss": 0, "hits": {}}
    with Ctx(area) as ctx:
        for point in candidates:
            local = view3d_utils.location_3d_to_region_2d(region, rv3d, point)
            if local is None:
                continue
            debug["projected"] += 1
            if not (4 <= local.x < region.width - 4 and 4 <= local.y < region.height - 4):
                debug["outside"] += 1
                continue
            wx = float(region.x + local.x)
            wy = float(region.y + local.y)
            hit = drops._hit_under_mouse(ctx, Ev("MOUSEMOVE", "NOTHING", wx, wy))
            if hit is None:
                debug["miss"] += 1
            else:
                name = hit["object"].name
                debug["hits"][name] = debug["hits"].get(name, 0) + 1
            if hit is not None and hit["object"].name == object_name:
                return wx, wy, hit
    log(
        "DROP_POINT_MISS",
        object_name,
        "area", area.x, area.y, area.width, area.height,
        "region", region.x, region.y, region.width, region.height,
        "rv3d", round(rv3d.view_distance, 4),
        [round(v, 4) for v in rv3d.view_location],
        list(rv3d.view_rotation),
        "hidden", obj.hide_get(), obj.hide_viewport, "visible", obj.visible_get(),
        "matrix_translation", [round(v, 4) for v in obj.matrix_world.translation],
        "evaluated_translation", [
            round(v, 4)
            for v in obj.evaluated_get(
                bpy.context.evaluated_depsgraph_get()
            ).matrix_world.translation
        ],
        "debug", debug,
    )
    return None


def set_drop_mode(mode):
    """Choose the Library header's Drop applies to setting (Stage 01b Step B).

    Stage 04's Shift-drop (linked) and Alt-drop (unique) are gone: a drop takes its mode from
    ``wm.plinth_ui.drop_mode`` (replace / linked / unique).
    """
    wm = bpy.context.window_manager
    wm.plinth_ui.drop_mode = mode
    assert wm.plinth_ui.drop_mode == mode, (wm.plinth_ui.drop_mode, mode)


def drag_finish(win, asset_name, object_name, mode="replace"):
    """Drag a thumbnail from the Library panel onto a part: press, move, release."""
    set_drop_mode(mode)
    try:
        return _drag_finish(win, asset_name, object_name)
    finally:
        set_drop_mode("replace")


def _drag_finish(win, asset_name, object_name):
    left, region, layout = layout_of(win)
    def matches(asset):
        return asset.name == asset_name or asset.finish_id == asset_name

    thumb = next((t for t in layout["thumbs"] if matches(t["asset"])), None)
    if thumb is None:
        names = [(t["asset"].name, t["asset"].finish_id) for t in layout["thumbs"]]
        raise AssertionError(f"{asset_name} not in grid: {names}")
    tx, ty = center(thumb["rect"])
    wx0, wy0 = to_window(left, region, tx, ty)
    handle(Ev("LEFTMOUSE", "PRESS", wx0, wy0), area=left)
    point = find_drop_point(win, object_name)
    if point is None:
        raise AssertionError(f"no screen point hits {object_name}")
    wx1, wy1, hit = point
    area = main_area(win)
    handle(Ev("MOUSEMOVE", "NOTHING", wx0 + 16.0, wy0 + 6.0), area=left)
    handle(Ev("MOUSEMOVE", "NOTHING", wx1, wy1), area=area)
    handle(Ev("LEFTMOUSE", "RELEASE", wx1, wy1), area=area)
    return hit


# ---------------------------------------------------------------------------
# Step driver

STEPS = []
S = {}
_INDEX = [0]


def step(fn):
    STEPS.append(fn)
    return fn


def panel_state():
    return mod("ui.library").state()


def search_for(win, text):
    """Click the search box, clear it and type ``text`` (real key events)."""
    state = panel_state()
    left, region, layout = layout_of(win)
    sx, sy = center(layout["search"])
    click_panel(win, sx, sy)
    assert state.search_focus, "search box did not take focus"
    backspace(len(state.search))
    type_text(text)
    assert state.search == text, (state.search, text)


@step
def s_import():
    win = window()
    scene = win.scene
    log("STARTUP_OBJECTS", sorted(obj.name for obj in scene.objects))
    for obj in list(scene.objects):
        if obj.type == "MESH" and obj.name != "Backdrop Floor":
            bpy.data.objects.remove(obj, do_unlink=True)
    S["wait"] = 0
    with Ctx(main_area(win)):
        result = bpy.ops.plinth.import_cad(
            "EXEC_DEFAULT",
            filepath=str(STEP_FILE),
            apply_finish_rules=True,
        )
    log("IMPORT_CALL", result)


@step
def s_wait_import():
    scene = window().scene
    meshes = [obj for obj in scene.objects if obj.type == "MESH"]
    report = scene.get("plinth_rules_report")
    S["wait"] += 1
    if not (meshes and report) and S["wait"] < 60:
        return "retry"
    log("IMPORT_DONE", "waits", S["wait"], "parts", len(meshes))
    log("RULES_REPORT", report)
    win = window()
    with Ctx(main_area(win)):
        log("FRAME", bpy.ops.plinth.frame_all("EXEC_DEFAULT"))
        # Baseline undo step for the imported scene (the real Import dialog's operator
        # finishes from Blender's UI, where Blender pushes this step for it).
        log("BASE_UNDO_PUSH", bpy.ops.ed.undo_push("EXEC_DEFAULT", message="Import CAD"))
    area = main_area(win)
    space = area.spaces.active
    rv3d = space.region_3d
    bounds = product_screen_bounds(win)
    log(
        "VIEW_AFTER_FRAME",
        space.shading.type,
        "location", [round(v, 3) for v in rv3d.view_location],
        "distance", round(rv3d.view_distance, 3),
        "product_px", None if bounds is None else {k: round(v, 1) for k, v in bounds.items()},
    )
    # The framed product must be large in the RENDERED viewport (the camera/floor must not
    # pull the view out until the product is a speck).
    assert bounds is not None
    assert bounds["width"] > 200.0 and bounds["height"] > 80.0, bounds


@step
def s_shot_library():
    lp = mod("ui.library_panel")
    library = mod("ui.library")
    S["info0"] = parts()
    log("PARTS_AFTER_RULES", json.dumps(S["info0"], sort_keys=True))
    info = S["info0"]
    assert info["Bracket"][0]["finish_id"] == "aluminium_bead_blast", info["Bracket"]
    assert info["Insert"][0]["finish_id"] == "aluminium_bead_blast", info["Insert"]
    assert info["Housing Base"][0]["name"] == "CAD #C0392B", info["Housing Base"]
    assert len(info["Face Plate"]) == 3, info["Face Plate"]
    left, region, layout = layout_of(window())
    log(
        "LAYOUT",
        "tabs", [tab["label"] for tab in layout["tabs"]],
        "folders", len(layout["folders"]),
        "thumbs", len(layout["thumbs"]),
        "tree", len(layout["tree"]),
        "grid", layout.get("grid_info"),
    )
    # The Folders/Flat list button, the size label and the slider must not overlap.
    flat = layout["buttons"]["flat"]
    label = layout["size_label"]
    slider = layout["slider"]
    log(
        "LAYOUT_CONTROLS",
        "flat", [round(v, 1) for v in flat],
        "size_label", [round(v, 1) for v in label],
        "slider", [round(v, 1) for v in slider],
    )
    assert flat[0] + flat[2] <= label[0], (flat, label)
    assert label[0] + label[2] <= slider[0], (label, slider)
    log("LAYOUT_NO_OVERLAP", "Folders button, size label and slider do not overlap")
    # Every listed Plinth finish has a non-empty preview texture in the panel's GPU source.
    with Ctx():
        index = library.get_index()
        plinth = [asset for asset in index.assets if asset.library == "Plinth Finishes"]
    preview_results: dict[str, bool] = {}
    preview_errors: list[str] = []
    wanted = [asset.key for asset in plinth]

    def probe_previews():
        for key in wanted:
            if key in preview_results:
                continue
            try:
                texture = lp._texture_for(key)
                # Uploading the texture is not enough: the textured quad shader must also draw
                # (a GPU API error here used to fall back to flat swatches silently). Draw it
                # off-screen in the same draw handler and require success.
                drawn = texture is not None and lp._draw_texture(
                    texture, -128.0, -128.0, 8.0, 8.0, 2000.0, 2000.0
                )
                preview_results[key] = drawn
            except Exception as exc:  # noqa: BLE001
                preview_results[key] = False
                preview_errors.append(f"{key}: {exc!r}")
        return None

    win = window()
    handle = bpy.types.SpaceView3D.draw_handler_add(probe_previews, (), "WINDOW", "POST_PIXEL")
    try:
        redraw_pump(win, 0.6)
    finally:
        bpy.types.SpaceView3D.draw_handler_remove(handle, "WINDOW")
    missing = sorted(key for key in wanted if not preview_results.get(key, False))
    log(
        "PREVIEW_TEXTURES",
        len(wanted) - len(missing),
        "of",
        len(wanted),
        "missing",
        missing,
        "errors",
        preview_errors[:3],
    )
    assert len(plinth) == 66, len(plinth)
    assert not missing, missing
    # Show a catalog with real rendered shader-ball previews (Metals) in library.png.
    left, region, layout = layout_of(win)
    metals = next(
        (entry for entry in layout["folders"] if entry["folder"].label == "Metals"), None
    )
    assert metals is not None, [entry["folder"].label for entry in layout["folders"]]
    mx, my = center(metals["rect"])
    click_panel(win, mx, my)
    assert panel_state().catalog.endswith("Finishes/Metals"), panel_state().catalog
    layout = layout_of(win)[2]
    tiles = [thumb["asset"].name for thumb in layout["thumbs"]]
    log("CATALOG_METALS", len(tiles), tiles)
    assert tiles and len(tiles) <= 4, tiles
    shot("library.png")
    log("DRAW_ERROR_AFTER_LIBRARY", repr(lp.last_draw_error()))
    # Back to All assets so the search/favourites steps below see the whole library.
    left, region, layout = layout_of(win)
    metals = next(
        entry for entry in layout["folders"] if entry["folder"].label == "Metals"
    )
    mx, my = center(metals["rect"])
    click_panel(win, mx, my)
    assert panel_state().catalog == "", panel_state().catalog
    log("CATALOG_RESET", panel_state().catalog)


@step
def s_grid_scroll():
    """Wheel over the thumbnail grid: 66 assets scroll past the 4 visible tiles."""
    win = window()
    left, region, layout = layout_of(win)
    wx, wy = to_window(left, region, *center(layout["grid"]))
    before = [thumb["asset"].name for thumb in layout["thumbs"]]
    for _ in range(6):
        handle(Ev("WHEELDOWNMOUSE", "PRESS", wx, wy), area=left)
    layout = layout_of(win)[2]
    after = [thumb["asset"].name for thumb in layout["thumbs"]]
    scrolled = panel_state().grid_scroll
    log(
        "GRID_SCROLL", round(scrolled, 1), "max", round(layout["scroll_max"], 1),
        before, "->", after,
    )
    assert scrolled > 0.0, scrolled
    assert after != before, (before, after)
    for _ in range(12):
        handle(Ev("WHEELUPMOUSE", "PRESS", wx, wy), area=left)
    assert panel_state().grid_scroll == 0.0, panel_state().grid_scroll
    log("GRID_SCROLL_RESET", [thumb["asset"].name for thumb in layout_of(win)[2]["thumbs"]])


@step
def s_search():
    win = window()
    search_for(win, "red gloss")
    left, region, layout = layout_of(win)
    S["search_names"] = [thumb["asset"].name for thumb in layout["thumbs"]]
    log("SEARCH_UI", repr(panel_state().search), "tiles", S["search_names"])
    assert "Red Gloss Plastic" in S["search_names"], S["search_names"]
    assert len(S["search_names"]) < 6, S["search_names"]


@step
def s_shot_search():
    import time as _time

    library = mod("ui.library")
    start = _time.perf_counter()
    for _ in range(20):
        library.visible_assets()
    elapsed_ms = (_time.perf_counter() - start) * 1000.0 / 20.0
    with Ctx():
        total = len(library.get_index().assets)
    log("SEARCH_TIMING", f"{elapsed_ms:.3f} ms per search over {total} assets")
    shot("search.png")


@step
def s_favourites():
    win = window()
    library = mod("ui.library")
    left, region, layout = layout_of(win)
    tile = next(
        (item for item in layout["thumbs"] if item["asset"].name == "Red Gloss Plastic"), None
    )
    assert tile is not None, [item["asset"].name for item in layout["thumbs"]]
    key = tile["asset"].key
    # Start from a known state: a leftover favourite from an aborted earlier run must not
    # make this click remove instead of add.
    if key not in library.favourites():
        sx, sy = center(tile["star_rect"])
        click_panel(win, sx, sy)
    assert key in library.favourites(), (key, library.favourites())
    bx, by = center(layout["buttons"]["favourites"])
    click_panel(win, bx, by)
    assert panel_state().favourites_only is True
    backspace(len(panel_state().search))
    assert panel_state().search == ""
    layout = layout_of(win)[2]
    names = [thumb["asset"].name for thumb in layout["thumbs"]]
    log("FAVOURITES", key, "tiles", names)
    assert names == ["Red Gloss Plastic"], names


@step
def s_shot_favourites():
    shot("favourites.png")
    win = window()
    library = mod("ui.library")
    left, region, layout = layout_of(win)
    key = panel_state().selected_key
    # Untick the star while the favourites filter still shows only that tile (turning the
    # filter off restores the full grid, where Red Gloss Plastic is not among the top tiles).
    for thumb in layout["thumbs"]:
        if thumb["asset"].name == "Red Gloss Plastic":
            sx, sy = center(thumb["star_rect"])
            click_panel(win, sx, sy)
            break
    assert "Plinth Finishes/Red Gloss Plastic" not in library.favourites(), (
        sorted(library.favourites())
    )
    bx, by = center(layout["buttons"]["favourites"])
    click_panel(win, bx, by)
    assert panel_state().favourites_only is False
    log("FAVOURITES_OFF", sorted(library.favourites()), "selected", key)


@step
def s_tabs():
    win = window()
    left, region, layout = layout_of(win)
    tab = next(item for item in layout["tabs"] if item["label"] == "Lighting")
    tx, ty = center(tab["rect"])
    click_panel(win, tx, ty)
    assert panel_state().tab == "Lighting", panel_state().tab
    layout = layout_of(win)[2]
    log("TAB_LIGHTING", "placeholder", repr(layout["placeholder"]), "thumbs", len(layout["thumbs"]))
    # Stage 05 wiring: the Lighting tab lists the six studio preset collection assets
    # (the grid lays out only the tiles that fit its viewport; the rest scroll).
    assert not layout["placeholder"] and layout["grid_info"]["assets"] == 6, (
        layout["placeholder"],
        layout["grid_info"],
    )
    assert layout["thumbs"], "no preset thumbnails visible"
    assert all(t["asset"].kind == "preset" for t in layout["thumbs"])
    assert all(
        t["asset"].preset_id in {p.id for p in mod("core.lighting").PRESETS}
        for t in layout["thumbs"]
    )


@step
def s_shot_tabs():
    shot("tab_lighting.png")
    win = window()
    left, region, layout = layout_of(win)
    tab = next(item for item in layout["tabs"] if item["label"] == "Finishes")
    tx, ty = center(tab["rect"])
    click_panel(win, tx, ty)
    assert panel_state().tab == "Finishes"
    layout = layout_of(win)[2]
    log("TAB_FINISHES", "thumbs", len(layout["thumbs"]), "folders", len(layout["folders"]))


@step
def s_slider():
    win = window()
    left, region, layout = layout_of(win)
    before = panel_state().size
    slider = layout["slider"]
    sx, sy, sw, sh = slider
    wx, wy = to_window(left, region, sx + sw * 0.92, sy + sh * 0.5)
    handle(Ev("LEFTMOUSE", "PRESS", wx, wy), area=left)
    assert panel_state().size_drag is True
    mid_x, mid_y = to_window(left, region, sx + sw * 0.55, sy + sh * 0.5)
    handle(Ev("MOUSEMOVE", "NOTHING", mid_x, mid_y), area=left)
    handle(Ev("LEFTMOUSE", "RELEASE", mid_x, mid_y), area=left)
    after = panel_state().size
    thumb_px = mod("ui.library").thumbnail_px()
    log("SLIDER", round(before, 3), "->", round(after, 3), "thumb_px", thumb_px)
    assert after != before


@step
def s_shot_slider():
    shot("slider.png")
    # Back to a medium tile size for the drop screenshots.
    win = window()
    left, region, layout = layout_of(win)
    slider = layout["slider"]
    sx, sy, sw, sh = slider
    wx, wy = to_window(left, region, sx + sw * 0.30, sy + sh * 0.5)
    handle(Ev("LEFTMOUSE", "PRESS", wx, wy), area=left)
    handle(Ev("LEFTMOUSE", "RELEASE", wx, wy), area=left)
    log("SLIDER_RESET", round(panel_state().size, 3))


@step
def s_drop_part():
    win = window()
    search_for(win, "plastic_red_gloss")
    left, region, layout = layout_of(win)
    log("DROP_GRID", [(t["asset"].name, t["asset"].finish_id) for t in layout["thumbs"]])
    shot_rendered("drop_part_before.png", settle=0.8)
    target = "Housing Cover"
    drop = drag_finish(win, "plastic_red_gloss", target)
    info = parts()
    log("DROP1_HIT", target, "face", drop["face_index"], json.dumps(info[target]))
    assert info[target][0]["finish_id"] == "plastic_red_gloss", info[target]
    before = S["info0"]
    for name, slots in info.items():
        if name == target:
            continue
        assert slots == before[name], (name, slots, before[name])
    toast = mod("ui.library").active_toast()
    log("DROP_PART_ONLY_OK", target, info[target][0]["name"], "toast", repr(toast))
    shot_rendered("drop_part.png", settle=1.6)
    diff = viewport_diff("drop_part_before.png", "drop_part.png")
    log("DROP_PART_VIEW_DIFF", json.dumps(diff))
    assert diff["changed"] > 200, diff
    assert diff["changed"] < diff["viewport_px"] * 0.2, diff


def drop_point_name(win, names):
    for name in names:
        if find_drop_point(win, name) is not None:
            return name
    raise AssertionError(f"none of {names} is visible for a drop")


@step
def s_shift_drop():
    win = window()
    search_for(win, "plastic_white_gloss")
    left, region, layout = layout_of(win)
    log("SHIFT_GRID", [(t["asset"].name, t["asset"].finish_id) for t in layout["thumbs"]])
    shot_rendered("drop_shift_before.png", settle=0.8)
    target = drop_point_name(win, ["Insert", "Bracket"])
    hit = drag_finish(win, "plastic_white_gloss", target, mode="linked")
    info = parts()
    log("SHIFT_DROP", target, "face", hit["face_index"])
    for name in ("Bracket", "Insert"):
        assert info[name][0]["finish_id"] == "plastic_white_gloss", (name, info[name])
    before = S["info0"]
    for name, slots in info.items():
        if name in ("Bracket", "Insert"):
            continue
        if name == "Housing Cover":
            assert slots[0]["finish_id"] == "plastic_red_gloss", slots
            continue
        assert slots == before[name], (name, slots, before[name])
    toast = mod("ui.library").active_toast()
    log("SHIFT_LINKED_OK", "Bracket+Insert -> white gloss, else untouched", "toast", repr(toast))
    shot_rendered("drop_shift.png", settle=1.6)
    diff = viewport_diff("drop_shift_before.png", "drop_shift.png")
    log("DROP_SHIFT_VIEW_DIFF", json.dumps(diff))
    assert diff["changed"] > 200, diff


@step
def s_alt_drop():
    win = window()
    search_for(win, "plastic_yellow_gloss")
    left, region, layout = layout_of(win)
    log("ALT_GRID", [(t["asset"].name, t["asset"].finish_id) for t in layout["thumbs"]])
    shot_rendered("drop_alt_before.png", settle=0.8)
    target = drop_point_name(win, ["Housing Base", "Gear", "Knob", "Shaft", "Clamp 1"])
    hit = drag_finish(win, "plastic_yellow_gloss", target, mode="unique")
    info = parts()
    slot = info[target][0]
    log("ALT_DROP", target, "face", hit["face_index"], json.dumps(slot))
    assert slot["finish_id"] == "plastic_yellow_gloss" and slot["unique"] is True, slot
    copies = [
        material
        for material in bpy.data.materials
        if str(material.get("plinth_finish_id", "")) == "plastic_yellow_gloss"
    ]
    log("ALT_MATERIALS", [(m.name, bool(m.get("plinth_unique_copy"))) for m in copies])
    assert len(copies) == 2, [m.name for m in copies]
    log("ALT_UNIQUE_OK", target, slot["name"], "toast", repr(mod("ui.library").active_toast()))
    shot_rendered("drop_alt.png", settle=1.6)
    diff = viewport_diff("drop_alt_before.png", "drop_alt.png")
    log("DROP_ALT_VIEW_DIFF", json.dumps(diff))
    assert diff["changed"] > 200, diff


@step
def s_eyedropper():
    with Ctx():
        library = mod("ui.library")
        first = bpy.ops.plinth.pick_finish(
            "EXEC_DEFAULT", object_name="Housing Cover", face_index=-1
        )
        second = bpy.ops.plinth.pick_finish(
            "EXEC_DEFAULT", object_name="Gear", face_index=-1
        )
        toast = library.active_toast()
    info = parts()
    log("EYEDROPPER", first, second, "Gear", json.dumps(info["Gear"]), "toast", repr(toast))
    assert second == {"FINISHED"}, second
    assert info["Gear"][0]["finish_id"] == "plastic_red_gloss", info["Gear"]
    log("EYEDROPPER_OK", "Housing Cover finish pasted onto Gear")
    shot_rendered("eyedropper.png", settle=1.2)


def tree_entry(win, name, attempts=30):
    """Wheel-scroll the Scene tree until the row ``name`` is laid out; returns its entry."""
    left, region, layout = layout_of(win)
    tree_area = layout["tree_area"]
    wx, wy = to_window(left, region, tree_area[0] + 30.0, tree_area[1] + 20.0)
    for direction in ("WHEELDOWNMOUSE", "WHEELUPMOUSE"):
        for _ in range(attempts):
            layout = layout_of(win)[2]
            for entry in layout["tree"]:
                if entry["row"].name == name:
                    return entry
            handle(Ev(direction, "PRESS", wx, wy), area=left)
    raise AssertionError(
        f"tree row {name} not reachable: {[e['row'].name for e in layout['tree']]}"
    )


@step
def s_scene_tree():
    win = window()
    left, region, layout = layout_of(win)
    log("TREE_ROWS_VISIBLE", [entry["row"].name for entry in layout["tree"]])
    log("TREE_SCROLL_MAX", layout["tree_scroll_max"])
    gear = win.scene.objects["Gear"]
    entry = tree_entry(win, "Gear")
    gx, gy = center(entry["rect"])
    click_panel(win, gx, gy)
    assert gear.select_get(), "tree click did not select Gear"
    active = win.view_layer.objects.active
    log("TREE_SELECT_OK", "Gear selected, active", active.name if active else None)


@step
def s_tree_hide():
    win = window()
    gear = win.scene.objects["Gear"]
    entry = tree_entry(win, "Gear")
    rect = entry["eye_rect"]
    ex, ey = center(rect)
    library = mod("ui.library")
    click_panel(win, ex, ey)
    hidden = [o.name for o in win.scene.objects if o.hide_viewport]
    log(
        "TREE_HIDE", "Gear hide_viewport", gear.hide_viewport, "hide_get", gear.hide_get(),
        "toast", repr(library.active_toast()), "tree_hidden", panel_state().tree_hidden,
        "hidden_objs", hidden,
    )
    assert gear.hide_viewport is True, "eye toggle did not hide Gear"


@step
def s_tree_isolate():
    win = window()
    left, region, layout = layout_of(win)
    entry = tree_entry(win, "Housing Base")
    ix, iy = center(entry["isolate_rect"])
    click_panel(win, ix, iy)
    visible = sorted(
        obj.name for obj in win.scene.objects if obj.type == "MESH" and not obj.hide_get()
    )
    log("TREE_ISOLATE", "visible meshes", visible, "isolated", panel_state().tree_isolated)
    assert "Housing Base" in visible and "Gear" not in visible, visible


@step
def s_shot_tree():
    shot("scene_tree.png")
    win = window()
    left, region, layout = layout_of(win)
    entry = tree_entry(win, "Housing Base")
    ix, iy = center(entry["isolate_rect"])
    click_panel(win, ix, iy)
    entry = tree_entry(win, "Gear")
    ex, ey = center(entry["eye_rect"])
    click_panel(win, ex, ey)
    gear = win.scene.objects["Gear"]
    visible = sorted(
        obj.name for obj in win.scene.objects if obj.type == "MESH" and not obj.hide_get()
    )
    log(
        "TREE_RESTORED", "Gear hidden", gear.hide_viewport,
        "isolated", repr(panel_state().tree_isolated), "visible", len(visible),
    )
    assert gear.hide_viewport is False and not panel_state().tree_isolated


@step
def s_rules_panel():
    with Ctx():
        result = bpy.ops.plinth.open_in_blender("EXEC_DEFAULT")
    log("OPEN_IN_BLENDER", result)


@step
def s_shot_rules():
    win = window()
    area = main_area(win)
    area.type = "PROPERTIES"
    space = area.spaces.active
    space.context = "SCENE"
    panel_cls = mod("ui.finish_rules").PLINTH_PT_finish_rules
    panel_cls.bl_order = 1000  # runtime only: put Finish Rules first for the screenshot
    redraw(win)
    with Ctx(area):
        for _ in range(40):
            try:
                bpy.ops.view2d.scroll_down("EXEC_DEFAULT")
            except Exception:  # noqa: BLE001
                break
    shot("rules.png")
    log("RULES_PANEL_STATE", "props context", space.context, "area", area.type)


@step
def s_back_to_studio():
    mod("ui.finish_rules").PLINTH_PT_finish_rules.bl_order = 0
    win = window()
    for area in win.screen.areas:
        if area.type == "PROPERTIES":
            area.type = "VIEW_3D"
    with Ctx():
        result = bpy.ops.plinth.back_to_studio("EXEC_DEFAULT")
    win = window()
    kinds = [area.type for area in win.screen.areas]
    log("BACK_TO_STUDIO", result, kinds)


@step
def s_final():
    lp = mod("ui.library_panel")
    shot("studio_final.png")
    log("DRAW_ERROR_FINAL", repr(lp.last_draw_error()))
    assert lp.last_draw_error() == "", lp.last_draw_error()
    log("FINAL_PARTS", json.dumps(parts(), sort_keys=True))
    with Ctx():
        log("FINAL_RULES_REPORT", window().scene.get("plinth_rules_report"))



@step
def s_undo_redo():
    """Criterion 4: one undo step per drop (checked by material state, then redo)."""
    win = window()
    search_for(win, "plastic_blue_satin")
    before = parts()["Housing Cover"]
    drag_finish(win, "plastic_blue_satin", "Housing Cover")
    after = parts()["Housing Cover"]
    log("UNDO_TEST_DROP", json.dumps(before), "->", json.dumps(after))
    assert after[0]["finish_id"] == "plastic_blue_satin", after
    with Ctx():
        undo = bpy.ops.ed.undo("EXEC_DEFAULT")
        win.view_layer.update()
    redraw(win)
    undone = parts()["Housing Cover"]
    log("UNDO_RESULT", undo, json.dumps(undone))
    assert undone == before, (undone, before)
    log("UNDO_OK", "a single undo reverts the whole drop")
    with Ctx():
        redo = bpy.ops.ed.redo("EXEC_DEFAULT")
        win.view_layer.update()
    redraw(win)
    redone = parts()["Housing Cover"]
    log("REDO_RESULT", redo, json.dumps(redone))
    assert redone[0]["finish_id"] == "plastic_blue_satin", redone
    log("REDO_OK")
    # Criterion 2/4: Drop applies to: New copy (unique) makes a private copy; one undo restores
    # the previous finish on the part (the orphaned copy may stay until reload).
    search_for(win, "plastic_yellow_gloss")
    before_alt = parts()["Housing Cover"]
    drag_finish(win, "plastic_yellow_gloss", "Housing Cover", mode="unique")
    after_alt = parts()["Housing Cover"]
    log("ALT_UNDO_DROP", json.dumps(before_alt), "->", json.dumps(after_alt))
    assert after_alt[0]["finish_id"] == "plastic_yellow_gloss", after_alt
    assert after_alt[0]["unique"] is True, after_alt
    with Ctx():
        undo_alt = bpy.ops.ed.undo("EXEC_DEFAULT")
    undone_alt = parts()["Housing Cover"]
    unique_copies = [
        material.name for material in bpy.data.materials if material.get("plinth_unique_copy")
    ]
    log(
        "ALT_UNDO_RESULT",
        undo_alt,
        json.dumps(undone_alt),
        "orphan_unique_copies",
        unique_copies,
    )
    assert undone_alt == before_alt, (undone_alt, before_alt)
    log("ALT_UNDO_OK", "one undo restores the previous finish on the part after an Alt-drop")
    S["quit"] = True
    bpy.ops.wm.quit_blender()


def _tick():
    index = _INDEX[0]
    if index >= len(STEPS):
        log("GUI_DONE")
        bpy.ops.wm.quit_blender()
        return None
    try:
        retry = STEPS[index]()
    except Exception:
        log("STEP_FAILED", index, STEPS[index].__name__, traceback.format_exc())
        log("GUI_ABORTED")
        bpy.ops.wm.quit_blender()
        return None
    if retry == "retry":
        return 0.4
    _INDEX[0] = index + 1
    log("STEP_OK", STEPS[index].__name__)
    if S.get("quit"):
        log("GUI_DONE")
        return None
    return 0.8


# ---------------------------------------------------------------------------
# Boot: enable the extension, open Plinth Studio, then run the steps.

LOG.write_text("", encoding="utf-8")
SHOTS.mkdir(parents=True, exist_ok=True)
log("SPLASH_PREF", bpy.context.preferences.view.show_splash)
log("ENABLE", bpy.ops.preferences.addon_enable(module=MODULE))
try:
    log("OPEN_STUDIO", bpy.ops.plinth.open_studio())
except Exception:
    log("OPEN_STUDIO_FAILED", traceback.format_exc())
bpy.app.timers.register(_tick, first_interval=5.0)

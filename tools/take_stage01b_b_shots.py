#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI gate screenshots for Stage 01b Step B (Blender 5.2.2 GUI, not ``-b``).

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` folder::

    BLENDER_USER_RESOURCES=<temp user dir> \\
        /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \\
        --window-geometry 20 40 1440 900 --python tools/take_stage01b_b_shots.py

Saves into ``handback/img/STAGE-01b/``:

* ``B-library-materials.png`` -- Plinth library, Materials > Plastics catalog, shader-ball
  previews (catalog tree hidden so two columns of names show, per the Step A review);
* ``B-header.png`` -- a 2x zoom crop of just the Library (Asset Browser) header row, cropped
  from ``B-library-materials.png`` so the one-row header can be judged (Step B review item 3);
* ``B-library-catalogs.png`` -- the same with Blender's catalog tree open, showing the
  ``Materials / Environments / Lighting / Backplates / Models`` catalogs;
* ``B-library-lighting.png`` -- the Lighting category (the six preset collection assets);
* ``B-drop-before.png`` / ``B-drop-after.png`` -- a finish dropped onto the sample speaker
  through the drop adapter (native drop end state + ``Drop applies to: This part``).

Each shot logs the Asset Browser params and the measured header content extent (pixels of
widgets in the Library header band) so a clipped header is visible in the log. Progress goes
to ``/tmp/stage01b_b_shots.log``, ending in ``STAGE01B_B_SHOTS_OK`` on success.
"""

from __future__ import annotations

import os
import traceback
from pathlib import Path

import bpy

MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
REPO = Path(__file__).resolve().parents[1]
SHOTS = Path(os.environ.get("PLINTH_B_SHOTS", str(REPO / "handback" / "img" / "STAGE-01b")))
LOG = Path(os.environ.get("PLINTH_B_SHOTS_LOG", "/tmp/stage01b_b_shots.log"))
WAIT = float(os.environ.get("PLINTH_SCREEN_WAIT", "6.0"))
TEMPLATE_ID = "plinth_studio"


def log(*args) -> None:
    text = " ".join(str(arg) for arg in args)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(text + "\n")
    print(text, flush=True)


def window():
    return bpy.context.window_manager.windows[0]


def studio_screen():
    workspace = bpy.data.workspaces.get("Studio")
    if workspace is not None and len(workspace.screens) > 0:
        for item in bpy.context.window_manager.windows:
            for screen in workspace.screens:
                if item.screen == screen:
                    return screen
        return workspace.screens[0]
    return window().screen


def area_dump(screen) -> None:
    for area in screen.areas:
        log(
            "AREA",
            area.type,
            area.ui_type,
            "x",
            area.x,
            "y",
            area.y,
            "w",
            area.width,
            "h",
            area.height,
            "regions",
            [(region.type, region.width, region.height) for region in area.regions],
        )


def library_area(screen):
    return next((area for area in screen.areas if area.type == "FILE_BROWSER"), None)


def library_params():
    area = library_area(studio_screen())
    if area is None:
        return None, None
    space = area.spaces.active
    return space, getattr(space, "params", None)


ID_FILTER_FLAGS = (
    "filter_material",
    "filter_world",
    "filter_group",
    "filter_object",
    "filter_action",
    "filter_brush",
    "filter_node_tree",
    "filter_scene",
)


def id_filter_state(params) -> dict:
    """Return the FileAssetSelectIDFilter booleans that are on (the ID-type filter)."""
    id_filter = getattr(params, "filter_asset_id", None) if params else None
    if id_filter is None:
        return {}
    return {
        flag[len("filter_") :]: bool(getattr(id_filter, flag, False))
        for flag in ID_FILTER_FLAGS
        if bool(getattr(id_filter, flag, False))
    }


def log_library(label: str) -> None:
    space, params = library_params()
    if space is None:
        log(label, "NO_LIBRARY_AREA")
        return
    log(
        label,
        "browse",
        getattr(space, "browse_mode", None),
        "library",
        getattr(params, "asset_library_reference", None) if params else None,
        "display",
        getattr(params, "display_type", None) if params else None,
        "size",
        getattr(params, "display_size", None) if params else None,
        "catalog",
        getattr(params, "catalog_id", None) if params else None,
        "visibility",
        getattr(params, "asset_catalog_visibility", None) if params else None,
        "id_filter",
        id_filter_state(params),
        "search",
        repr(getattr(params, "filter_search", None)) if params else None,
        "category",
        bpy.context.window_manager.plinth_ui.library_category,
        "drop_mode",
        bpy.context.window_manager.plinth_ui.drop_mode,
    )


def redraw_rounds(count: int, then) -> None:
    """Redraw the window ``count`` times, then call ``then``.

    The Asset Browser's asset list reloads asynchronously: the screenshot taken right after a
    params change can still show the previous listing (that is how the old
    B-library-materials.png ended up showing All instead of Materials > Plastics). The rounds
    give the file-list job time to finish; ``screenshot`` draws once more before capturing.
    """
    state = {"left": count}

    def tick():
        try:
            with bpy.context.temp_override(window=window(), screen=window().screen):
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception as exc:  # noqa: BLE001
            log("REDRAW_ERR", repr(exc))
        state["left"] -= 1
        if state["left"] <= 0:
            then()
            return None
        return 0.5

    tick.__name__ = "stage01b_b_redraw"
    bpy.app.timers.register(tick, first_interval=0.3, persistent=True)


def screenshot(name: str) -> Path:
    path = SHOTS / name
    SHOTS.mkdir(parents=True, exist_ok=True)
    win = window()
    screen = studio_screen()
    with bpy.context.temp_override(window=win, screen=screen):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        result = bpy.ops.screen.screenshot(filepath=str(path))
    log("SHOT", name, result, path.stat().st_size if path.is_file() else None)
    return path


def header_extent(png_path: Path) -> dict | None:
    """Measure the widget runs in the Library header band of a screenshot.

    A header widget (button, toggle row, search field, icon) is brighter than the header
    background (~0.15); the band is the middle of the 52 px header. Returns every run of
    widget pixels and whether the rightmost one ends inside the area, so a clipped or
    dropped header item is visible in the log.
    """
    try:
        import numpy as np

        screen = studio_screen()
        area = library_area(screen)
        if area is None or not png_path.is_file():
            return None
        image = bpy.data.images.load(str(png_path), check_existing=False)
        width, height = (int(value) for value in image.size)
        flat = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(flat)
        bpy.data.images.remove(image)
        rows = flat.reshape(height, width, 4)[::-1]  # top row first
        x0 = int(area.x)
        x1 = int(area.x + area.width)
        y_top = int(height - (area.y + area.height))
        # Header is the 26 pt (52 backing px) band at the top of the area.
        # Include the whole width up to 4 px before the area edge so a clipped widget (which
        # runs into Blender's right-edge clip fade) shows up in the measured extent.
        band = rows[y_top + 6 : y_top + 42, x0 + 4 : x1 - 4, :3].mean(axis=2)
        if band.size == 0:
            return None
        columns = band.max(axis=0) > 0.22
        runs: list[list[int]] = []
        start = None
        for index, on in enumerate(columns):
            if on and start is None:
                start = index
            elif not on and start is not None:
                runs.append([start + x0 + 4, index - 1 + x0 + 4])
                start = None
        if start is not None:
            runs.append([start + x0 + 4, len(columns) - 1 + x0 + 4])
        merged: list[list[int]] = []
        for run in runs:
            if merged and run[0] - merged[-1][1] <= 2:
                merged[-1][1] = run[1]
            else:
                merged.append(run)
        last_ink = merged[-1][1] if merged else x0
        result = {
            "right_edge": x1,
            "area_width": x1 - x0,
            "runs": merged,
            "last_ink": last_ink,
            "margin_px": x1 - last_ink,
            "fits": last_ink <= x1 - 5,
        }
        log("HEADER_WIDGETS", png_path.name, result)
        return result
    except Exception as exc:  # noqa: BLE001
        log("HEADER_EXTENT_ERR", repr(exc))
        return None


def save_header_crop(png_path: Path, name: str = "B-header.png", zoom: int = 2) -> Path | None:
    """Save a ``zoom``x crop of just the Library (Asset Browser) header from a screenshot."""
    try:
        import numpy as np

        screen = studio_screen()
        area = library_area(screen)
        if area is None or not png_path.is_file():
            return None
        image = bpy.data.images.load(str(png_path), check_existing=False)
        width, height = (int(value) for value in image.size)
        flat = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(flat)
        bpy.data.images.remove(image)
        pixels = flat.reshape(height, width, 4)[::-1]  # top row first, like the PNG
        x0 = max(int(area.x), 0)
        x1 = min(int(area.x + area.width), width)
        y_top = max(height - int(area.y + area.height), 0)
        header_h = next(
            (int(region.height) for region in area.regions if region.type == "HEADER"), 0
        )
        if header_h <= 0:
            header_h = 52
        band = pixels[y_top : y_top + header_h, x0:x1]
        zoomed = band.repeat(zoom, axis=0).repeat(zoom, axis=1)
        out_h, out_w = zoomed.shape[:2]
        out = bpy.data.images.new(name.replace(".png", ""), out_w, out_h, alpha=True)
        out.pixels.foreach_set(np.ascontiguousarray(zoomed[::-1]).ravel())
        path = SHOTS / name
        out.filepath_raw = str(path)
        out.file_format = "PNG"
        out.save()
        bpy.data.images.remove(out)
        log("HEADER_CROP", name, out_w, out_h, path.stat().st_size if path.is_file() else None)
        return path
    except Exception as exc:  # noqa: BLE001
        log("HEADER_CROP_ERR", repr(exc))
        return None


def take(name: str) -> Path:
    path = screenshot(name)
    header_extent(path)
    return path


def _modules():
    import importlib

    return (
        importlib.import_module(MODULE + ".ui.asset_browser"),
        importlib.import_module(MODULE + ".ui.library"),
    )


def set_category(key: str) -> None:
    wm = bpy.context.window_manager
    wm.plinth_ui.library_category = key
    log("SET_CATEGORY", key)


def phase_after_catalogs() -> None:
    try:
        screen = studio_screen()
        area = library_area(screen)
        if area is not None:
            area.spaces.active.show_region_toolbar = False
        set_category("LIGHTING")
        redraw_rounds(5, phase_lighting)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        _finish()


def phase_catalogs() -> None:
    try:
        log_library("PARAMS_CATALOGS")
        take("B-library-catalogs.png")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    phase_after_catalogs()


def phase_materials() -> None:
    try:
        log_library("PARAMS_MATERIALS")
        path = take("B-library-materials.png")
        save_header_crop(path, "B-header.png", zoom=2)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    try:
        screen = studio_screen()
        area = library_area(screen)
        if area is not None:
            area.spaces.active.show_region_toolbar = True
        redraw_rounds(4, phase_catalogs)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        _finish()


def phase_lighting() -> None:
    try:
        log_library("PARAMS_LIGHTING")
        take("B-library-lighting.png")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    try:
        phase_drop_before()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        _finish()


def phase_drop_before() -> None:
    """Back to Materials > Plastics with the sample speaker selected: the before shot."""
    try:
        asset_browser, _library = _modules()
        set_category("MATERIALS")
        asset_browser.select_catalog(None, "Materials/Plastics")
        target = bpy.data.objects.get("Speaker Body")
        if target is not None:
            for obj in bpy.context.view_layer.objects:
                obj.select_set(False)
            target.select_set(True)
            bpy.context.view_layer.objects.active = target
        bpy.context.view_layer.update()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    redraw_rounds(6, phase_drop_shot_before)


def _slot_names(target):
    return [
        (slot.name, slot.material.name if slot.material else None) for slot in target.material_slots
    ]


def phase_drop_shot_before() -> None:
    try:
        log_library("PARAMS_DROP_BEFORE")
        target = bpy.data.objects.get("Speaker Body")
        if target is not None:
            log("BEFORE_SLOTS", _slot_names(target))
        take("B-drop-before.png")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    try:
        _perform_drop()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        _finish()


def _perform_drop() -> None:
    """Drop a finish onto the speaker body through the drop adapter."""
    import importlib

    adapter = importlib.import_module(MODULE + ".ui.drop_adapter")
    library_mod = importlib.import_module(MODULE + ".ui.library")
    wm = bpy.context.window_manager
    wm.plinth_ui.drop_mode = "replace"
    summary = adapter.native_drop_material(
        bpy.context,
        library_path=str(library_mod.finishes_library_file()),
        material_name="Red Gloss Plastic",
        object_name="Speaker Body",
        slot=0,
    )
    log("DROP_SUMMARY", summary)
    redraw_rounds(8, phase_drop_shot_after)


def phase_drop_shot_after() -> None:
    try:
        target = bpy.data.objects.get("Speaker Body")
        if target is not None:
            log("AFTER_SLOTS", _slot_names(target))
            first = target.material_slots[0].material if target.material_slots else None
            log(
                "AFTER_FINISH",
                first.name if first else None,
                first.get("plinth_finish_id") if first else None,
                target.get("plinth_finish_locked"),
            )
        take("B-drop-after.png")
        log_library("PARAMS_DROP_AFTER")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    _finish()


def _finish() -> None:
    try:
        log("STAGE01B_B_SHOTS_OK")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    try:
        bpy.ops.wm.quit_blender()
    except Exception:  # noqa: BLE001
        pass


def phase_prepare() -> None:
    try:
        win = window()
        log("WINDOW", win.x, win.y, win.width, win.height)
        try:
            for entry in bpy.context.preferences.filepaths.asset_libraries:
                log(
                    "ASSET_LIBRARY",
                    repr(entry.name),
                    repr(entry.path),
                    "exists",
                    os.path.exists(entry.path),
                    "enabled",
                    getattr(entry, "enabled", None),
                    "import",
                    getattr(entry, "import_method", None),
                )
        except Exception as exc:  # noqa: BLE001
            log("ASSET_LIBRARY_ERR", repr(exc))
        screen = studio_screen()
        log("SCREEN", screen.name)
        area_dump(screen)
        asset_browser, _library = _modules()
        log(
            "CATEGORY_TARGETS",
            [
                (button["id"], asset_browser.category_target(button["id"]))
                for button in asset_browser.CATEGORY_BUTTONS
            ],
        )
        set_category("MATERIALS")
        selected = asset_browser.select_catalog(None, "Materials/Plastics")
        log("SELECT_PLASTICS", selected)
        redraw_rounds(6, phase_materials)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        _finish()


def main() -> None:
    LOG.write_text("", encoding="utf-8")
    bpy.context.preferences.view.show_splash = False
    if MODULE not in bpy.context.preferences.addons:
        result = bpy.ops.preferences.addon_enable(module=MODULE)
        log("ENABLE", MODULE, result)
    result = bpy.ops.wm.read_homefile(app_template=TEMPLATE_ID, load_ui=True)
    log("LOAD_TEMPLATE", TEMPLATE_ID, result)
    bpy.app.timers.register(phase_prepare, first_interval=WAIT, persistent=True)


if __name__ == "__main__":
    if bpy.app.background:
        raise SystemExit("take_stage01b_b_shots.py must run in the Blender GUI (no -b)")
    main()

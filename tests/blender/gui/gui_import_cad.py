# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Click through Import CAD setup and import in a real Studio window.

With no CAD worker installed, a real click on the Library's Import button opens the Set Up CAD
Import popup. A real click on its Download button starts a fake three-second install (no network):
the progress popup shows plain words and repaints when they change, the status text is set and
cleared, and when the install finishes plinth.import_cad starts again by itself and opens the
file browser. The test picks tests/data/simple_box.igs in that browser (with the browser pointed
at tests/data first) and the real worker (through PLINTH_WORKER_PYTHON) imports it, so the parts
appear in the Studio scene. Saves screenshots of the popup, the two progress steps, the file
browser and the imported part.
Set PLINTH_GUI_MODE=open-file to run the second mode instead: while the fake install runs, open
another file with read_homefile and assert Blender survives, the status text is cleared and the
install state is no longer active.
Run it like gui_screen_choices.py (with --enable-event-simulate) in a throw-away
BLENDER_USER_RESOURCES directory. Exit status 0 and IMPORT_CAD_GUI_OK mean every step held.
"""

import importlib
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gui_pick_and_highlight as gui  # noqa: E402  (also opens the Studio and starts `steps`)

FINISHED = {"FINISHED"}
SHOTS = Path(os.environ.get("PLINTH_GUI_SHOTS", "/tmp/plinth-cad-import-shots"))
WORKER_STEPS = (
    (0.25, {"stage": "install", "message": "Collecting ocp\n  Downloading ocp-7.x.whl (80 MB)"}),
    (1.50, {"stage": "venv", "message": "Creating worker environment"}),
)
INSTALL_SECONDS = 3.0
PLAIN_WORDS = {"Checking...", "Downloading CAD import..."}
MODE = os.environ.get("PLINTH_GUI_MODE", "import").strip() or "import"


def mod(name: str):
    return importlib.import_module(f"{gui.MODULE}.{name}")


def redraw(win=None):
    try:
        with bpy.context.temp_override(window=win or gui.window()):
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
    except Exception:  # noqa: BLE001 - a closed file browser window cannot be redrawn
        pass


def screenshot(win, path: Path) -> np.ndarray:
    """Window pixels, bottom row first, as window coordinates."""
    with bpy.context.temp_override(window=win):
        result = bpy.ops.screen.screenshot(filepath=str(path))
    assert result == FINISHED, result
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(height, width, 4)[..., :3]


def _groups(values, gap: int = 1):
    groups = []
    for value in values:
        if not groups or value > groups[-1][1] + gap:
            groups.append([int(value), int(value)])
        else:
            groups[-1][1] = int(value)
    return groups


def click(win, spot, redraw_after=True):
    """A popup click: move, press and release each on a separate timer tick."""
    x, y = spot
    win.event_simulate(type="MOUSEMOVE", value="NOTHING", x=x, y=y)
    yield
    win.event_simulate(type="MOUSEMOVE", value="NOTHING", x=x + 1, y=y)
    yield
    win.event_simulate(type="LEFTMOUSE", value="PRESS", x=x + 1, y=y)
    yield
    win.event_simulate(type="LEFTMOUSE", value="RELEASE", x=x + 1, y=y)
    yield
    if redraw_after:
        redraw(win)
        yield


def import_button_spot(win, pixels: np.ndarray) -> tuple[int, int]:
    """The Import button at the right end of the Library header, found from the pixels."""
    contract = mod("ui.screen_contract")
    area = contract.library_area(win.screen)
    assert area is not None, "no Library area in the Studio"
    header = next((region for region in area.regions if region.type == "HEADER"), None)
    assert header is not None and header.width > 100, "the Library header is missing"
    strip = pixels[header.y : header.y + header.height, header.x : header.x + header.width]
    bright = strip.mean(axis=2) > 0.30
    columns = np.flatnonzero(bright[:, header.width // 2 :].any(axis=0)) + header.width // 2
    columns = columns[columns < header.width - 2]
    groups = _groups(columns, gap=6)
    assert groups, "no Import button in the Library header"
    x0, x1 = groups[-1]
    rows = np.flatnonzero(bright[:, x0 : x1 + 1].any(axis=1))
    assert len(rows), (x0, x1)
    return (
        int(header.x + (x0 + x1) // 2),
        int(header.y + (int(rows.min()) + int(rows.max())) // 2),
    )


def changed_rect(first: np.ndarray, second: np.ndarray, threshold: int = 100):
    diff = np.abs(first - second).max(axis=2) > 0.05
    rows = np.flatnonzero(diff.sum(axis=1) > threshold)
    cols = np.flatnonzero(diff.sum(axis=0) > threshold)
    if not len(rows) or not len(cols):
        return None, diff
    rect = (int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1)
    return rect, diff


def find_popup_rect(pixels: np.ndarray):
    """Bounding box of the dark operator dialog, or None when no popup is open."""
    dark = np.all(np.abs(pixels - 23.0 / 255.0) <= 0.012, axis=2)
    rows = np.flatnonzero(dark.sum(axis=1) > 150)
    # Window chrome rows near the frame are dark too; a dialog is never just its edge.
    margin = 10
    rows = rows[(rows > margin) & (rows < pixels.shape[0] - margin)]
    spans = [span for span in _groups(rows, gap=60) if span[1] - span[0] >= 15]
    best = None
    for y0, y1 in spans:
        height = y1 - y0 + 1
        band = dark[y0 : y1 + 1]
        columns = np.flatnonzero(band.sum(axis=0) > height * 0.25)
        for x0, x1 in _groups(columns, gap=4):
            width = x1 - x0 + 1
            # A dialog is a wide column of dark rows; the top bar or frame is not.
            if width < 200 or width > 1300:
                continue
            area = width * height
            if best is None or area > best[0]:
                best = (area, (int(x0), int(y0), int(x1) + 1, int(y1) + 1))
    return best[1] if best is not None else None


def _buttons_in_band(pixels: np.ndarray, left: int, bottom: int, right: int, top: int):
    """Centres and colours of the raised buttons at the bottom of the popup."""
    band = pixels[bottom:top, left:right]
    raised = band.mean(axis=2) > 0.13
    rows = np.flatnonzero(raised.mean(axis=1) > 0.55)
    assert len(rows) >= 6, f"no button rows between y {bottom} and {top}"
    spans = _groups(rows, gap=2)
    y0, y1 = max(spans, key=lambda span: span[1] - span[0])
    columns = np.flatnonzero(raised[y0 : y1 + 1].mean(axis=0) > 0.5)
    buttons = []
    for x0, x1 in [group for group in _groups(columns, gap=4) if group[1] - group[0] > 40]:
        centre = (int(left + (x0 + x1) // 2), int(bottom + (y0 + y1) // 2))
        colour = band[y0 : y1 + 1, x0 : x1 + 1].reshape(-1, 3).mean(axis=0)
        buttons.append((centre, colour))
    assert len(buttons) >= 2, f"expected the dialog buttons, found {buttons}"
    return buttons


def download_button_spot(pixels: np.ndarray, rect) -> tuple[int, int]:
    """The highlighted confirm button at the bottom of the setup dialog (Download)."""
    left, bottom, right, top = rect
    height = top - bottom
    buttons = _buttons_in_band(pixels, left, bottom, right, bottom + max(20, int(height * 0.32)))
    # The confirm button carries the accent colour; Cancel is plain grey.
    return max(buttons, key=lambda item: float(item[1][2] - item[1][0]))[0]


def execute_button_spot(pixels: np.ndarray, area) -> tuple[int, int]:
    """The execute button at the right of the file browser's bottom bar."""
    region = next(region for region in area.regions if region.type == "EXECUTE")
    band = pixels[region.y : region.y + region.height, region.x : region.x + region.width]
    bright = band.mean(axis=2) > 0.30
    columns = np.flatnonzero(bright.any(axis=0))
    groups = [group for group in _groups(columns, gap=4) if group[1] - group[0] > 80]
    assert len(groups) >= 2, f"file browser buttons not found: {groups}"
    # The confirm button carries the accent colour; Cancel next to it is plain grey.
    def accent(group):
        x0, x1 = group
        colour = band[:, x0 : x1 + 1][bright[:, x0 : x1 + 1]].mean(axis=0)
        return float(colour[2] - colour[0])

    x0, x1 = max(groups, key=accent)
    rows = np.flatnonzero(bright[:, x0 : x1 + 1].any(axis=1))
    return (
        int(region.x + (x0 + x1) // 2),
        int(region.y + (int(rows.min()) + int(rows.max())) // 2),
    )


def fake_install(install_calls):
    """A two-second stand-in for bootstrap.run_bootstrap_in_thread: no network."""

    def _run(*, progress=None, consent=None, consent_cb=None, repair=False, verify=True):
        state = {"done": False, "error": None, "python": ""}
        install_calls.append({"state": state, "consent": consent, "repair": repair})

        def _work():
            try:
                if consent is None and consent_cb is not None and not consent_cb():
                    raise RuntimeError("consent was not given")
                started_at = time.monotonic()
                for offset, payload in WORKER_STEPS:
                    delay = started_at + offset - time.monotonic()
                    if delay > 0:
                        time.sleep(delay)
                    if progress:
                        progress(payload)
                delay = started_at + INSTALL_SECONDS - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                bootstrap = mod("importers.bootstrap")
                fake_python = bootstrap.worker_venv_python()
                fake_python.parent.mkdir(parents=True, exist_ok=True)
                fake_python.write_text("#!/bin/sh\n", encoding="utf-8")
                # A finished install leaves the ready marker; the fake one must too.
                marker = bootstrap.worker_venv_dir() / bootstrap.READY_MARKER_NAME
                marker.write_text("ok\n", encoding="utf-8")
                state["python"] = str(fake_python)
            except Exception as exc:  # noqa: BLE001
                state["error"] = exc
            finally:
                state["done"] = True

        threading.Thread(target=_work, name="fake-plinth-install", daemon=True).start()
        return SimpleNamespace(name="fake-thread"), state

    return _run


def open_file_while_installing(win, ops, statuses, install_calls):
    """Open another file during the fake install; Blender must survive and clean up."""
    prefs = mod("ui.preferences")
    reached = False
    for _ in range(30):
        if ops._SETUP_STATE.get("message") == "Downloading CAD import...":
            reached = True
            break
        yield
    assert reached, f"progress never showed the download word: {ops._SETUP_STATE}"
    assert prefs.worker_install_state().get("active"), "the fake install already finished"
    assert not install_calls[0]["state"]["done"], "the fake install already finished"
    result = bpy.ops.wm.read_homefile(use_empty=True)
    assert result == FINISHED, result
    # The persistent install timer must keep running after the old window is gone.
    survived = False
    for _ in range(120):
        state = prefs.worker_install_state()
        if not state.get("active") and state.get("done"):
            survived = True
            break
        assert bpy.context.window_manager is not None
        yield
    assert survived, (
        f"the install did not finish after opening another file: {prefs.worker_install_state()}"
    )
    assert ops._SETUP_STATE.get("joined") is False, ops._SETUP_STATE
    assert prefs.worker_install_state().get("active") is False
    assert statuses and statuses[-1] is None, f"status text was not cleared: {statuses}"
    # Let the resume timer fire in the new file; Blender must still be alive.
    for _ in range(5):
        yield
    assert bpy.context.window_manager is not None
    assert len(bpy.context.window_manager.windows) >= 1


def steps():
    win = gui.window()
    ops = mod("ui.import_ops")
    bootstrap = mod("importers.bootstrap")
    temp_resources = os.environ.get("BLENDER_USER_RESOURCES")
    assert temp_resources, "GUI test needs a throw-away BLENDER_USER_RESOURCES"
    assert Path(temp_resources).resolve() in Path(ops.__file__).resolve().parents, ops.__file__
    # The throw-away profile hides tooltips so a resting mouse cannot cover a popup.
    bpy.context.preferences.view.show_tooltips = False
    repo = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd())).resolve()
    data_dir = repo / "tests" / "data"
    source = data_dir / "simple_box.igs"
    assert source.is_file(), source
    real_worker = os.environ.get("PLINTH_WORKER_PYTHON", "").strip()
    assert real_worker and Path(real_worker).is_file(), (
        "set PLINTH_WORKER_PYTHON to the real worker python for the import part"
    )
    os.environ.pop("PLINTH_WORKER_PYTHON", None)
    os.environ.pop("PLINTH_IMPORTER_PYTHON", None)

    SHOTS.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="plinth-gui-import-"))
    counter = [0]

    def capture(win_, name, keep=None):
        counter[0] += 1
        pixels = screenshot(win_, work / f"{counter[0]:02d}_{name}.png")
        if keep:
            screenshot(win_, SHOTS / keep)
        return pixels

    install_calls = []
    original_run = bootstrap.run_bootstrap_in_thread
    original_status = ops._set_status_text
    original_redraw = ops._redraw_all
    statuses = []

    def recording_status(text):
        statuses.append(text)
        original_status(text)

    def file_browser():
        windows = bpy.context.window_manager.windows
        if len(windows) < 2:
            return None
        for candidate in windows:
            if candidate == win:
                continue
            area = next((a for a in candidate.screen.areas if a.type == "FILE_BROWSER"), None)
            if area is not None and getattr(area.spaces.active, "params", None) is not None:
                return candidate, area
        return None

    bootstrap.run_bootstrap_in_thread = fake_install(install_calls)
    ops._set_status_text = recording_status
    try:
        assert ops._worker_python_or_none() is None, "the test needs no worker installed"
        assert not bootstrap.worker_venv_exists()
        previous = None
        for _ in range(40):
            redraw(win)
            yield
            current = screenshot(win, work / "settle.png")
            if previous is not None:
                delta = int((np.abs(current - previous).max(axis=2) > 0.05).sum())
                if delta < 200:
                    break
            previous = current
            yield
        before = capture(win, "before")
        yield

        spot = import_button_spot(win, before)
        print(f"[import-cad] Import button at {spot}", flush=True)
        yield from click(win, spot)
        for _ in range(3):
            redraw(win)
            yield
        setup = capture(win, "setup", keep="setup-popup.png")
        yield
        rect, _diff = changed_rect(before, setup)
        if rect is None or rect[2] - rect[0] > 1200 or rect[3] - rect[1] > 700:
            rect = find_popup_rect(setup)
        assert rect is not None, "the Set Up CAD Import popup did not open"
        left, bottom, right, top = rect
        print(f"[import-cad] setup popup rect {rect}", flush=True)
        assert right - left > 400 and top - bottom > 150, rect
        assert install_calls == [], "something started an install before Download was clicked"

        download = download_button_spot(setup, rect)
        print(f"[import-cad] Download button at {download}", flush=True)
        yield from click(win, download)
        assert len(install_calls) == 1, f"Download did not start one install: {install_calls}"
        assert install_calls[0]["consent"] is True, "Download is not the consent"
        assert install_calls[0]["repair"] is False

        if MODE == "open-file":
            yield from open_file_while_installing(win, ops, statuses, install_calls)
            print(f"[import-cad] open-file status words: {statuses}", flush=True)
            return
        assert MODE == "import", f"unknown PLINTH_GUI_MODE: {MODE!r}"

        reached = False
        for _ in range(30):
            if ops._SETUP_STATE.get("message") == "Downloading CAD import...":
                reached = True
                break
            yield
        assert reached, f"progress never showed the download word: {ops._SETUP_STATE}"
        for _ in range(4):
            redraw(win)
            yield
        downloading = capture(win, "progress_downloading", keep="progress-downloading.png")
        yield
        assert len(install_calls) == 1, "a second install started during the download"
        assert "Downloading CAD import..." in statuses, statuses

        reached = False
        for _ in range(40):
            if ops._SETUP_STATE.get("message") == "Checking...":
                reached = True
                break
            yield
        assert reached, f"progress never showed the checking word: {ops._SETUP_STATE}"
        for _ in range(4):
            redraw(win)
            yield
        checking = capture(win, "progress_checking", keep="progress-checking.png")
        yield
        first_rect = find_popup_rect(downloading)
        second_rect = find_popup_rect(checking)
        assert first_rect is not None, "no progress popup while downloading"
        assert second_rect is not None, "no progress popup while checking"
        x0 = min(first_rect[0], second_rect[0])
        y0 = min(first_rect[1], second_rect[1])
        x1 = max(first_rect[2], second_rect[2])
        y1 = max(first_rect[3], second_rect[3])
        changed = int(
            (
                np.abs(downloading[y0:y1, x0:x1] - checking[y0:y1, x0:x1]).max(axis=2) > 0.05
            ).sum()
        )
        changed_w, changed_h = x1 - x0, y1 - y0
        print(
            f"[import-cad] progress popups {first_rect} -> {second_rect}; "
            f"repainted {changed} px in {changed_w}x{changed_h}",
            flush=True,
        )
        assert changed > 200, "the progress popup did not redraw with the new words"
        assert changed_w < 1200 and changed_h < 300, (changed_w, changed_h)
        assert "Checking..." in statuses, statuses
        assert set(statuses) <= PLAIN_WORDS | {None}, statuses
        for item in statuses:
            lowered = (item or "").lower()
            assert "ocp" not in lowered and "collecting" not in lowered, statuses


        found = None
        for _ in range(80):
            found = file_browser()
            if found is not None:
                break
            yield
        assert found is not None, "the file browser did not open by itself after setup"
        fb_win, fb_area = found
        print(f"[import-cad] file browser {fb_win.width}x{fb_win.height}", flush=True)
        assert statuses and statuses[-1] is None, f"status text was not cleared: {statuses}"
        assert not ops._PENDING_RESUME, ops._PENDING_RESUME
        for _ in range(3):
            redraw(win)
            yield
        after_setup = screenshot(win, work / "after_setup.png")
        assert find_popup_rect(after_setup) is None, "a popup was left after setup"
        props_region = next((r for r in fb_area.regions if r.type == "TOOL_PROPS"), None)
        assert props_region is not None and props_region.width > 100, "no side panel in the browser"

        params = fb_area.spaces.active.params
        for value in (str(data_dir) + os.sep, (str(data_dir) + os.sep).encode()):
            try:
                params.directory = value
            except (TypeError, ValueError):
                continue
            if str(params.directory).find(str(data_dir)) >= 0:
                break
        params.filename = source.name
        raw_directory = params.directory
        directory_text = (
            raw_directory.decode() if isinstance(raw_directory, bytes) else str(raw_directory)
        )
        assert directory_text.find(str(data_dir)) >= 0, raw_directory
        assert Path(directory_text).resolve() == data_dir.resolve(), raw_directory
        assert Path(directory_text).resolve() != Path.home().resolve(), raw_directory
        assert params.filename == source.name, params.filename
        for _ in range(3):
            redraw(fb_win)
            yield
        fb_pixels = capture(fb_win, "file_browser", keep="file-browser.png")
        yield
        execute = execute_button_spot(fb_pixels, fb_area)
        print(f"[import-cad] file browser execute button at {execute}", flush=True)
        before_objects = set(win.scene.objects)
        os.environ["PLINTH_WORKER_PYTHON"] = real_worker
        # The file browser window closes as soon as its execute button is pressed.
        yield from click(fb_win, execute, redraw_after=False)

        new_meshes = []
        for _ in range(160):
            new_meshes = [
                obj
                for obj in win.scene.objects
                if obj not in before_objects and obj.type == "MESH"
            ]
            if new_meshes:
                break
            yield
        assert new_meshes, "no parts appeared after choosing the CAD file"
        yield
        yield
        redraw(win)
        yield
        imported = capture(win, "imported", keep="imported.png")
        assert find_popup_rect(imported) is None, "a popup was left in the imported picture"
        yield
        names = sorted(
            obj.name.rsplit(".", 1)[0] if obj.name.rsplit(".", 1)[-1].isdigit() else obj.name
            for obj in new_meshes
        )
        print(f"[import-cad] imported parts: {names}", flush=True)
        assert any(name == "Simple Box" for name in names), names
        print(f"[import-cad] status words: {statuses}", flush=True)
    finally:
        bootstrap.run_bootstrap_in_thread = original_run
        ops._set_status_text = original_status
        ops._redraw_all = original_redraw
        if real_worker:
            os.environ["PLINTH_WORKER_PYTHON"] = real_worker
        try:
            shutil.rmtree(work, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass


gui.steps = steps
gui.OK_MESSAGE = "IMPORT_CAD_GUI_OK"


# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Import CAD flow: file picker, setup popup and shared worker install, headless."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from bl_helpers import extension_module, repo_root


def _mods():
    name = extension_module()
    return (
        name,
        importlib.import_module(name + ".ui.import_ops"),
        importlib.import_module(name + ".ui.preferences"),
        importlib.import_module(name + ".importers.bootstrap"),
    )


class _Layout:
    """Records labels, props and operators a draw() call asks for."""

    def __init__(self) -> None:
        self.labels: list[str] = []
        self.props: list[Any] = []
        self.operators: list[tuple[str, Any]] = []

    def label(self, *args, **kwargs):
        self.labels.append(str(kwargs.get("text", args[0] if args else "")))

    def prop(self, *args, **kwargs):
        self.props.append(args[1] if len(args) > 1 else kwargs.get("data", ""))

    def operator(self, idname, *args, **kwargs):
        item = SimpleNamespace(**kwargs)
        self.operators.append((idname, item))
        return item

    def row(self, *_args, **_kwargs):
        return self

    def column(self, *_args, **_kwargs):
        return self

    def box(self, *_args, **_kwargs):
        return self

    def separator(self, *_args, **_kwargs):
        return None


class _Tool:
    """Stand-in operator instance with Blender's properties helper."""

    def __init__(self, filepath: str = "", *, explicit: bool = False) -> None:
        self.filepath = filepath
        self.explicit = explicit
        self.properties = SimpleNamespace(
            is_property_set=lambda name: bool(self.explicit and name == "filepath")
        )


class _Manager:
    """Records which dialog or browser invoke chooses."""

    def __init__(self) -> None:
        self.files: list[Any] = []
        self.dialogs: list[dict[str, Any]] = []
        self.popups: list[dict[str, Any]] = []

    def fileselect_add(self, operator) -> None:
        self.files.append(operator)

    def invoke_props_dialog(self, operator, **kwargs):
        self.dialogs.append({"operator": operator, **kwargs})
        return {"RUNNING_MODAL"}

    def invoke_popup(self, operator, **kwargs):
        self.popups.append({"operator": operator, **kwargs})
        return {"RUNNING_MODAL"}


def _context(manager: Any = None) -> Any:
    return SimpleNamespace(window=None, window_manager=manager or _Manager(), scene=None)


def test_import_choice_is_one_pure_function() -> None:
    _name, ops, _prefs, _bootstrap = _mods()
    choose = ops.choose_import_action
    assert choose(worker_installed=False, filepath="") == ops.IMPORT_ACTION_SETUP
    assert choose(worker_installed=False, filepath="/tmp/a.step") == ops.IMPORT_ACTION_SETUP
    assert choose(worker_installed=True, filepath="") == ops.IMPORT_ACTION_FILES
    assert choose(worker_installed=True, filepath="   ") == ops.IMPORT_ACTION_FILES
    assert choose(worker_installed=True, filepath="/tmp/a.step") == ops.IMPORT_ACTION_DIALOG


def test_import_invoke_picks_setup_browser_or_dialog() -> None:
    _name, ops, _prefs, _bootstrap = _mods()
    original_worker = ops._worker_python_or_none
    original_open = ops._open_setup_dialog
    opened: list[str] = []
    try:
        ops._open_setup_dialog = lambda _context, filepath: (
            opened.append(filepath) or {"RUNNING_MODAL"}
        )
        # No worker: setup popup, and a remembered filepath is not passed on.
        ops._worker_python_or_none = lambda: None
        tool = _Tool("old.step")
        manager = _Manager()
        assert ops.PLINTH_OT_import_cad.invoke(tool, _context(manager), None) == {
            "CANCELLED"
        }
        assert tool.filepath == ""
        assert opened == [""], opened
        assert not manager.files and not manager.dialogs
        # No worker with a dropped file: setup popup carries the file.
        tool = _Tool("/tmp/dropped.step", explicit=True)
        ops.PLINTH_OT_import_cad.invoke(tool, _context(manager), None)
        assert opened[-1] == "/tmp/dropped.step", opened

        # Worker installed, no file: Blender's file browser opens modal.
        ops._worker_python_or_none = lambda: "/fake/worker/python"
        tool = _Tool("old.step")
        manager = _Manager()
        assert ops.PLINTH_OT_import_cad.invoke(tool, _context(manager), None) == {
            "RUNNING_MODAL"
        }
        assert tool.filepath == ""
        assert manager.files == [tool]
        assert not manager.dialogs and not opened[2:]

        # Worker installed, file set by drag and drop: options dialog with "Import".
        tool = _Tool("/tmp/dropped.step", explicit=True)
        manager = _Manager()
        assert ops.PLINTH_OT_import_cad.invoke(tool, _context(manager), None) == {
            "RUNNING_MODAL"
        }
        assert tool.filepath == "/tmp/dropped.step"
        assert not manager.files
        assert len(manager.dialogs) == 1
        assert manager.dialogs[0]["confirm_text"] == "Import"
        assert manager.dialogs[0]["operator"] is tool
    finally:
        ops._worker_python_or_none = original_worker
        ops._open_setup_dialog = original_open


def test_import_operator_drops_worker_download_box() -> None:
    import bpy

    _name, ops, _prefs, _bootstrap = _mods()
    props = bpy.ops.plinth.import_cad.get_rna_type().properties
    assert "allow_worker_download" not in [item.identifier for item in props]
    assert not hasattr(ops.PLINTH_OT_import_cad, "allow_worker_download")
    assert props["filepath"].is_skip_save is True
    assert "allow_worker_download" not in ops.PLINTH_OT_import_cad.__annotations__
    for idname in ("cad_setup", "cad_setup_retry", "import_cad"):
        assert idname in dir(bpy.ops.plinth)
    assert ops.PLINTH_OT_cad_setup.bl_label == "Set Up CAD Import"
    tool = SimpleNamespace(
        filepath="/tmp/a.step",
        quality_level=1,
        quality="standard",
        apply_finish_rules=True,
        rule_set="RULESET_0",
        advanced=False,
        linear_mm=0.0,
        angular_deg=0.0,
        layout=_Layout(),
    )
    ops.PLINTH_OT_import_cad.draw(tool, None)
    assert tool.layout.labels[0] == "File: a.step", tool.layout.labels
    assert not any("worker" in label.lower() for label in tool.layout.labels), tool.layout.labels
    assert "allow_worker_download" not in [str(item) for item in tool.layout.props]


def test_import_rejects_folder_missing_and_wrong_type() -> None:
    import bpy

    _name, ops, _prefs, _bootstrap = _mods()
    here = Path(__file__).resolve().parent
    data = repo_root() / "tests" / "data"
    folder = here / "scripts"
    wrong = here / "run.py"
    missing = here / "no_such_file.step"
    cases = {
        "": ("bad_request", "No STEP/IGES file selected"),
        str(folder): ("import_failed", "That is a folder"),
        str(wrong): ("import_failed", "Not a STEP or IGES file"),
        str(missing): ("not_found", "does not exist"),
    }
    for filepath, (code, fragment) in cases.items():
        problem = ops.import_path_problem(filepath)
        assert problem is not None and problem[0] == code, (filepath, problem)
        assert fragment in problem[1], problem
    assert ops.import_path_problem(str(data / "simple_box.igs")) is None
    assert ops.import_path_problem(str(data / "simple_box.step")) is None

    before = set(bpy.data.objects)
    for filepath, (code, fragment) in cases.items():
        try:
            result = bpy.ops.plinth.import_cad(filepath=filepath)
            raise AssertionError(f"import_cad({filepath!r}) returned {result}")
        except RuntimeError as exc:
            assert fragment in str(exc), str(exc)
        data = ops.last_error_popup_data()
        assert data["code"] == code, data
        assert fragment in data["message"], data
        assert data["copy_button"] == "Copy details"
    assert set(bpy.data.objects) == before, "a rejected path changed the scene"


def test_setup_popup_text_and_buttons() -> None:
    _name, ops, prefs, _bootstrap = _mods()
    tool = SimpleNamespace(progress=False, filepath="", repair=False, layout=_Layout())
    ops.PLINTH_OT_cad_setup.draw(tool, None)
    assert tool.layout.labels == [prefs.SETUP_TEXT_ONE, prefs.SETUP_TEXT_TWO]
    assert prefs.SETUP_TEXT_ONE == "Plinth needs a one-time download to read STEP and IGES files."
    assert prefs.SETUP_TEXT_TWO == "About 80 MB to download, up to 450 MB on disk."

    manager = _Manager()
    original_state = dict(prefs._WORKER_INSTALL_STATE)
    prefs._WORKER_INSTALL_STATE.update(active=False)
    try:
        ops.PLINTH_OT_cad_setup.invoke(tool, _context(manager), None)
        call = manager.dialogs[-1]
        assert call["title"] == "Set Up CAD Import"
        assert call["confirm_text"] == "Download"
        # A running install opens the progress popup instead of a second Download dialog.
        prefs._WORKER_INSTALL_STATE.update(active=True)
        ops.PLINTH_OT_cad_setup.invoke(tool, _context(manager), None)
        assert len(manager.popups) == 1
        assert len(manager.dialogs) == 1
        progress_tool = SimpleNamespace(progress=True, filepath="", repair=False, layout=_Layout())
        ops.PLINTH_OT_cad_setup.invoke(progress_tool, _context(manager), None)
        assert len(manager.popups) == 2
        ops.PLINTH_OT_cad_setup.draw(progress_tool, None)
        assert progress_tool.layout.labels == [
            ops.SETUP_PROGRESS_TEXT,
            ops.SETUP_PROGRESS_NOTE,
        ]
        assert ops.SETUP_PROGRESS_NOTE == "Plinth carries on by itself when it is done."
    finally:
        prefs._WORKER_INSTALL_STATE.clear()
        prefs._WORKER_INSTALL_STATE.update(original_state)


def test_status_text_clear_reaches_every_workspace() -> None:
    _name, ops, _prefs, _bootstrap = _mods()
    calls: dict[str, str | None] = {}

    class _Workspace:
        def __init__(self, name: str) -> None:
            self.name = name

        def status_text_set(self, text: str | None) -> None:
            calls[self.name] = text

    current = _Workspace("current")
    window_workspace = _Workspace("window")
    other = _Workspace("other")
    fake_bpy = SimpleNamespace(
        context=SimpleNamespace(
            workspace=current,
            window_manager=SimpleNamespace(windows=[SimpleNamespace(workspace=window_workspace)]),
        ),
        data=SimpleNamespace(workspaces=[current, window_workspace, other]),
    )
    original_bpy = ops.bpy
    ops.bpy = fake_bpy
    try:
        ops._set_status_text("Checking...")
        assert calls == {"current": "Checking...", "window": "Checking..."}, calls
        calls.clear()
        # A workspace the user switched away from must not keep the old status behind.
        ops._set_status_text(None)
        assert calls == {"current": None, "window": None, "other": None}, calls
    finally:
        ops.bpy = original_bpy


def test_setup_flow_uses_main_window_at_moment_of_use() -> None:
    import contextlib

    _name, ops, prefs, _bootstrap = _mods()
    used_windows: list[Any] = []
    calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    registered: list[Any] = []

    class _Timers:
        def register(self, func, **_kwargs):
            registered.append(func)

        def is_registered(self, _func):
            return False

    class _Context:
        def temp_override(self, **kwargs):
            @contextlib.contextmanager
            def _scope():
                used_windows.append(kwargs.get("window"))
                yield

            return _scope()

    class _Operator:
        def __call__(self, *args, **kwargs):
            calls.append((args, kwargs))
            return {"RUNNING_MODAL"}

    fake_bpy = SimpleNamespace(
        app=SimpleNamespace(timers=_Timers(), background=True),
        context=_Context(),
        ops=SimpleNamespace(
            plinth=SimpleNamespace(cad_setup=_Operator(), import_cad=_Operator())
        ),
    )
    first_window = object()
    second_window = object()
    windows = [first_window]
    original_state = prefs.worker_install_state()
    original_bpy = ops.bpy
    original_main_window = ops._main_window
    original_pending = list(ops._PENDING_RESUME)
    ops.bpy = fake_bpy
    ops._main_window = lambda: windows[0]
    ops._PENDING_RESUME.clear()
    try:
        # Finished before the timer ran: a popup opened now would never close.
        prefs._WORKER_INSTALL_STATE.update(active=False)
        ops._open_setup_progress()
        registered.pop()()
        assert calls == [], calls
        prefs._WORKER_INSTALL_STATE.update(active=True)
        ops._open_setup_progress()
        assert len(registered) == 1
        # The window from when the install started is gone: use the main window now.
        windows[0] = second_window
        registered.pop()()
        assert used_windows == [second_window], used_windows
        windows[0] = first_window
        ops._open_setup_progress()
        registered.pop()()
        assert used_windows == [second_window, first_window], used_windows
        ops._schedule_resume_import("/tmp/a.step")
        assert ops._PENDING_RESUME == ["/tmp/a.step"], ops._PENDING_RESUME
        windows[0] = first_window
        ops._resume_timer()
        assert used_windows[-1] is first_window
        assert calls[-1][0] == ("INVOKE_DEFAULT",), calls
        assert calls[-1][1].get("filepath") == "/tmp/a.step", calls
        assert "window" not in ops._SETUP_STATE
        assert ops._PENDING_RESUME == []
    finally:
        prefs._WORKER_INSTALL_STATE.clear()
        prefs._WORKER_INSTALL_STATE.update(original_state)
        ops.bpy = original_bpy
        ops._main_window = original_main_window
        ops._PENDING_RESUME[:] = original_pending


def test_close_setup_progress_reassigns_workspace() -> None:
    _name, ops, _prefs, _bootstrap = _mods()
    assignments: list[Any] = []
    workspace = object()

    class _Window:
        @property
        def workspace(self):
            return workspace

        @workspace.setter
        def workspace(self, value):
            assignments.append(value)

    win = _Window()
    original_main_window = ops._main_window
    try:
        ops._main_window = lambda: win
        ops._close_setup_progress()
        assert assignments == [workspace], assignments
        ops._main_window = lambda: None
        ops._close_setup_progress()
        assert assignments == [workspace]
    finally:
        ops._main_window = original_main_window


def test_whole_fake_install_leaves_show_tooltips_unchanged() -> None:
    import bpy

    _name, ops, prefs, bootstrap = _mods()
    original_run = bootstrap.run_bootstrap_in_thread
    original_open = ops._open_setup_progress
    original_close = ops._close_setup_progress
    original_run_op = ops._run_import_operator
    original_status = ops._set_status_text
    original_redraw = ops._redraw_all
    original_show_error = ops.show_setup_error
    calls: list[dict[str, Any]] = []
    ran: list[str] = []
    ops._open_setup_progress = lambda: None
    ops._close_setup_progress = lambda: None
    ops._run_import_operator = lambda filepath: ran.append(filepath)
    ops._set_status_text = lambda text: None
    ops._redraw_all = lambda: None
    ops.show_setup_error = lambda exc, *, filepath="": {}
    bootstrap.run_bootstrap_in_thread = _fake_bootstrap(calls)
    ops._PENDING_RESUME.clear()
    prefs._WORKER_INSTALL_STATE.update(active=False, stage="", message="", error=None)
    view = bpy.context.preferences.view
    original_tooltips = bool(view.show_tooltips)
    try:
        # Both a user who sees tooltips and one who hides them keep their setting.
        for wanted in (original_tooltips, not original_tooltips):
            view.show_tooltips = wanted
            manager = _Manager()
            tool = SimpleNamespace(progress=False, filepath="", repair=False)
            ops.PLINTH_OT_cad_setup.invoke(tool, _context(manager), None)
            assert manager.dialogs, "the setup dialog did not open"
            assert bool(view.show_tooltips) is wanted
            assert ops.PLINTH_OT_cad_setup.execute(tool, _context(manager)) == {"FINISHED"}
            assert bool(view.show_tooltips) is wanted
            calls[-1]["progress"]({"stage": "install", "message": "Collecting OCP"})
            assert prefs.run_install_poll() == 0.15
            assert bool(view.show_tooltips) is wanted
            calls[-1]["state"]["python"] = "/fake/worker/python"
            calls[-1]["state"]["done"] = True
            assert prefs.run_install_poll() is None
            assert bool(view.show_tooltips) is wanted
            ops._resume_timer()
            assert bool(view.show_tooltips) is wanted
        assert ran == ["", ""], ran
    finally:
        view.show_tooltips = original_tooltips
        prefs._WORKER_INSTALL_POLL = None
        try:
            if bpy.app.timers.is_registered(prefs._install_timer):
                bpy.app.timers.unregister(prefs._install_timer)
        except Exception:  # noqa: BLE001
            pass
        bootstrap.run_bootstrap_in_thread = original_run
        ops._open_setup_progress = original_open
        ops._close_setup_progress = original_close
        ops._run_import_operator = original_run_op
        ops._set_status_text = original_status
        ops._redraw_all = original_redraw
        ops.show_setup_error = original_show_error
        ops._PENDING_RESUME.clear()
        ops._SETUP_STATE["joined"] = False
        prefs._WORKER_INSTALL_STATE.clear()
        prefs._WORKER_INSTALL_STATE.update(
            active=False, done=False, message="", stage="", error=None, python=""
        )
        prefs._WORKER_INSTALL_PROGRESS_LISTENERS[:] = []
        prefs._WORKER_INSTALL_DONE_LISTENERS[:] = []


def test_worker_missing_tells_user_to_click_import() -> None:
    _name, ops, _prefs, bootstrap = _mods()
    original_worker = ops._worker_python_or_none
    original_bundled = bootstrap._bundled_wheels
    ops._worker_python_or_none = lambda: None
    bootstrap._bundled_wheels = lambda _wheels: []
    try:
        try:
            ops._ensure_worker_for_sync()
            raise AssertionError("_ensure_worker_for_sync did not raise")
        except Exception as exc:  # noqa: BLE001
            assert str(exc) == (
                "Plinth's CAD worker is not installed. Click Import to set up CAD import."
            ), str(exc)
            assert getattr(exc, "code", "") == "worker_not_installed"
    finally:
        ops._worker_python_or_none = original_worker
        bootstrap._bundled_wheels = original_bundled


def test_preferences_text_has_no_python_version_or_allow_network() -> None:
    _name, _ops, prefs, _bootstrap = _mods()
    import bpy

    assert not hasattr(prefs.PLINTH_OT_install_worker, "allow_network")
    worker_props = [p.identifier for p in bpy.ops.plinth.install_worker.get_rna_type().properties]
    assert "allow_network" not in worker_props, worker_props
    assert "repair" in worker_props
    assert prefs.PLINTH_OT_install_worker.bl_label == "Set Up CAD Import"

    manager = _Manager()
    prefs.PLINTH_OT_install_worker.invoke(SimpleNamespace(), _context(manager), None)
    assert manager.dialogs[-1]["confirm_text"] == "Download"

    layout = _Layout()
    tool = SimpleNamespace(layout=layout, repair=False)
    prefs.PLINTH_OT_install_worker.draw(tool, None)
    joined = " ".join(layout.labels)
    assert "Python" not in joined and "CPython" not in joined, joined
    assert "3.12" not in joined, joined
    assert prefs.SETUP_TEXT_ONE in layout.labels
    assert prefs.SETUP_TEXT_TWO in layout.labels

    panel_layout = _Layout()
    panel = SimpleNamespace(layout=panel_layout, memory_limit_mb=8000)
    prefs.PLINTH_AddonPreferences.draw(panel, None)
    assert "Set Up CAD import" in panel_layout.labels
    operator_texts = [str(item.text) for _id, item in panel_layout.operators]
    assert "Set Up CAD Import" in operator_texts, operator_texts
    assert "allow_network" not in [str(item) for item in panel_layout.props]
    assert "Python" not in " ".join(panel_layout.labels)


def _fake_bootstrap(calls: list[dict[str, Any]]):
    def _run(*, progress=None, consent=None, consent_cb=None, repair=False, verify=True):
        state: dict[str, Any] = {"done": False, "error": None, "python": ""}
        calls.append(
            {
                "state": state,
                "progress": progress,
                "consent": consent,
                "repair": repair,
                "verify": verify,
            }
        )
        return SimpleNamespace(name="fake-thread"), state

    return _run


def test_setup_install_shared_callbacks_and_single_install() -> None:
    import bpy

    _name, ops, prefs, bootstrap = _mods()
    errors = importlib.import_module(_name + ".importers.errors")
    original_run = bootstrap.run_bootstrap_in_thread
    original_open = ops._open_setup_progress
    original_run_op = ops._run_import_operator
    original_status = ops._set_status_text
    original_redraw = ops._redraw_all
    original_close = ops._close_setup_progress
    original_show_error = ops.show_setup_error
    calls: list[dict[str, Any]] = []
    opened: list[Any] = []
    ran: list[str] = []
    statuses: list[str | None] = []
    redraws: list[int] = []
    events: list[str] = []
    ops._open_setup_progress = lambda: opened.append(True)
    ops._run_import_operator = lambda filepath: (
        ran.append(filepath),
        events.append("import"),
    )
    ops._set_status_text = lambda text: statuses.append(text)
    ops._redraw_all = lambda: redraws.append(1)
    ops._close_setup_progress = lambda: events.append("close")

    def recording_show_error(exc, *, filepath=""):
        events.append("error")
        return original_show_error(exc, filepath=filepath)

    ops.show_setup_error = recording_show_error
    bootstrap.run_bootstrap_in_thread = _fake_bootstrap(calls)
    ops._PENDING_RESUME.clear()
    prefs._WORKER_INSTALL_STATE.update(active=False, stage="", message="", error=None)
    context = _context()
    try:
        # Success path: one install, plain-words progress, then Import starts again.
        assert ops.start_setup_install(context, filepath="/tmp/a.step") is True
        assert len(calls) == 1
        assert calls[0]["consent"] is True and calls[0]["repair"] is False
        assert len(opened) == 1
        # A second click during the install never starts a second install.
        assert ops.start_setup_install(context, filepath="", repair=True) is False
        assert len(calls) == 1, "a second setup started another install"

        # Raw pip output stays out of the status text; plain words go in.
        calls[0]["progress"]({"stage": "install", "message": "Collecting OCP\nSuccessfully"})
        assert prefs.run_install_poll() == 0.15
        assert statuses[-1] == "Downloading CAD import...", statuses
        status_count = len(statuses)
        open_count = len(opened)
        redraw_count = len(redraws)
        # The same word on the next tick must not rewrite status, redraw or reopen the popup.
        assert prefs.run_install_poll() == 0.15
        assert len(statuses) == status_count, "the status text was rewritten for the same word"
        assert len(opened) == open_count, "the popup was reopened for the same word"
        assert len(redraws) == redraw_count, "everything was redrawn for the same word"
        calls[0]["progress"]({"stage": "venv", "message": "Creating worker environment"})
        assert prefs.run_install_poll() == 0.15
        assert statuses[-1] == "Checking...", statuses
        assert len(statuses) == status_count + 1, statuses
        assert len(opened) == open_count, "a second popup was stacked for a new word"
        assert all("Collecting" not in str(item) for item in statuses), statuses

        state = calls[0]["state"]
        state["python"] = "/fake/worker/python"
        state["done"] = True
        assert prefs.run_install_poll() is None
        assert statuses[-1] is None, "status text was not cleared after success"
        assert ops._PENDING_RESUME == ["/tmp/a.step"], ops._PENDING_RESUME
        assert events == ["close"], f"the progress popup was not closed: {events}"
        ops._resume_timer()
        assert ran == ["/tmp/a.step"], "the import did not start again"
        assert events == ["close", "import"], events
        assert ops._PENDING_RESUME == []

        # Failure path: no import, message plus Try Again and Copy details.
        assert ops.start_setup_install(context, filepath="/tmp/b.step") is True
        assert len(calls) == 2
        calls[1]["progress"]({"stage": "install", "message": "pip failed"})
        assert prefs.run_install_poll() == 0.15
        error = bootstrap.BootstrapError("Worker dependency installation failed (exit 1)")
        calls[1]["state"]["error"] = error
        calls[1]["state"]["done"] = True
        assert prefs.run_install_poll() is None
        assert statuses[-1] is None, "status text was not cleared after failure"
        assert ops._PENDING_RESUME == [], "a failed setup re-ran the import"
        assert ran == ["/tmp/a.step"]
        assert events[-2:] == ["close", "error"], (
            f"the popup was not closed for the error: {events}"
        )
        data = ops.last_setup_error_data()
        friendly = errors.friendly_error(error)
        assert data["message"] == friendly["message"]
        assert str(error) not in data["message"], "raw pip output is in the visible message"
        assert str(error) in data["details"], "the raw text is not in Copy details"
        assert data["filepath"] == "/tmp/b.step"
        assert data["copy_button"] == "Copy details"
        menu_layout = _Layout()
        ops._draw_setup_error_popup(SimpleNamespace(layout=menu_layout), None)
        assert not any("Worker dependency" in label for label in menu_layout.labels)
        buttons = {idname: item for idname, item in menu_layout.operators}
        assert "plinth.cad_setup_retry" in buttons
        assert buttons["plinth.cad_setup_retry"].text == "Try Again"
        assert buttons["plinth.cad_setup_retry"].filepath == "/tmp/b.step"
        assert buttons["plinth.copy_worker_error"].text == "Copy details"

        # Try Again repairs, because a half-made venv counts as installed.
        retry_tool = SimpleNamespace(filepath="/tmp/b.step")
        assert ops.PLINTH_OT_cad_setup_retry.execute(retry_tool, context) == {"FINISHED"}
        assert len(calls) == 3
        assert calls[2]["repair"] is True
        assert calls[2]["consent"] is True
        calls[2]["state"]["done"] = True
        assert prefs.run_install_poll() is None
        ops._resume_timer()
        assert ran == ["/tmp/a.step", "/tmp/b.step"], ran
        assert events[-2:] == ["close", "import"], events

        # Preferences shares the same install and also refuses a second one.
        prefs_tool = SimpleNamespace(repair=True, report=lambda *_args: None)
        assert prefs.PLINTH_OT_install_worker.execute(prefs_tool, context) == {"FINISHED"}
        assert len(calls) == 4 and calls[3]["repair"] is True and calls[3]["consent"] is True
        assert prefs.PLINTH_OT_install_worker.execute(prefs_tool, context) == {"FINISHED"}
        assert len(calls) == 4, "Preferences started a second install"
        calls[3]["state"]["done"] = True
        assert prefs.run_install_poll() is None
        assert prefs.worker_install_state()["active"] is False
        assert prefs.worker_install_state()["message"] == "Worker ready"
    finally:
        prefs._WORKER_INSTALL_POLL = None
        try:
            if bpy.app.timers.is_registered(prefs._install_timer):
                bpy.app.timers.unregister(prefs._install_timer)
        except Exception:  # noqa: BLE001
            pass
        bootstrap.run_bootstrap_in_thread = original_run
        ops._open_setup_progress = original_open
        ops._run_import_operator = original_run_op
        ops._set_status_text = original_status
        ops._redraw_all = original_redraw
        ops._close_setup_progress = original_close
        ops.show_setup_error = original_show_error
        ops._PENDING_RESUME.clear()
        ops._SETUP_STATE["joined"] = False
        prefs._WORKER_INSTALL_STATE.clear()
        prefs._WORKER_INSTALL_STATE.update(
            active=False, done=False, message="", stage="", error=None, python=""
        )
        prefs._WORKER_INSTALL_PROGRESS_LISTENERS[:] = []
        prefs._WORKER_INSTALL_DONE_LISTENERS[:] = []


def test_progress_words_are_plain_and_setup_operators_registered() -> None:
    import bpy

    _name, ops, prefs, _bootstrap = _mods()
    assert prefs.worker_install_progress_word("install") == "Downloading CAD import..."
    assert prefs.worker_install_progress_word("venv") == "Checking..."
    assert prefs.worker_install_progress_word("resolve") == "Checking..."
    assert prefs.worker_install_progress_word("done") == "Checking..."
    retry_ids = [p.identifier for p in bpy.ops.plinth.cad_setup_retry.get_rna_type().properties]
    assert "filepath" in retry_ids, retry_ids
    setup_ids = [p.identifier for p in bpy.ops.plinth.cad_setup.get_rna_type().properties]
    assert {"filepath", "repair", "progress"} <= set(setup_ids), setup_ids
    assert ops.CAD_SETUP_TITLE == "Set Up CAD Import"
    assert callable(ops.start_setup_install)


# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 02 fix-up Blender tests: accuracy, normals, modal, cache, placement, UI."""

from __future__ import annotations

import importlib
import json
import math
import os
import shutil
import signal
import subprocess
import tempfile
import time
import types
from pathlib import Path

from bl_helpers import extension_module, repo_root, run_blender_script, scripts_dir


def _base_name(name: str) -> str:
    return name.rsplit(".", 1)[0] if name.rsplit(".", 1)[-1].isdigit() else name


def _new_objects(before: set) -> list:
    import bpy

    return [obj for obj in bpy.context.scene.objects if obj not in before]


def _remove_objects(before: set) -> None:
    import bpy

    for obj in list(bpy.data.objects):
        if obj not in before:
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except Exception:  # noqa: BLE001
                pass


def _modules():
    module_name = extension_module()
    client = importlib.import_module(module_name + ".importers.client")
    ops = importlib.import_module(module_name + ".ui.import_ops")
    file_compat = importlib.import_module(module_name + ".ui.file_compat")
    return module_name, client, ops, file_compat


def _world_bounds(objects) -> tuple[list[float], list[float]]:
    from mathutils import Vector

    points = []
    for obj in objects:
        if obj.type != "MESH":
            continue
        points.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
    return (
        [min(point[i] for point in points) for i in range(3)],
        [max(point[i] for point in points) for i in range(3)],
    )


def _max_empty_depth(objects) -> int:
    worst = 0
    for obj in objects:
        depth = 0
        current = obj
        while current is not None:
            if current.type == "EMPTY":
                depth += 1
            current = current.parent
        worst = max(worst, depth)
    return worst


def _sharp_edge_count(mesh) -> int:
    attribute = mesh.attributes.get("sharp_edge")
    if attribute is not None:
        return sum(1 for item in attribute.data if item.value)
    count = 0
    for edge in mesh.edges:
        if getattr(edge, "use_edge_sharp", False):
            count += 1
    return count


def _connected_components(mesh) -> int:
    adjacency: dict[int, set[int]] = {}
    for edge in mesh.edges:
        a, b = int(edge.vertices[0]), int(edge.vertices[1])
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
    seen: set[int] = set()
    components = 0
    for vertex in range(len(mesh.vertices)):
        if vertex in seen or vertex not in adjacency:
            continue
        components += 1
        stack = [vertex]
        seen.add(vertex)
        while stack:
            current = stack.pop()
            for neighbour in adjacency.get(current, ()):
                if neighbour not in seen:
                    seen.add(neighbour)
                    stack.append(neighbour)
    return components


def _mesh_corner_angle(mesh) -> float:
    worst = 0.0
    normals = mesh.polygon_normals
    corner_normals = mesh.corner_normals
    for polygon in mesh.polygons:
        normal = getattr(normals[polygon.index], "vector", normals[polygon.index])
        for loop_index in range(polygon.loop_start, polygon.loop_start + polygon.loop_total):
            custom_item = corner_normals[loop_index]
            custom = getattr(custom_item, "vector", custom_item)
            dot = max(
                -1.0,
                min(1.0, sum(float(normal[k]) * float(custom[k]) for k in range(3))),
            )
            worst = max(worst, math.degrees(math.acos(dot)))
    return worst


def test_criterion_1_all_fixtures_in_blender() -> None:
    import bpy

    _module_name, _client, ops, _compat = _modules()
    data_dir = repo_root() / "tests" / "data"
    expected_all = json.loads((data_dir / "expected.json").read_text(encoding="utf-8"))["files"]
    for name, expected in expected_all.items():
        before = set(bpy.data.objects)
        try:
            response = ops.import_cad_into_scene(
                bpy.context, str(data_dir / name), quality="draft"
            )
            objects = _new_objects(before)
            assert len(objects) == expected["object_count"], name
            mesh_count = len([obj for obj in objects if obj.type == "MESH"])
            empty_count = len([obj for obj in objects if obj.type == "EMPTY"])
            assert mesh_count == expected["mesh_count"], name
            assert empty_count == expected["empty_count"], name
            assert _max_empty_depth(objects) == expected["max_empty_depth"], name
            names = {_base_name(obj.name) for obj in objects}
            for wanted in expected["names"]:
                assert wanted in names, f"{name}: missing name {wanted}"
            colors = {
                material.name
                for obj in objects
                if obj.type == "MESH"
                for material in obj.data.materials
                if material is not None and material.name.startswith("CAD #")
            }
            expected_colors = {
                "CAD #" + color.lstrip("#").upper() for color in expected["color_hexes"]
            }
            assert colors == expected_colors, f"{name}: {colors} != {expected_colors}"
            low, high = _world_bounds(objects)
            got_bbox = [high[i] - low[i] for i in range(3)]
            for got, wanted in zip(got_bbox, expected["bbox_size_mm"], strict=True):
                tolerance = max(0.0001, abs(wanted) * 0.001)
                assert abs(got * 1000.0 - wanted) <= tolerance, f"{name} bbox: {got_bbox}"
            assert abs(low[2]) <= 1e-4, f"{name}: min Z after placement {low[2]}"
            assert abs((low[0] + high[0]) / 2.0) <= 1e-4, f"{name}: X not centred"
            assert abs((low[1] + high[1]) / 2.0) <= 1e-4, f"{name}: Y not centred"
            assert response["counts"]["part_count"] == expected["part_count"], name
        finally:
            _remove_objects(before)


def test_weld_and_sharp_edges_and_single_island() -> None:
    import bpy

    _module_name, _client, ops, _compat = _modules()
    data_dir = repo_root() / "tests" / "data"
    before = set(bpy.data.objects)
    try:
        ops.import_cad_into_scene(
            bpy.context, str(data_dir / "fillets_smooth.step"), quality="high"
        )
        fillet_objects = _new_objects(before)
        mesh = next(obj.data for obj in fillet_objects if obj.type == "MESH")
        assert fillet_objects
        assert _connected_components(mesh) == 1
        assert _sharp_edge_count(mesh) == 0
    finally:
        _remove_objects(before)
    before = set(bpy.data.objects)
    try:
        ops.import_cad_into_scene(
            bpy.context, str(data_dir / "simple_box.step"), quality="standard"
        )
        box_objects = _new_objects(before)
        mesh = next(obj.data for obj in box_objects if obj.type == "MESH")
        assert _connected_components(mesh) == 1
        assert _sharp_edge_count(mesh) == 12
        assert mesh.has_custom_normals
        assert len(mesh.uv_layers) >= 1
    finally:
        _remove_objects(before)


def test_placement_centres_grounds_and_stores_original_matrix() -> None:
    import bpy

    _module_name, _client, ops, _compat = _modules()
    data_dir = repo_root() / "tests" / "data"
    before = set(bpy.data.objects)
    try:
        ops.import_cad_into_scene(
            bpy.context, str(data_dir / "offset_part.step"), quality="standard"
        )
        objects = _new_objects(before)
        mesh_objects = [obj for obj in objects if obj.type == "MESH"]
        assert mesh_objects
        low, high = _world_bounds(objects)
        assert abs(low[2]) <= 1e-5
        assert abs((low[0] + high[0]) / 2.0) <= 1e-5
        assert abs((low[1] + high[1]) / 2.0) <= 1e-5
        roots = [obj for obj in objects if obj.parent is None]
        assert roots
        for root in roots:
            original = root.get("plinth_original_matrix")
            assert original is not None and len(original) == 16
            # The fixture's geometry is off-origin; the root starts at the
            # origin and placement shifts it by (-0.52, +0.185, -0.075) m.
            assert abs(float(original[3])) <= 1e-6
            assert abs(float(original[7])) <= 1e-6
            assert abs(float(original[11])) <= 1e-6
            placed = root.matrix_world.translation
            assert abs(placed.x + 0.52) <= 1e-5
            assert abs(placed.y - 0.185) <= 1e-5
            assert abs(placed.z + 0.075) <= 1e-5
    finally:
        _remove_objects(before)


def test_cad_colour_material_prop_and_reuse_on_second_import() -> None:
    import bpy

    _module_name, _client, ops, _compat = _modules()
    data_dir = repo_root() / "tests" / "data"
    before = set(bpy.data.objects)
    try:
        ops.import_cad_into_scene(
            bpy.context, str(data_dir / "simple_box.step"), quality="draft"
        )
        first_objects = _new_objects(before)
        first = next(obj for obj in first_objects if obj.type == "MESH")
        first_material = first.data.materials[0]
        assert first_material.name == "CAD #4080C0"
        assert bool(first_material.get("plinth_cad_colour")) is True
        before_second = set(bpy.data.objects)
        ops.import_cad_into_scene(
            bpy.context, str(data_dir / "simple_box.step"), quality="draft"
        )
        second_objects = _new_objects(before_second)
        second = next(obj for obj in second_objects if obj.type == "MESH")
        second_material = second.data.materials[0]
        assert second_material == first_material
        assert second_material.name == "CAD #4080C0"
        base_names = [
            material.name
            for material in bpy.data.materials
            if material.name.startswith("CAD #4080C0")
        ]
        assert base_names == ["CAD #4080C0"], base_names
        assert bool(second_material.get("plinth_cad_colour")) is True
        _remove_objects(before_second)
    finally:
        _remove_objects(before)


def test_brep_cache_unsaved_relative_save_post_and_missing_helper() -> None:
    completed = run_blender_script(
        scripts_dir() / "probe_cad_cache_save.py", timeout=180
    )
    assert completed.returncode == 0, (completed.stdout + completed.stderr)[-2000:]
    assert "PLINTH_CACHE_SAVE_RESULT=ok" in completed.stdout


def _pump_session(session, timeout: float = 20.0) -> str:
    deadline = time.monotonic() + timeout
    status = "running"
    while time.monotonic() < deadline:
        status = session.on_timer()
        if status != "running":
            return status
        time.sleep(0.05)
    return status


def test_modal_progress_timer_runs_more_than_5_times() -> None:
    import bpy

    _module_name, client, ops, _compat = _modules()
    data_dir = repo_root() / "tests" / "data"
    env = os.environ.copy()
    env["PLINTH_IMPORTER_FAKE_DELAY"] = "2"
    before = set(bpy.data.objects)
    session = ops.ModalImportSession(
        bpy.context,
        str(data_dir / "simple_box.step"),
        quality="draft",
        python=client.find_worker_python(),
        env=env,
    )
    try:
        status = _pump_session(session, timeout=30)
        assert status == "done", session.error
        assert session.timer_handler_calls > 5
        assert ops.import_progress()["updates"] > 5
        assert len(_new_objects(before)) == 1
        assert session.response is not None
    finally:
        _remove_objects(before)
        if not session.done:
            session.cancel()


def test_cancel_sends_esc_kills_pid_and_adds_no_objects() -> None:
    import bpy

    _module_name, client, ops, _compat = _modules()
    data_dir = repo_root() / "tests" / "data"
    env = os.environ.copy()
    env["PLINTH_IMPORTER_FAKE_DELAY"] = "2"
    before = set(bpy.data.objects)
    session = ops.ModalImportSession(
        bpy.context,
        str(data_dir / "simple_box.step"),
        quality="draft",
        python=client.find_worker_python(),
        env=env,
    )
    process = session.process
    assert process is not None
    output_dir = session.output_dir
    proc = process.process
    time.sleep(0.25)
    assert proc.poll() is None
    handled = session.handle_escape(types.SimpleNamespace(type="ESC", value="PRESS"))
    assert handled is True
    assert proc.poll() is not None or proc.wait(timeout=5) is not None
    assert not output_dir.exists()
    assert ops.import_progress()["message"] == "Import cancelled"
    assert _new_objects(before) == []


def test_kill_worker_mid_import_error_and_blender_alive() -> None:
    import bpy

    _module_name, client, ops, _compat = _modules()
    data_dir = repo_root() / "tests" / "data"
    env = os.environ.copy()
    env["PLINTH_IMPORTER_FAKE_DELAY"] = "2"
    before = set(bpy.data.objects)
    session = ops.ModalImportSession(
        bpy.context,
        str(data_dir / "simple_box.step"),
        quality="draft",
        python=client.find_worker_python(),
        env=env,
    )
    try:
        time.sleep(0.3)
        process = session.process
        assert process is not None
        if os.name == "nt":
            process.process.kill()
        else:
            os.kill(process.pid, signal.SIGKILL)
        status = _pump_session(session, timeout=20)
        assert status == "error"
        assert session.error is not None
        assert getattr(session.error, "code", "") == "worker_crashed"
        assert _new_objects(before) == []
        assert bpy.app.binary_path
        assert extension_module() in bpy.context.preferences.addons
        data = ops.build_error_popup_data(session.error)
        assert data["copy_button"] == "Copy details"
        assert data["close_button"] == "Close"
    finally:
        _remove_objects(before)
        if not session.done:
            session.cancel()


def test_corrupt_step_error_popup_data_and_no_scene_changes() -> None:
    import bpy

    _module_name, client, ops, _compat = _modules()
    corrupt = Path(tempfile.mkdtemp(prefix="plinth-corrupt-")) / "corrupt.step"
    corrupt.write_text("not a step\n", encoding="utf-8")
    before = set(bpy.data.objects)
    try:
        try:
            ops.import_cad_into_scene(bpy.context, str(corrupt), quality="draft")
            raise AssertionError("corrupt step unexpectedly imported")
        except client.WorkerError as exc:
            assert exc.code == "import_failed"
            data = ops.build_error_popup_data(exc)
            assert data["code"] == "import_failed"
            assert data["copy_button"] == "Copy details"
            assert data["close_button"] == "Close"
            assert "import_failed" in data["details"]
        assert _new_objects(before) == []
    finally:
        _remove_objects(before)
        shutil.rmtree(corrupt.parent, ignore_errors=True)


def test_bootstrap_offline_wheel_dir_finds_venv_python() -> None:
    module_name, client, _ops, _compat = _modules()
    bootstrap = importlib.import_module(module_name + ".importers.bootstrap")
    tmp_path = Path(tempfile.mkdtemp(prefix="plinth-bootstrap-test-"))
    try:
        _run_bootstrap_test(bootstrap, client, tmp_path)
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def _run_bootstrap_test(bootstrap, client, tmp_path: Path) -> None:
    wheel_dir = tmp_path / "wheels"
    wheel_dir.mkdir()
    (wheel_dir / "stub-1.0-py3-none-any.whl").write_bytes(b"stub")
    lock = tmp_path / "requirements.lock"
    lock.write_text("stub==1.0 --hash=sha256:00\n", encoding="utf-8")
    calls = {}

    def fake_create(python312, target, progress=None):
        calls["create"] = (python312, target)
        python = bootstrap.worker_venv_python(target)
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_text("stub", encoding="utf-8")

    def fake_install(venv_python, lock_path, *, offline_wheels=None, progress=None):
        calls["install"] = (venv_python, lock_path, offline_wheels)

    original = (
        bootstrap.find_python312,
        bootstrap._create_venv,
        bootstrap._pip_install,
        bootstrap._verify_worker,
        client.worker_venv_exists,
        client.worker_venv_python,
    )
    saved_env = {
        key: os.environ.pop(key, None)
        for key in ("PLINTH_WORKER_PYTHON", "PLINTH_IMPORTER_PYTHON")
    }
    try:
        bootstrap.find_python312 = lambda preferred=None: "/usr/bin/python3.12"
        bootstrap._create_venv = fake_create
        bootstrap._pip_install = fake_install
        bootstrap._verify_worker = lambda *_args, **_kwargs: None
        python = bootstrap.bootstrap_worker(
            venv_dir=tmp_path / "worker-venv", wheels=wheel_dir, lock_path=lock
        )
        assert Path(python).is_file()
        assert Path(python) == bootstrap.worker_venv_python(tmp_path / "worker-venv")
        assert (tmp_path / "worker-venv" / bootstrap.READY_MARKER_NAME).is_file()
        assert calls["install"][2] == wheel_dir
        client.worker_venv_exists = lambda *_args, **_kwargs: True
        client.worker_venv_python = lambda *_args, **_kwargs: Path(python)
        assert client.find_worker_python() == str(python)
    finally:
        (
            bootstrap.find_python312,
            bootstrap._create_venv,
            bootstrap._pip_install,
            bootstrap._verify_worker,
            client.worker_venv_exists,
            client.worker_venv_python,
        ) = original
        for key, value in saved_env.items():
            if value is not None:
                os.environ[key] = value


def test_blender_normals_all_fixtures_and_fillet_smoothness() -> None:
    import bpy

    _module_name, client, ops, _compat = _modules()
    data_dir = repo_root() / "tests" / "data"
    expected_all = json.loads((data_dir / "expected.json").read_text(encoding="utf-8"))["files"]
    for name in expected_all:
        for preset in ("draft", "standard", "high", "ultra"):
            before = set(bpy.data.objects)
            try:
                ops.import_cad_into_scene(
                    bpy.context, str(data_dir / name), quality=preset
                )
                objects = [obj for obj in _new_objects(before) if obj.type == "MESH"]
                seen: set[int] = set()
                for obj in objects:
                    pointer = obj.data.as_pointer()
                    if pointer in seen:
                        continue
                    seen.add(pointer)
                    worst = _mesh_corner_angle(obj.data)
                    assert worst <= 90.001, f"{name} at {preset}: {worst:.3f} deg"
            finally:
                _remove_objects(before)
    temp = Path(tempfile.mkdtemp(prefix="plinth-fillet-metrics-"))
    before = set(bpy.data.objects)
    try:
        response = ops.import_cad_into_scene(
            bpy.context,
            str(data_dir / "fillets_smooth.step"),
            quality="high",
            output_dir=str(temp),
        )
        completed = subprocess.run(
            [
                client.find_worker_python(),
                str(data_dir / "normal_metrics.py"),
                str(response["glb_path"]),
                str(data_dir / "fillets_smooth.step"),
            ],
            capture_output=True,
            text=True,
            timeout=120,
            env=client.worker_environment(),
            cwd=str(repo_root()),
            check=False,
        )
        assert completed.returncode == 0, completed.stderr[-1000:]
        metrics = json.loads(completed.stdout.strip().splitlines()[-1])
        print(f"[smoothness-blender] {metrics}")
        assert metrics["max_polygon_angle"] <= 90.001
        assert metrics["max_join_angle"] <= 2.0
        assert metrics["max_analytic_deviation"] <= 1.0
    finally:
        _remove_objects(before)
        shutil.rmtree(temp, ignore_errors=True)


def test_preferences_panel_and_memory_limit_registered() -> None:
    import bpy

    module_name = extension_module()
    prefs_module = importlib.import_module(module_name + ".ui.preferences")
    assert hasattr(bpy.ops.plinth, "install_worker")
    addon = bpy.context.preferences.addons.get(module_name)
    assert addon is not None and addon.preferences is not None
    assert type(addon.preferences).__name__ == "PLINTH_AddonPreferences"
    assert int(addon.preferences.memory_limit_mb) == 8000
    assert hasattr(addon.preferences, "draw")
    assert prefs_module.memory_limit_from_preferences() == 8000
    status = prefs_module.bootstrap.worker_status()
    assert "ready" in status and "venv" in status





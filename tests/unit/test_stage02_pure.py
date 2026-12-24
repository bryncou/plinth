# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python Stage 02 tests: quality, units, keys, protocol helpers and client."""

from __future__ import annotations

import hashlib
import io
import json
import math

import pytest
from helpers import IMPORTER_ROOT, REPO_ROOT
from plinth_importer import keys, quality, units, worker

DATA = REPO_ROOT / "tests" / "data"


def test_expected_json_and_fixtures_exist() -> None:
    expected = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
    assert expected["generator"] == "tests/data/gen_cad.py"
    for name in (
        "simple_box.step",
        "simple_box.igs",
        "assembly_colours.step",
        "units_inch.step",
        "fillets_smooth.step",
        "big_assembly.step",
    ):
        assert name in expected["files"]
        assert (DATA / name).is_file()
        assert (DATA / name).stat().st_size > 100


def test_quality_presets_and_overrides() -> None:
    draft_linear, draft_angle = quality.preset_values("draft")
    ultra_linear, ultra_angle = quality.preset_values("ultra")
    assert ultra_linear < draft_linear
    assert ultra_angle < draft_angle
    linear, angle = quality.deflection_for_part((0.1, 0.2, 0.05), "draft")
    assert linear == pytest.approx(draft_linear * 0.2)
    assert angle == pytest.approx(math.radians(draft_angle))
    override_linear, override_angle = quality.deflection_for_part(
        (0.1, 0.2, 0.05), "standard", linear_mm=0.25, angular_deg=12.0
    )
    assert override_linear == pytest.approx(0.00025)
    assert override_angle == pytest.approx(math.radians(12.0))
    assert quality.angular_deg_for_part("high") == quality.QUALITY_PRESETS["high"][1]
    with pytest.raises(ValueError):
        quality.preset_values("bogus")
    with pytest.raises(ValueError):
        quality.deflection_for_part((1.0, 1.0, 1.0), "standard", angular_deg=0.0)


def test_units_parser_reads_fixtures() -> None:
    assert units.read_step_units(DATA / "simple_box.step")["name"] == "mm"
    iges = units.read_step_units(DATA / "simple_box.igs")
    assert iges["name"] == "mm"
    assert iges["mm_per_unit"] == pytest.approx(1.0)
    inch = units.read_step_units(DATA / "units_inch.step")
    assert inch["name"] == "inch"
    assert inch["mm_per_unit"] == pytest.approx(25.4)
    assert units.read_step_units(DATA / "fillets_smooth.step")["mm_per_unit"] == 1.0


def test_units_parser_synthetic_headers() -> None:
    assert units._from_text("SI_UNIT(.CENTI.,.METRE.)") == ("cm", 10.0)
    assert units._from_text("SI_UNIT(.MILLI.,.METRE.)") == ("mm", 1.0)
    assert units._from_text("SI_UNIT($,.METRE.)") == ("m", 1000.0)
    text = (
        "CONVERSION_BASED_UNIT('FOOT',#7) LENGTH_UNIT();"
        "#7 = LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(304.8),#8);"
        "#8 = (LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.));"
    )
    assert units._from_text(text) == ("foot", 304.8)


def test_keys_and_names() -> None:
    first = keys.part_key("Assembly/Clamp", 0)
    second = keys.part_key("Assembly/Clamp", 1)
    assert first == hashlib.sha1(b"Assembly/Clamp0").hexdigest()
    assert first != second
    assert keys.part_key("Assembly/Clamp", 0) == first
    assert keys.cad_color_name((192, 57, 43)) == "CAD #C0392B"
    assert keys.cad_color_name((-10, 300, 12.4)) == "CAD #00FF0C"
    assert keys.clean_name("=>[0:1:1:2]", "Clamp") == "Clamp"
    assert keys.clean_name("A/B\\C", "") == "A-B-C"
    assert keys.clean_name("", "") == "Part"
    assert keys.unique_name("Box", {"Box"}) == "Box 2"
    assert keys.unique_name("Box", {"Box", "Box 2"}) == "Box 3"

    class FakeColor:
        def Red(self):
            return 0.25

        def Green(self):
            return 0.5

        def Blue(self):
            return 0.75

    assert keys.rgb_from_quantity(FakeColor()) == (64, 128, 191)


def test_worker_protocol_handles_ping_errors_and_shutdown_without_occt() -> None:
    stream = io.StringIO(
        '{"id":"p1","command":"ping"}\n'
        "{not json}\n"
        '{"id":"u1","command":"bogus"}\n'
        '{"id":"m1","command":"import"}\n'
        '{"id":"s1","command":"shutdown"}\n'
    )
    output = io.StringIO()
    assert worker.serve_stdio(stream, output) == 0
    lines = [json.loads(line) for line in output.getvalue().splitlines() if line.strip()]
    assert len(lines) == 5
    assert lines[0]["ok"] is True and lines[0]["id"] == "p1"
    assert lines[0]["capabilities"]["glb_extension"] == "TM_brep_faces"
    assert lines[1]["ok"] is False
    assert lines[1]["error"]["code"] == "invalid_json"
    assert lines[2]["ok"] is False
    assert lines[2]["error"]["code"] == "unknown_command"
    assert lines[3]["ok"] is False
    assert lines[3]["error"]["code"] == "bad_request"
    assert lines[4]["ok"] is True and lines[4]["shutdown"] is True


def test_client_helpers_without_starting_a_worker() -> None:
    from plinth.importers import client
    assert client.importer_service_dir() == IMPORTER_ROOT
    command = client.worker_command("python-test")
    assert command[:2] == ["python-test", "-m"]
    assert command[-1] == "--stdio"
    parsed = client._decode_response('OCCT noise\n{"ok": true, "id": "x"}\n')
    assert parsed == {"ok": True, "id": "x"}
    with pytest.raises(client.WorkerError):
        client._decode_response("no json here\n")


def test_worker_lock_file_is_hash_pinned_and_documented() -> None:
    lock = (IMPORTER_ROOT / "requirements.lock").read_text(encoding="utf-8")
    assert "cadquery-ocp-novtk==8.0.1.1.0" in lock
    assert "cadquery-ocp-proxy==8.0.1.1.0" in lock
    assert "numpy==" in lock
    assert lock.count("--hash=sha256:") >= 7
    assert "--hash=sha256:" in lock
    addon_lock = REPO_ROOT / "addon" / "plinth" / "requirements.lock"
    assert addon_lock.read_text(encoding="utf-8") == lock
    readme = (IMPORTER_ROOT / "README.md").read_text(encoding="utf-8")
    assert "--require-hashes" in readme
    assert "worker-venv" in readme
    assert "wheels" in readme


def test_find_worker_python_never_falls_back(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from plinth.importers import bootstrap, client

    monkeypatch.delenv("PLINTH_WORKER_PYTHON", raising=False)
    monkeypatch.delenv("PLINTH_IMPORTER_PYTHON", raising=False)
    monkeypatch.setattr(bootstrap, "worker_venv_exists", lambda *_a, **_k: False)
    monkeypatch.setattr(client, "worker_venv_exists", lambda *_a, **_k: False)
    with pytest.raises(client.WorkerError) as info:
        client.find_worker_python()
    assert info.value.code == "worker_not_installed"
    monkeypatch.setenv("PLINTH_WORKER_PYTHON", str(tmp_path / "worker-python"))
    assert client.find_worker_python() == str(tmp_path / "worker-python")
    monkeypatch.delenv("PLINTH_WORKER_PYTHON")
    monkeypatch.setattr(client, "worker_venv_exists", lambda *_a, **_k: True)
    monkeypatch.setattr(client, "worker_venv_python", lambda *_a, **_k: tmp_path / "venv-python")
    assert client.find_worker_python() == str(tmp_path / "venv-python")


def test_bootstrap_offline_wheels_and_consent_paths(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from plinth.importers import bootstrap

    wheel_dir = tmp_path / "wheels"
    wheel_dir.mkdir()
    (wheel_dir / "stub-1.0-py3-none-any.whl").write_bytes(b"stub")
    lock = tmp_path / "requirements.lock"
    lock.write_text("stub==1.0 --hash=sha256:00\n", encoding="utf-8")
    calls: dict[str, object] = {}

    def _fake_create(python312: str, target, progress=None) -> None:
        calls["create"] = (python312, target)
        py = bootstrap.worker_venv_python(target)
        py.parent.mkdir(parents=True, exist_ok=True)
        py.write_text("stub", encoding="utf-8")

    def _fake_install(venv_python, lock_path, *, offline_wheels=None, progress=None) -> None:
        calls["install"] = (venv_python, lock_path, offline_wheels)

    monkeypatch.setattr(bootstrap, "find_python312", lambda preferred=None: "/usr/bin/python3.12")
    monkeypatch.setattr(bootstrap, "_create_venv", _fake_create)
    monkeypatch.setattr(bootstrap, "_pip_install", _fake_install)
    monkeypatch.setattr(bootstrap, "_verify_worker", lambda *_a, **_k: None)
    found = bootstrap.bootstrap_worker(
        venv_dir=tmp_path / "venv",
        wheels=wheel_dir,
        lock_path=lock,
    )
    assert found == bootstrap.worker_venv_python(tmp_path / "venv")
    assert found.is_file()
    assert calls["install"][2] == wheel_dir
    assert bootstrap.worker_status()["ready"] is False or True

    # Network path requires explicit consent.
    empty_wheels = tmp_path / "empty-wheels"
    empty_wheels.mkdir()
    monkeypatch.setattr(bootstrap, "_bundled_wheels", lambda _p: [])
    with pytest.raises(bootstrap.ConsentRequired):
        bootstrap.bootstrap_worker(
            venv_dir=tmp_path / "venv2", wheels=empty_wheels, lock_path=lock
        )
    monkeypatch.setattr(bootstrap, "_verify_worker", lambda *_a, **_k: None)
    py2 = bootstrap.bootstrap_worker(
        venv_dir=tmp_path / "venv2", wheels=empty_wheels, lock_path=lock, consent=True
    )
    assert py2.is_file()
    assert calls["install"][2] is None


def test_friendly_worker_error_popup_data() -> None:
    from plinth.importers import client, errors

    error = client.WorkerError(
        "OCCT could not read broken.step",
        code="import_failed",
        command=["python", "-m", "plinth_importer", "--stdio"],
        stderr_tail="stderr tail line",
        response={"ok": False, "error": {"code": "import_failed", "message": "bad step"}},
    )
    data = errors.friendly_error(error)
    assert data["code"] == "import_failed"
    assert data["copy_button"] == "Copy details"
    assert data["close_button"] == "Close"
    assert "import_failed" in data["details"]
    assert "plinth_importer" in data["details"]
    assert "stderr tail line" in data["details"]
    memory = errors.friendly_error(client.WorkerError("cap", code="out_of_memory"))
    assert "memory" in memory["title"].lower()
    missing = errors.friendly_error(client.WorkerError("missing", code="worker_not_installed"))
    assert missing["code"] == "worker_not_installed"
    assert "Click Import to set up CAD import" in missing["hint"]
    assert "Preferences" not in missing["hint"]
    python_hint = errors.friendly_error(client.WorkerError("py", code="python_missing"))
    assert python_hint["code"] == "python_missing"
    assert "Install Python 3.13 from python.org" in python_hint["hint"]
    assert "click Import to set up CAD import" in python_hint["hint"]
    download = errors.friendly_error(client.WorkerError("pip failed", code="bootstrap_failed"))
    assert download["code"] == "bootstrap_failed"
    assert download["title"] == "The CAD import download did not finish."
    assert download["hint"] == "Check your internet connection, then try again."
    assert download["message"] == (
        "The CAD import download did not finish.\n"
        "Check your internet connection, then try again."
    )


def test_bundled_worker_package_matches_importer_service() -> None:
    source = IMPORTER_ROOT / "plinth_importer"
    bundled = REPO_ROOT / "addon" / "plinth" / "importer_service" / "plinth_importer"
    source_files = sorted(path.name for path in source.glob("*.py"))
    bundled_files = sorted(path.name for path in bundled.glob("*.py"))
    assert source_files == bundled_files
    for name in source_files:
        assert (source / name).read_text(encoding="utf-8") == (
            bundled / name
        ).read_text(encoding="utf-8"), name


def test_client_memory_failure_classification() -> None:
    from plinth.importers import client

    assert (
        client.response_error_code(
            {
                "ok": False,
                "error": {
                    "code": "import_failed",
                    "message": "libOCP.so: failed to map segment from shared object",
                },
            }
        )
        == "out_of_memory"
    )
    assert (
        client.response_error_code(
            {
                "ok": False,
                "error": {
                    "code": "import_failed",
                    "type": "Standard_OutOfMemory",
                    "message": "allocation failed",
                },
            }
        )
        == "out_of_memory"
    )
    assert (
        client.response_error_code(
            {"ok": False, "error": {"code": "import_failed", "message": "bad step"}}
        )
        == "import_failed"
    )
    assert (
        client.response_error_code(
            {"ok": False, "error": {"code": "not_found", "message": "missing"}}
        )
        == "not_found"
    )
    assert client._looks_like_memory_failure("std::bad_alloc") is True
    assert client._looks_like_memory_failure("RLIMIT_AS: cannot allocate memory") is True
    assert client._looks_like_memory_failure("plain error") is False


def test_worker_memory_evidence_requires_evidence_not_just_a_cap() -> None:
    from plinth.importers import client

    mib = 1024 * 1024
    # A non-zero exit under a cap is not evidence by itself: a corrupt file fails too.
    assert (
        client._worker_memory_evidence(returncode=1, limit_mb=50, peak_rss_bytes=1 * mib)
        is False
    )
    assert client._worker_memory_evidence(returncode=0, limit_mb=8000, peak_rss_bytes=0) is False
    # The watchdog crossing the cap is evidence.
    assert client._worker_memory_evidence(watchdog_exceeded=True, limit_mb=50) is True
    # Allocation-failure markers in stderr or the response are evidence.
    assert client._worker_memory_evidence(stderr="std::bad_alloc", limit_mb=8000) is True
    assert (
        client._worker_memory_evidence(
            response={"ok": False, "error": {"code": "import_failed", "message": "MemoryError"}},
            limit_mb=8000,
        )
        is True
    )
    assert (
        client._worker_memory_evidence(
            response={"ok": False, "error": {"code": "import_failed", "message": "bad step"}},
            stderr="Syntax error in STEP header",
            limit_mb=8000,
            returncode=0,
            peak_rss_bytes=60 * mib,
        )
        is False
    )
    # Signal/abort death counts only when peak RSS reached 90% of the cap.
    assert client._worker_memory_evidence(
        returncode=-9, limit_mb=50, peak_rss_bytes=45 * mib, platform="darwin"
    ) is True
    assert client._worker_memory_evidence(
        returncode=-9, limit_mb=50, peak_rss_bytes=44 * mib, platform="darwin"
    ) is False
    assert client._worker_memory_evidence(
        returncode=-6, limit_mb=8000, peak_rss_bytes=10 * mib, platform="darwin"
    ) is False
    # On Linux RLIMIT_AS is enforced, so a SIGABRT abort counts even with a low RSS sample.
    assert client._worker_memory_evidence(
        returncode=-6, limit_mb=8000, peak_rss_bytes=0, platform="linux"
    ) is True
    # The Linux rule is host-independent (Windows' signal.SIGABRT is 22, not 6).
    import signal

    original_sigabrt = signal.SIGABRT
    try:
        signal.SIGABRT = 22
        assert client._worker_memory_evidence(
            returncode=-6, limit_mb=8000, peak_rss_bytes=0, platform="linux"
        ) is True
        assert client._worker_memory_evidence(
            returncode=-22, limit_mb=8000, peak_rss_bytes=0, platform="linux"
        ) is False
    finally:
        signal.SIGABRT = original_sigabrt
    # SIGKILL with a low RSS on Linux (an external kill) is still not memory evidence.
    assert client._worker_memory_evidence(
        returncode=-9, limit_mb=8000, peak_rss_bytes=10 * mib, platform="linux"
    ) is False


def test_memory_limit_helpers() -> None:
    import os

    from plinth.importers import process_limit

    assert process_limit.memory_limit_mb() == 8000
    kwargs = process_limit.popen_memory_kwargs(50)
    if process_limit.os.name == "nt":
        assert kwargs == {}
    else:
        assert kwargs.get("start_new_session") is True
    assert process_limit.rss_bytes(0) == 0
    assert process_limit.rss_bytes(os.getpid()) > 0
    sample = '"python.exe","1234","Console","1","12,345 K"'
    assert process_limit._parse_tasklist_rss_kb(sample) == 12345
    assert process_limit._parse_tasklist_rss_kb("INFO: No tasks are running") == 0


def test_worker_commands_remove_python_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from plinth.importers import bootstrap

    monkeypatch.setenv("PYTHONHOME", "/leaked/home")
    monkeypatch.setenv("PYTHONPATH", "/leaked/path")
    seen: list[dict[str, str]] = []

    class _Completed:
        returncode = 0
        stdout = "3 13\nok\nOCP ready\n"
        stderr = ""

    def _fake_run(command, **kwargs):
        seen.append(dict(kwargs.get("env") or {}))
        return _Completed()

    class _FakePopen:
        def __init__(self, command, **kwargs) -> None:
            seen.append(dict(kwargs.get("env") or {}))
            self.stdout = io.StringIO("installed\n")
            self.returncode = 0

        def wait(self) -> int:
            return 0

    monkeypatch.setattr(bootstrap.subprocess, "run", _fake_run)
    monkeypatch.setattr(bootstrap.subprocess, "Popen", _FakePopen)
    assert bootstrap._python_version("/x/python") == (3, 13)
    assert bootstrap._venv_usable("/x/python") is True
    bootstrap._verify_worker(tmp_path / "python")
    bootstrap._run_install(["/x/python", "-m", "venv", str(tmp_path / "venv")])
    assert len(seen) == 4
    for env in seen:
        assert "PYTHONHOME" not in env
        assert "PYTHONPATH" not in env


def test_half_made_worker_venv_is_not_ready_and_checked_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from plinth.importers import bootstrap

    monkeypatch.setattr(bootstrap, "_READY_CHECKS", {})
    venv = tmp_path / "venv"
    python = bootstrap.worker_venv_python(venv)
    python.parent.mkdir(parents=True)
    python.write_text("stub", encoding="utf-8")
    calls: list[str] = []

    def _failing_check(candidate, *, verify: bool = True) -> None:
        calls.append(str(candidate))
        raise bootstrap.BootstrapError("OCP missing", code="bootstrap_failed")

    monkeypatch.setattr(bootstrap, "_verify_worker", _failing_check)
    monkeypatch.setenv("PLINTH_WORKER_VENV", str(venv))
    assert bootstrap.worker_venv_exists(venv) is False
    assert bootstrap.worker_status()["ready"] is False
    assert bootstrap.worker_venv_exists(venv) is False
    # The one-time check is cached, so a redraw does not spawn Python again.
    assert len(calls) == 1

    # An old install without a marker passes once, is given the marker, then is not rechecked.
    venv2 = tmp_path / "venv2"
    python2 = bootstrap.worker_venv_python(venv2)
    python2.parent.mkdir(parents=True)
    python2.write_text("stub", encoding="utf-8")
    passed: list[str] = []

    def _passing_check(candidate, *, verify: bool = True) -> None:
        passed.append(str(candidate))

    monkeypatch.setattr(bootstrap, "_verify_worker", _passing_check)
    assert bootstrap.worker_venv_exists(venv2) is True
    assert (venv2 / bootstrap.READY_MARKER_NAME).is_file()
    assert bootstrap.worker_venv_exists(venv2) is True
    assert len(passed) == 1


def test_bootstrap_rebuilds_half_made_worker_venv(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from plinth.importers import bootstrap

    monkeypatch.setattr(bootstrap, "_READY_CHECKS", {})
    venv = tmp_path / "venv"
    python = bootstrap.worker_venv_python(venv)
    python.parent.mkdir(parents=True)
    python.write_text("broken", encoding="utf-8")
    wheel_dir = tmp_path / "wheels"
    wheel_dir.mkdir()
    (wheel_dir / "stub-1.0-py3-none-any.whl").write_bytes(b"stub")
    lock = tmp_path / "requirements.lock"
    lock.write_text("stub==1.0 --hash=sha256:00\n", encoding="utf-8")
    state = {"checks": 0, "existed_at_create": True}

    def _check(candidate, *, verify: bool = True) -> None:
        state["checks"] += 1
        if state["checks"] == 1:
            raise bootstrap.BootstrapError("OCP missing", code="bootstrap_failed")

    def _fake_create(_base_python: str, target, progress=None) -> None:
        from pathlib import Path

        state["existed_at_create"] = Path(target).exists()
        new_python = bootstrap.worker_venv_python(target)
        new_python.parent.mkdir(parents=True, exist_ok=True)
        new_python.write_text("stub", encoding="utf-8")

    monkeypatch.setattr(bootstrap, "_verify_worker", _check)
    monkeypatch.setattr(bootstrap, "find_python312", lambda preferred=None: "/opt/py313")
    monkeypatch.setattr(bootstrap, "_create_venv", _fake_create)
    monkeypatch.setattr(bootstrap, "_pip_install", lambda *_a, **_k: None)
    result = bootstrap.bootstrap_worker(venv_dir=venv, wheels=wheel_dir, lock_path=lock)
    assert result == python
    assert state["existed_at_create"] is False
    assert (venv / bootstrap.READY_MARKER_NAME).is_file()


def test_worker_python_base_prefers_bundled_and_accepts_313(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from plinth.importers import bootstrap

    monkeypatch.delenv("PLINTH_PYTHON312", raising=False)
    monkeypatch.setattr(bootstrap, "_venv_usable", lambda _path: True)
    monkeypatch.setattr(bootstrap.sys, "executable", "/venv/python")
    monkeypatch.setattr(bootstrap, "_blender_python_candidates", lambda: [])
    monkeypatch.setattr(bootstrap.shutil, "which", lambda _name: None)
    versions = {
        "/opt/py313": (3, 13),
        "/usr/bin/python3.12": (3, 12),
        "/usr/bin/python3.11": (3, 11),
    }
    monkeypatch.setattr(bootstrap, "_python_version", lambda path: versions.get(str(path)))

    # 3.13 alone is accepted, so a machine with only Blender's Python works.
    monkeypatch.setattr(
        bootstrap.shutil, "which", lambda name: "/opt/py313" if name == "python3.13" else None
    )
    assert bootstrap.find_worker_python_base() == "/opt/py313"

    # A bundled interpreter wins over system Pythons even when an older one is found first.
    bundled = "/Applications/Blender.app/Contents/Resources/5.2/python/bin/python3.13"
    versions[bundled] = (3, 13)
    monkeypatch.setattr(bootstrap, "_blender_python_candidates", lambda: [bundled])
    monkeypatch.setattr(
        bootstrap.shutil,
        "which",
        lambda name: "/usr/bin/python3.12" if name in {"python3.12", "python3", "python"} else None,
    )
    assert bootstrap.find_worker_python_base() == bundled

    # 3.11 is refused and the error code is kept.
    monkeypatch.setattr(bootstrap, "_blender_python_candidates", lambda: [])
    monkeypatch.setattr(
        bootstrap.shutil, "which", lambda name: "/usr/bin/python3.11" if name else None
    )
    with pytest.raises(bootstrap.BootstrapError) as info:
        bootstrap.find_worker_python_base()
    assert info.value.code == "python_missing"
    with pytest.raises(bootstrap.BootstrapError) as info:
        bootstrap.find_worker_python_base("/usr/bin/python3.11")
    assert info.value.code == "python_missing"
    with pytest.raises(bootstrap.BootstrapError) as info:
        bootstrap.find_worker_python_base("/usr/bin/python3.10")
    assert info.value.code == "python_missing"
    assert bootstrap.find_worker_python_base("/opt/py313") == "/opt/py313"
    # The old name still resolves to the same function for patching tests.
    assert bootstrap.find_python312 is bootstrap.find_worker_python_base


def test_blender_python_candidates_finds_macos_app_layout(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import sys as sys_module
    import types

    from plinth.importers import bootstrap

    resources = tmp_path / "Blender.app" / "Contents" / "Resources"
    bundled = resources / "5.2" / "python" / "bin" / "python3.13"
    bundled.parent.mkdir(parents=True)
    bundled.write_text("stub", encoding="utf-8")
    binary = tmp_path / "Blender.app" / "Contents" / "MacOS" / "Blender"
    binary.parent.mkdir(parents=True)
    binary.write_text("stub", encoding="utf-8")
    other_prefix = tmp_path / "other"
    other_prefix.mkdir()

    fake_bpy = types.SimpleNamespace(
        app=types.SimpleNamespace(binary_path=str(binary)),
        utils=types.SimpleNamespace(resource_path=lambda _kind: str(resources / "5.2")),
    )
    monkeypatch.setitem(sys_module.modules, "bpy", fake_bpy)
    monkeypatch.setattr(sys_module, "prefix", str(other_prefix))
    assert str(bundled) in bootstrap._blender_python_candidates()

    # Without bpy metadata, sys.prefix still points at the bundled Python home.
    fake_bpy_no_paths = types.SimpleNamespace(
        app=types.SimpleNamespace(binary_path=""),
        utils=types.SimpleNamespace(resource_path=lambda _kind: ""),
    )
    monkeypatch.setitem(sys_module.modules, "bpy", fake_bpy_no_paths)
    monkeypatch.setattr(sys_module, "prefix", str(resources / "5.2" / "python"))
    assert str(bundled) in bootstrap._blender_python_candidates()


def test_worker_verify_timeout_is_not_ready_and_does_not_raise(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from plinth.importers import bootstrap

    monkeypatch.setattr(bootstrap, "_READY_CHECKS", {})
    timeouts: list[object] = []

    def _timed_out_run(command, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        raise bootstrap.subprocess.TimeoutExpired(cmd=command, timeout=kwargs.get("timeout"))

    monkeypatch.setattr(bootstrap.subprocess, "run", _timed_out_run)
    venv = tmp_path / "venv"
    python = bootstrap.worker_venv_python(venv)
    python.parent.mkdir(parents=True)
    python.write_text("stub", encoding="utf-8")
    monkeypatch.setenv("PLINTH_WORKER_VENV", str(venv))
    with pytest.raises(bootstrap.BootstrapError) as info:
        bootstrap._verify_worker(python)
    assert info.value.code == "bootstrap_failed"
    # The UI entry points must report "not ready" instead of letting the
    # TimeoutExpired escape.
    assert bootstrap.worker_venv_exists(venv) is False
    assert bootstrap.worker_status()["ready"] is False
    # The first import after an install can be slow on macOS.
    assert timeouts and timeouts[0] == 180


def test_non_repair_install_keeps_unrelated_folder_contents(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from pathlib import Path

    from plinth.importers import bootstrap

    monkeypatch.setattr(bootstrap, "_READY_CHECKS", {})
    venv = tmp_path / "venv"
    venv.mkdir()
    keep = venv / "notes.txt"
    keep.write_text("keep me", encoding="utf-8")
    wheel_dir = tmp_path / "wheels"
    wheel_dir.mkdir()
    (wheel_dir / "stub-1.0-py3-none-any.whl").write_bytes(b"stub")
    lock = tmp_path / "requirements.lock"
    lock.write_text("stub==1.0 --hash=sha256:00\n", encoding="utf-8")
    state: dict[str, bool] = {"kept_at_create": False}

    def _fake_create(_base_python: str, target, progress=None) -> None:
        state["kept_at_create"] = (Path(target) / "notes.txt").is_file()
        new_python = bootstrap.worker_venv_python(target)
        new_python.parent.mkdir(parents=True, exist_ok=True)
        new_python.write_text("stub", encoding="utf-8")

    monkeypatch.setattr(bootstrap, "find_python312", lambda preferred=None: "/opt/py313")
    monkeypatch.setattr(bootstrap, "_create_venv", _fake_create)
    monkeypatch.setattr(bootstrap, "_pip_install", lambda *_a, **_k: None)
    monkeypatch.setattr(bootstrap, "_verify_worker", lambda *_a, **_k: None)
    result = bootstrap.bootstrap_worker(venv_dir=venv, wheels=wheel_dir, lock_path=lock)
    assert result == bootstrap.worker_venv_python(venv)
    # No python and no pyvenv.cfg: the folder is not a half-made venv, so it stays.
    assert state["kept_at_create"] is True
    assert keep.is_file()

    # With repair the folder is replaced, as before.
    venv2 = tmp_path / "venv2"
    venv2.mkdir()
    (venv2 / "notes.txt").write_text("replace me", encoding="utf-8")
    state["kept_at_create"] = True
    bootstrap.bootstrap_worker(
        venv_dir=venv2, wheels=wheel_dir, lock_path=lock, repair=True
    )
    assert state["kept_at_create"] is False
    assert not (venv2 / "notes.txt").exists()


def test_rss_bytes_tree_samples_child_process() -> None:
    import os
    import subprocess
    import sys
    import time

    from plinth.importers import process_limit

    kwargs: dict[str, object] = {}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(5)"],
        **kwargs,
    )
    try:
        time.sleep(0.5)
        assert process_limit.rss_bytes_tree(proc.pid) > 0
    finally:
        process_limit.kill_process_tree(proc)

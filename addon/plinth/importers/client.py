# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Subprocess client for the Plinth importer service (Stage 02).

The add-on never links OCCT.  It starts ``python -m plinth_importer --stdio``
using a separate Python environment and exchanges one JSON request/response per
line.  A worker crash or timeout only raises :class:`WorkerError`; Blender keeps
running.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_TIMEOUT = 300.0


class WorkerError(RuntimeError):
    """Raised when the importer worker fails, crashes or times out."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "worker_error",
        response: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.response = response or {}


def importer_service_dir() -> Path | None:
    """Locate ``importer_service/`` in the repository/extension bundle."""
    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / "importer_service" if len(here.parents) > 3 else None,
        here.parents[2] / "importer_service" if len(here.parents) > 2 else None,
        Path.cwd() / "importer_service",
    ]
    for candidate in candidates:
        if candidate is not None and (candidate / "plinth_importer" / "__init__.py").is_file():
            return candidate
    return None


def _blender_python() -> str | None:
    try:
        import bpy

        binary = Path(str(getattr(bpy.app, "binary_path", "") or "")).resolve()
        resources = binary.parent.parent / "Resources"
        for root in (resources, binary.parent, binary.parent.parent):
            bin_dir = root / "python" / "bin"
            if bin_dir.is_dir():
                for pattern in ("python3*", "python"):
                    for candidate in sorted(bin_dir.glob(pattern)):
                        if candidate.is_file():
                            return str(candidate)
            for candidate in sorted(root.glob("python*/bin/python*")):
                if candidate.is_file():
                    return str(candidate)
        try:
            import bpy.utils

            scripts = bpy.utils.system_resource("SCRIPTS")
            if scripts:
                bin_dir = Path(str(scripts)).parent / "python" / "bin"
                for candidate in sorted(bin_dir.glob("python*")):
                    if candidate.is_file():
                        return str(candidate)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        pass
    return None


def find_worker_python() -> str:
    """Return the Python executable used to launch the importer service.

    Order: ``PLINTH_WORKER_PYTHON`` / ``PLINTH_IMPORTER_PYTHON``, a Python
    launched by the current interpreter when not inside Blender, Blender's
    bundled Python, then ``python3``/``python`` on PATH.
    """
    for env_name in ("PLINTH_WORKER_PYTHON", "PLINTH_IMPORTER_PYTHON"):
        value = os.environ.get(env_name, "").strip()
        if value:
            return value
    executable = Path(sys.executable or "")
    if executable.name.lower().startswith("python"):
        return str(executable)
    for env_name in ("PLINTH_IMPORTER_VENV", "PLINTH_WORKER_VENV"):
        venv = os.environ.get(env_name, "").strip()
        if venv:
            for name in ("python", "python3", "python.exe"):
                candidate = Path(venv) / "bin" / name
                if candidate.is_file():
                    return str(candidate)
    bundled = _blender_python()
    if bundled:
        return bundled
    for name in ("python3", "python"):
        found = shutil.which(name)
        if found:
            return found
    return sys.executable or "python3"


def worker_environment() -> dict[str, str]:
    env = os.environ.copy()
    service_dir = importer_service_dir()
    if service_dir is not None:
        existing = env.get("PYTHONPATH", "")
        parts = [str(service_dir)]
        if existing:
            parts.append(existing)
        env["PYTHONPATH"] = os.pathsep.join(parts)
    env.setdefault("PYTHONUNBUFFERED", "1")
    return env


def worker_command(python: str | None = None) -> list[str]:
    executable = python or find_worker_python()
    return [executable, "-m", "plinth_importer", "--stdio"]


def _decode_response(stdout: str) -> dict[str, Any]:
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("{"):
            try:
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    raise WorkerError("Importer worker returned no JSON response", code="bad_response")


def _timeout_value(timeout: float | None) -> float:
    if timeout is not None:
        return float(timeout)
    try:
        return float(os.environ.get("PLINTH_IMPORTER_TIMEOUT", str(DEFAULT_TIMEOUT)))
    except ValueError:
        return DEFAULT_TIMEOUT


def run_request(
    payload: dict[str, Any],
    *,
    python: str | None = None,
    timeout: float | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run one request in a fresh worker process and return its response dict."""
    request = dict(payload)
    request.setdefault("id", "req")
    line = json.dumps(request, separators=(",", ":"), ensure_ascii=False)
    service_dir = importer_service_dir()
    command = worker_command(python)
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=str(service_dir) if service_dir is not None else None,
            env=env or worker_environment(),
        )
    except OSError as exc:
        raise WorkerError(
            f"Could not start importer worker: {exc}", code="worker_start_failed"
        ) from exc
    try:
        stdout, stderr = process.communicate(line + "\n", timeout=_timeout_value(timeout))
    except subprocess.TimeoutExpired as exc:
        process.kill()
        try:
            process.communicate(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        raise WorkerError(
            f"Importer worker timed out after {_timeout_value(timeout):.1f}s",
            code="timeout",
        ) from exc
    if not stdout.strip():
        tail = (stderr or "").strip()[-800:]
        raise WorkerError(
            f"Importer worker exited without a response (code {process.returncode}): {tail}",
            code="worker_crashed",
        )
    return _decode_response(stdout)


def import_file(
    filepath: str | Path,
    *,
    output_dir: str | Path | None = None,
    quality: str = "standard",
    linear_mm: float | None = None,
    angular_deg: float | None = None,
    include_brep: bool = True,
    python: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Import a CAD file in a worker process; return the parsed response."""
    request: dict[str, Any] = {
        "command": "import",
        "path": str(Path(filepath).expanduser()),
        "quality": quality,
        "include_brep": bool(include_brep),
    }
    if output_dir is not None:
        request["output_dir"] = str(Path(output_dir).expanduser())
    if linear_mm is not None:
        request["linear_mm"] = float(linear_mm)
    if angular_deg is not None:
        request["angular_deg"] = float(angular_deg)
    response = run_request(request, python=python, timeout=timeout)
    if not response.get("ok"):
        error = response.get("error") or {}
        raise WorkerError(
            str(error.get("message") or response.get("message") or "Import failed"),
            code=str(error.get("code") or "import_failed"),
            response=response,
        )
    return response



class WorkerClient:
    """Persistent importer worker process for several imports in one session."""

    def __init__(
        self,
        *,
        python: str | None = None,
        timeout: float | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        self.python = python
        self.timeout = timeout
        self.env = env
        self._process: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._stderr_lines: list[str] = []
        self._counter = 0

    def start(self) -> WorkerClient:
        if self._process is not None and self._process.poll() is None:
            return self
        service_dir = importer_service_dir()
        try:
            self._process = subprocess.Popen(
                worker_command(self.python),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
                cwd=str(service_dir) if service_dir is not None else None,
                env=self.env or worker_environment(),
            )
        except OSError as exc:
            raise WorkerError(
                f"Could not start importer worker: {exc}", code="worker_start_failed"
            ) from exc
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        return self

    def _read_stdout(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        try:
            for line in process.stdout:
                self._lines.put(line)
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._lines.put(None)

    def _read_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        try:
            for line in process.stderr:
                self._stderr_lines.append(line.rstrip())
                if len(self._stderr_lines) > 200:
                    del self._stderr_lines[:100]
        except Exception:  # noqa: BLE001
            pass

    def request(self, payload: dict[str, Any], *, timeout: float | None = None) -> dict[str, Any]:
        if self._process is None or self._process.poll() is not None:
            self.start()
        assert self._process is not None and self._process.stdin is not None
        self._counter += 1
        request = dict(payload)
        request.setdefault("id", f"req-{self._counter}")
        try:
            self._process.stdin.write(
                json.dumps(request, separators=(",", ":"), ensure_ascii=False) + "\n"
            )
            self._process.stdin.flush()
        except Exception as exc:  # noqa: BLE001
            raise WorkerError(
                f"Could not write to importer worker: {exc}", code="worker_crashed"
            ) from exc
        deadline = time.monotonic() + _timeout_value(timeout or self.timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.close()
                raise WorkerError("Importer worker timed out", code="timeout")
            try:
                line = self._lines.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                if self._process is not None and self._process.poll() is not None:
                    tail = "\n".join(self._stderr_lines[-10:])
                    raise WorkerError(
                        f"Importer worker crashed: {tail}", code="worker_crashed"
                    ) from None
                continue
            if line is None:
                tail = "\n".join(self._stderr_lines[-10:])
                raise WorkerError(
                    f"Importer worker closed stdout: {tail}", code="worker_crashed"
                )
            text = line.strip()
            if not text:
                continue
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed


    def import_file(self, filepath: str | Path, **kwargs: Any) -> dict[str, Any]:
        request: dict[str, Any] = {
            "command": "import",
            "path": str(Path(filepath).expanduser()),
            "quality": kwargs.pop("quality", "standard"),
        }
        for key in (
            "output_dir",
            "linear_mm",
            "angular_deg",
            "include_brep",
            "glb_name",
            "sidecar_name",
        ):
            value = kwargs.pop(key, None)
            if value is not None:
                if key == "output_dir":
                    value = str(Path(value).expanduser())
                request[key] = value
        response = self.request(request)
        if not response.get("ok"):
            error = response.get("error") or {}
            raise WorkerError(
                str(error.get("message") or response.get("message") or "Import failed"),
                code=str(error.get("code") or "import_failed"),
                response=response,
            )
        return response

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            if process.poll() is None and process.stdin is not None:
                try:
                    process.stdin.write(
                        json.dumps({"command": "shutdown", "id": "shutdown"}) + "\n"
                    )
                    process.stdin.flush()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    process.stdin.close()
                except Exception:  # noqa: BLE001
                    pass
            try:
                process.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    process.kill()
        except Exception:  # noqa: BLE001
            pass

    def __enter__(self) -> WorkerClient:
        return self.start()

    def __exit__(self, *_exc: Any) -> None:
        self.close()


import_cad = import_file


def ping(*, python: str | None = None, timeout: float | None = None) -> dict[str, Any]:
    """Return the worker's capabilities (raises :class:`WorkerError` if unavailable)."""
    return run_request({"command": "ping"}, python=python, timeout=timeout)


def temp_output_dir(prefix: str = "plinth-import-") -> str:
    return tempfile.mkdtemp(prefix=prefix)

    raise WorkerError("Importer worker returned no JSON response", code="bad_response")

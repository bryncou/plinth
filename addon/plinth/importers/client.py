# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Subprocess client for the Plinth importer service (Stage 02).

The add-on never links OCCT. It starts ``python -m plinth_importer --stdio``
using the private OCP worker venv and exchanges one JSON request/response per
line. A worker crash, timeout or memory-limit kill only raises
:class:`WorkerError`; Blender keeps running.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from . import process_limit
from .bootstrap import worker_venv_exists, worker_venv_python

DEFAULT_TIMEOUT = 300.0


class WorkerError(RuntimeError):
    """Raised when the importer worker fails, crashes or times out."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "worker_error",
        response: dict[str, Any] | None = None,
        command: list[str] | None = None,
        stderr_tail: str = "",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.response = response or {}
        self.command = list(command or [])
        self.stderr_tail = stderr_tail

    def details_text(self) -> str:
        lines = [f"code: {self.code}", f"message: {self}"]
        if self.command:
            lines.append("command: " + " ".join(self.command))
        if self.stderr_tail:
            lines.append("stderr tail:")
            lines.append(self.stderr_tail)
        return "\n".join(lines)


def importer_service_dir() -> Path | None:
    """Locate ``importer_service/`` in the repository/extension bundle."""
    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / "importer_service" if len(here.parents) > 3 else None,
        here.parents[2] / "importer_service" if len(here.parents) > 2 else None,
        here.parents[1] / "importer_service",
        Path.cwd() / "importer_service",
    ]
    for candidate in candidates:
        if candidate is not None and (candidate / "plinth_importer" / "__init__.py").is_file():
            return candidate
    return None


def find_worker_python() -> str:
    """Return the Python executable used to launch the importer service.

    Order: explicit environment override, then the bootstrapped private worker
    venv, then a clear error. We never fall back to Blender's Python or a random
    ``python3`` because those do not contain OCP.
    """
    for env_name in ("PLINTH_WORKER_PYTHON", "PLINTH_IMPORTER_PYTHON"):
        value = os.environ.get(env_name, "").strip()
        if value:
            return str(Path(value).expanduser())
    if worker_venv_exists():
        python = worker_venv_python()
        return str(python)
    raise WorkerError(
        "Plinth's CAD worker is not installed. Open Preferences > Add-ons > "
        "Plinth > Install / Repair worker, or set PLINTH_WORKER_PYTHON.",
        code="worker_not_installed",
    )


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
                if isinstance(parsed, dict) and parsed.get("event") != "progress":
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


def _memory_limit(limit_mb: int | None) -> int:
    return int(limit_mb) if limit_mb is not None else process_limit.memory_limit_mb()


_MEMORY_FAILURE_MARKERS = (
    "memoryerror",
    "bad_alloc",
    "cannot allocate",
    "out of memory",
    "outofmemory",
    "out_of_memory",
    "std::bad_alloc",
    "failed to map segment",
    "cannot map",
    "map zero-fill",
    "not enough memory",
    "memory limit",
    "allocation failed",
    "enomem",
)


def _is_memory_failure_text(text: str) -> bool:
    lowered = (text or "").lower()
    return any(marker in lowered for marker in _MEMORY_FAILURE_MARKERS)


def _looks_like_memory_failure(stderr: str) -> bool:
    return _is_memory_failure_text(stderr)


def _response_is_memory_failure(response: dict[str, Any]) -> bool:
    """Return whether a worker error response describes an allocation failure."""
    chunks = [str(response.get("message") or "")]
    error = response.get("error")
    if isinstance(error, dict):
        for key in ("code", "type", "message", "traceback"):
            chunks.append(str(error.get(key) or ""))
    return _is_memory_failure_text(" ".join(chunks))


# A worker that dies by signal or abort while its sampled peak RSS was at least
# this fraction of the cap is treated as an out-of-memory death. The cap is
# always known (a default of 8000 MB applies when the caller passes none), so
# the classification never depends on whether a limit was passed explicitly.
MEMORY_ABORT_RSS_FRACTION = 0.9

# POSIX SIGABRT is 6 on every Unix. ``signal.SIGABRT`` is 22 on a Windows host, so the
# Linux abort rule uses the POSIX value and does not depend on the platform running it.
_POSIX_SIGABRT = 6

# Windows return codes for an abnormal abort: ``abort()`` (3), access violation
# (0xC0000005), ``__fastfail`` / STATUS_STACK_BUFFER_OVERRUN (0xC0000409) and
# stack overflow (0xC00000FD). A plain killed process (taskkill) returns 1.
_WINDOWS_ABORT_CODES = frozenset({3, 0xC0000005, 0xC0000409, 0xC00000FD})


def _died_by_signal_or_abort(returncode: int | None) -> bool:
    """Return whether ``returncode`` means the worker died by signal or abort."""
    if returncode is None:
        return False
    if returncode < 0:
        # POSIX: negative return code is the terminating signal (SIGABRT, SIGSEGV,
        # SIGKILL from the RSS watchdog or an external kill).
        return True
    if os.name == "nt":
        return returncode in _WINDOWS_ABORT_CODES
    return False


def _worker_memory_evidence(
    *,
    watchdog_exceeded: bool = False,
    stderr: str = "",
    response: dict[str, Any] | None = None,
    returncode: int | None = None,
    peak_rss_bytes: int = 0,
    limit_mb: int | None = None,
    platform: str | None = None,
) -> bool:
    """Return whether the worker's failure is evidence of memory exhaustion.

    Only evidence counts; a non-zero exit code under a cap is not enough, because
    a corrupt file or an ordinary model failure also exits non-zero. Evidence is:

    1. the RSS watchdog saw the worker cross the cap and killed it;
    2. an allocation-failure marker appears in the worker's stderr or response;
    3. the worker died by signal/abort while its peak RSS reached 90% of the cap;
    4. on Linux, where the kernel enforces ``RLIMIT_AS``, an abort (SIGABRT). The
       loader fails to map shared objects under the cap and OCCT aborts.
    """
    if watchdog_exceeded:
        return True
    if _looks_like_memory_failure(stderr):
        return True
    if response is not None and _response_is_memory_failure(response):
        return True
    if _died_by_signal_or_abort(returncode):
        cap_bytes = int(limit_mb or 0) * 1024 * 1024
        if cap_bytes > 0 and peak_rss_bytes >= int(cap_bytes * MEMORY_ABORT_RSS_FRACTION):
            return True
        current_platform = platform if platform is not None else sys.platform
        if current_platform.startswith("linux") and returncode == -_POSIX_SIGABRT:
            return True
    return False


def response_error_code(response: dict[str, Any], default: str = "import_failed") -> str:
    """Return the error code for a failed worker response, mapping OOM kills.

    A worker that aborts or raises inside OCCT under a memory cap can report a
    generic import failure (for example an OCCT ``Standard_OutOfMemory`` or a
    loader error after RLIMIT_AS is hit). Anything that names an allocation
    failure is reported as ``out_of_memory`` so the UI can explain it.
    """
    error = response.get("error")
    code = str(error.get("code") or "") if isinstance(error, dict) else ""
    if not code:
        code = default
    if code != "out_of_memory" and _response_is_memory_failure(response):
        return "out_of_memory"
    return code


def run_request(
    payload: dict[str, Any],
    *,
    python: str | None = None,
    timeout: float | None = None,
    env: dict[str, str] | None = None,
    memory_limit_mb: int | None = None,
) -> dict[str, Any]:
    """Run one request in a fresh worker process and return its response dict."""
    request = dict(payload)
    request.setdefault("id", "req")
    line = json.dumps(request, separators=(",", ":"), ensure_ascii=False)
    service_dir = importer_service_dir()
    command = worker_command(python)
    limit_mb = _memory_limit(memory_limit_mb)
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
            **process_limit.popen_memory_kwargs(limit_mb),
        )
    except OSError as exc:
        raise WorkerError(
            f"Could not start importer worker: {exc}",
            code="worker_start_failed",
            command=command,
        ) from exc
    watchdog = process_limit.MemoryWatchdog(process, limit_mb).start()
    try:
        stdout, stderr = process.communicate(line + "\n", timeout=_timeout_value(timeout))
    except subprocess.TimeoutExpired as exc:
        process_limit.kill_process_tree(process)
        try:
            process.communicate(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        raise WorkerError(
            f"Importer worker timed out after {_timeout_value(timeout):.1f}s",
            code="timeout",
            command=command,
        ) from exc
    finally:
        watchdog.stop()
    if _worker_memory_evidence(
        watchdog_exceeded=watchdog.exceeded,
        stderr=stderr or "",
        returncode=process.returncode,
        peak_rss_bytes=int(watchdog.peak_bytes),
        limit_mb=limit_mb,
    ):
        raise WorkerError(
            f"Importer worker exceeded the {limit_mb} MB memory limit and was stopped",
            code="out_of_memory",
            command=command,
            stderr_tail=(stderr or "")[-800:],
        )
    if not stdout.strip():
        tail = (stderr or "").strip()[-800:]
        raise WorkerError(
            f"Importer worker exited without a response (code {process.returncode}): {tail}",
            code="worker_crashed",
            command=command,
            stderr_tail=tail,
        )
    try:
        response = _decode_response(stdout)
    except WorkerError as exc:
        exc.command = command
        exc.stderr_tail = (stderr or "")[-800:]
        raise
    if not response.get("ok") and _worker_memory_evidence(
        response=response,
        stderr=stderr or "",
        returncode=process.returncode,
        peak_rss_bytes=int(watchdog.peak_bytes),
        limit_mb=limit_mb,
    ):
        raise WorkerError(
            f"Importer worker exceeded the {limit_mb} MB memory limit and was stopped",
            code="out_of_memory",
            response=response,
            command=command,
            stderr_tail=(stderr or "")[-800:],
        )
    return response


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
    memory_limit_mb: int | None = None,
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
    response = run_request(
        request, python=python, timeout=timeout, memory_limit_mb=memory_limit_mb
    )
    if not response.get("ok"):
        error = response.get("error") or {}
        raise WorkerError(
            str(error.get("message") or response.get("message") or "Import failed"),
            code=response_error_code(response),
            response=response,
            command=worker_command(python),
        )
    return response


class ImportProcess:
    """A streaming worker process for the modal import operator.

    JSON lines are queued by a reader thread; the UI timer drains the queue on
    the main thread. Progress lines arrive before the final response.
    """

    def __init__(
        self,
        request: dict[str, Any],
        *,
        python: str | None = None,
        env: dict[str, str] | None = None,
        memory_limit_mb: int | None = None,
        output_dir: Path | None = None,
    ) -> None:
        self.request = dict(request)
        self.request.setdefault("id", "import")
        self.command = worker_command(python)
        self.limit_mb = _memory_limit(memory_limit_mb)
        self.events: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self.stderr_lines: list[str] = []
        self.final: dict[str, Any] | None = None
        self.error: WorkerError | None = None
        self.cancelled = False
        self.finished = False
        self.output_dir = output_dir
        service_dir = importer_service_dir()
        line = json.dumps(self.request, separators=(",", ":"), ensure_ascii=False) + "\n"
        try:
            self.process = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
                cwd=str(service_dir) if service_dir is not None else None,
                env=env or worker_environment(),
                **process_limit.popen_memory_kwargs(self.limit_mb),
            )
        except OSError as exc:
            raise WorkerError(
                f"Could not start importer worker: {exc}",
                code="worker_start_failed",
                command=self.command,
            ) from exc
        self.watchdog = process_limit.MemoryWatchdog(self.process, self.limit_mb).start()
        assert self.process.stdin is not None
        try:
            self.process.stdin.write(line)
            self.process.stdin.flush()
        except Exception as exc:  # noqa: BLE001
            self.cancel()
            raise WorkerError(
                f"Could not write to importer worker: {exc}",
                code="worker_crashed",
                command=self.command,
            ) from exc
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        self.started_at = time.monotonic()

    @property
    def pid(self) -> int:
        return int(self.process.pid)

    def _read_stdout(self) -> None:
        process = self.process
        try:
            if process.stdout is not None:
                for raw in process.stdout:
                    text = raw.strip()
                    if not text:
                        continue
                    try:
                        parsed = json.loads(text)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(parsed, dict):
                        self.events.put(parsed)
        except Exception:  # noqa: BLE001
            pass
        finally:
            self.events.put(None)

    def _read_stderr(self) -> None:
        process = self.process
        try:
            if process.stderr is not None:
                for raw in process.stderr:
                    self.stderr_lines.append(raw.rstrip())
                    if len(self.stderr_lines) > 300:
                        del self.stderr_lines[:150]
        except Exception:  # noqa: BLE001
            pass

    def stderr_tail(self, count: int = 20) -> str:
        return "\n".join(self.stderr_lines[-count:])[-2000:]

    def peak_rss_bytes(self) -> int:
        try:
            return int(self.watchdog.sample())
        except Exception:  # noqa: BLE001
            return 0

    def poll_event(self, timeout: float = 0.0) -> dict[str, Any] | None:
        try:
            event = self.events.get(timeout=timeout) if timeout > 0 else self.events.get_nowait()
        except queue.Empty:
            return None
        if event is None:
            return {"event": "__eof__"}
        return event

    def classify_eof(self) -> WorkerError:
        tail = self.stderr_tail()
        if _worker_memory_evidence(
            watchdog_exceeded=self.watchdog.exceeded,
            stderr=tail,
            returncode=self.process.returncode,
            peak_rss_bytes=int(self.watchdog.peak_bytes),
            limit_mb=self.limit_mb,
        ):
            return WorkerError(
                f"Importer worker exceeded the {self.limit_mb} MB memory limit and was stopped",
                code="out_of_memory",
                command=self.command,
                stderr_tail=tail,
            )
        if self.error is not None:
            return self.error
        return WorkerError(
            f"Importer worker crashed or closed stdout (code {self.process.poll()}): {tail}",
            code="worker_crashed",
            command=self.command,
            stderr_tail=tail,
        )


    def cancel(self) -> None:
        """Kill the worker process tree and discard queued events."""
        self.cancelled = True
        try:
            self.watchdog.stop()
        except Exception:  # noqa: BLE001
            pass
        process_limit.kill_process_tree(self.process)
        try:
            if self.process.stdin is not None:
                self.process.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        self.finished = True

    def wait_result(self, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.cancel()
                raise WorkerError(
                    "Importer worker timed out",
                    code="timeout",
                    command=self.command,
                    stderr_tail=self.stderr_tail(),
                )
            event = self.poll_event(timeout=min(remaining, 0.25))
            if event is None:
                if self.process.poll() is not None and self.events.empty():
                    self.finished = True
                    error = self.classify_eof()
                    self.error = error
                    raise error
                continue
            if event.get("event") == "__eof__":
                if self.process.poll() is None:
                    try:
                        self.process.wait(timeout=3)
                    except Exception:  # noqa: BLE001
                        pass
                self.finished = True
                if self.final is not None:
                    return self.final
                error = self.classify_eof()
                self.error = error
                raise error
            if event.get("event") == "progress":
                continue
            if "ok" in event or "error" in event:
                self.final = event
                self.finished = True
                self.watchdog.stop()
                if not event.get("ok"):
                    error_info = event.get("error") or {}
                    error = WorkerError(
                        str(error_info.get("message") or event.get("message") or "Import failed"),
                        code=response_error_code(event),
                        response=event,
                        command=self.command,
                        stderr_tail=self.stderr_tail(),
                    )
                    self.error = error
                    raise error
                return event


class WorkerClient:
    """Persistent importer worker process for several imports in one session."""

    def __init__(
        self,
        *,
        python: str | None = None,
        timeout: float | None = None,
        env: dict[str, str] | None = None,
        memory_limit_mb: int | None = None,
    ) -> None:
        self.python = python
        self.timeout = timeout
        self.env = env
        self.memory_limit_mb = memory_limit_mb
        self.limit_mb = _memory_limit(memory_limit_mb)
        self._process: subprocess.Popen[str] | None = None
        self._watchdog: process_limit.MemoryWatchdog | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._stderr_lines: list[str] = []
        self._counter = 0

    def start(self) -> WorkerClient:
        if self._process is not None and self._process.poll() is None:
            return self
        service_dir = importer_service_dir()
        limit_mb = self.limit_mb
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
                **process_limit.popen_memory_kwargs(limit_mb),
            )
        except OSError as exc:
            raise WorkerError(
                f"Could not start importer worker: {exc}", code="worker_start_failed"
            ) from exc
        self._watchdog = process_limit.MemoryWatchdog(self._process, limit_mb).start()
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

    def _stderr_tail(self) -> str:
        return "\n".join(self._stderr_lines[-10:])

    def _memory_evidence(self, tail: str) -> bool:
        process = self._process
        watchdog = self._watchdog
        return _worker_memory_evidence(
            watchdog_exceeded=watchdog is not None and watchdog.exceeded,
            stderr=tail,
            returncode=None if process is None else process.returncode,
            peak_rss_bytes=0 if watchdog is None else int(watchdog.peak_bytes),
            limit_mb=self.limit_mb,
        )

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
                    if self._memory_evidence(self._stderr_tail()):
                        raise WorkerError(
                            "Importer worker exceeded the memory limit and was stopped",
                            code="out_of_memory",
                            stderr_tail=self._stderr_tail(),
                        ) from None
                    raise WorkerError(
                        f"Importer worker crashed: {self._stderr_tail()}",
                        code="worker_crashed",
                        stderr_tail=self._stderr_tail(),
                    ) from None
                continue
            if line is None:
                if self._memory_evidence(self._stderr_tail()):
                    raise WorkerError(
                        "Importer worker exceeded the memory limit and was stopped",
                        code="out_of_memory",
                        stderr_tail=self._stderr_tail(),
                    )
                tail = self._stderr_tail()
                raise WorkerError(
                    f"Importer worker closed stdout: {tail}",
                    code="worker_crashed",
                    stderr_tail=tail,
                )
            text = line.strip()
            if not text:
                continue
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                if parsed.get("event") == "progress":
                    continue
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
                code=response_error_code(response),
                response=response,
                stderr_tail=self._stderr_tail(),
            )
        return response

    def close(self) -> None:
        process = self._process
        self._process = None
        watchdog = self._watchdog
        self._watchdog = None
        if watchdog is not None:
            watchdog.stop()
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
                process_limit.kill_process_tree(process)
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





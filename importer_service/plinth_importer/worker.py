# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""JSON-lines stdin/stdout worker protocol (Stage 02).

Each output line is one JSON object.  OCCT's C++ layer can print diagnostics to
the process stdout, so a real worker redirects fd 1 to stderr and keeps the
original descriptor for protocol responses; Blender therefore always receives
only valid JSON lines.
"""

from __future__ import annotations

import errno
import json
import os
import sys
import traceback
from collections.abc import Callable
from typing import Any, TextIO

PROTOCOL_VERSION = 1
ProgressEmit = Callable[[dict[str, Any]], None]


def capabilities() -> dict[str, Any]:
    return {
        "protocol": PROTOCOL_VERSION,
        "formats": [".step", ".stp", ".iges", ".igs"],
        "qualities": ["draft", "standard", "high", "ultra"],
        "glb_extension": "TM_brep_faces",
        "brep_cache": True,
        "worker": "plinth_importer",
        "python": sys.version.split()[0],
    }


def _error(
    base: dict[str, Any], code: str, message: str, exc_type: str = "ValueError"
) -> dict[str, Any]:
    return {
        **base,
        "ok": False,
        "error": {"code": code, "type": exc_type, "message": message},
        "message": message,
    }


def handle_request(
    request: dict[str, Any],
    *,
    request_id: Any = None,
    emit: ProgressEmit | None = None,
) -> tuple[dict[str, Any], bool]:
    """Handle one parsed request; return ``(response, should_shutdown)``."""
    command = str(request.get("command", request.get("cmd", "import")) or "import").strip().lower()
    response_id = request.get("id", request.get("request_id", request_id))
    base: dict[str, Any] = {"protocol": PROTOCOL_VERSION}
    if response_id is not None:
        base["id"] = response_id
    if command in ("ping", "hello", "capabilities", "info"):
        payload = {"ok": True, "capabilities": capabilities(), **capabilities()}
        payload.update(base)
        return payload, False
    if command in ("shutdown", "exit", "quit"):
        return {"ok": True, "shutdown": True, **base}, True
    if command not in ("import", "import_cad", "convert"):
        return _error(base, "unknown_command", f"unknown command: {command!r}"), False
    path = request.get("path") or request.get("file") or request.get("input")
    if not path:
        return _error(base, "bad_request", "missing 'path' in import request"), False
    output_dir = (
        request.get("output_dir")
        or request.get("outputDir")
        or request.get("out_dir")
        or request.get("output")
    )
    quality = str(request.get("quality") or request.get("preset") or "standard")
    linear_mm = request.get("linear_mm", request.get("linearMM"))
    angular_deg = request.get("angular_deg", request.get("angularDeg"))
    include_brep = request.get("include_brep", request.get("includeBrep", True))
    glb_name = request.get("glb_name", request.get("glbName"))
    sidecar_name = request.get("sidecar_name", request.get("sidecarName"))
    try:
        from .pipeline import run_import

        result = run_import(
            path,
            output_dir=output_dir,
            quality=quality,
            linear_mm=None if linear_mm is None else float(linear_mm),
            angular_deg=None if angular_deg is None else float(angular_deg),
            include_brep=bool(include_brep),
            glb_name=glb_name,
            sidecar_name=sidecar_name,
            progress=emit,
        )
    except Exception as exc:  # noqa: BLE001
        message = str(exc) or exc.__class__.__name__
        code = "import_failed"
        lowered = message.lower()
        exc_type = exc.__class__.__name__.lower()
        memory_markers = (
            "bad_alloc",
            "cannot allocate",
            "memoryerror",
            "out of memory",
            "outofmemory",
            "failed to map segment",
            "cannot map",
            "map zero-fill",
            "not enough memory",
            "memory limit",
            "allocation failed",
            "enomem",
        )
        memory_failure = (
            isinstance(exc, MemoryError)
            or getattr(exc, "errno", None) == errno.ENOMEM
            or any(marker in lowered or marker in exc_type for marker in memory_markers)
        )
        if memory_failure:
            code = "out_of_memory"
        elif isinstance(exc, FileNotFoundError):
            code = "not_found"
        elif exc.__class__.__name__ == "CadImportError":
            code = "import_failed"
        elif isinstance(exc, ValueError):
            code = "bad_request"
        response = _error(base, code, message, exc.__class__.__name__)
        response["error"]["traceback"] = traceback.format_exc(limit=4)
        return response, False
    return {**base, "ok": True, **result}, False



def _write_line(stream: TextIO, payload: dict[str, Any]) -> None:
    stream.write(json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n")
    stream.flush()


def _protocol_streams() -> tuple[TextIO, TextIO]:
    """Return ``(input, output)`` while redirecting OCCT stdout diagnostics to stderr."""
    stdin = sys.stdin
    try:
        fileno = sys.stdout.fileno()
        saved_fd = os.dup(fileno)
        output = os.fdopen(saved_fd, "w", encoding="utf-8", buffering=1)
        try:
            os.dup2(2, fileno)
        except OSError:
            pass
        return stdin, output
    except (AttributeError, OSError, ValueError):
        return stdin, sys.stdout


def serve_stdio(
    input_stream: TextIO | None = None,
    output_stream: TextIO | None = None,
) -> int:
    """Read JSON-line requests and write JSON-line responses until EOF/shutdown."""
    if input_stream is None or output_stream is None:
        default_in, default_out = _protocol_streams()
        if input_stream is None:
            input_stream = default_in
        if output_stream is None:
            output_stream = default_out

    def _emit(payload: dict[str, Any]) -> None:
        _write_line(output_stream, {"event": "progress", **payload})

    for raw_line in input_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
            if not isinstance(parsed, dict):
                raise ValueError("request must be a JSON object")
        except Exception as exc:  # noqa: BLE001
            _write_line(
                output_stream,
                {
                    "protocol": PROTOCOL_VERSION,
                    "ok": False,
                    "error": {
                        "code": "invalid_json",
                        "type": exc.__class__.__name__,
                        "message": str(exc),
                    },
                    "message": str(exc),
                },
            )
            continue
        request_id = parsed.get("id", parsed.get("request_id"))
        response, should_shutdown = handle_request(
            parsed, request_id=request_id, emit=_emit
        )
        try:
            _write_line(output_stream, response)
        except BrokenPipeError:
            return 0
        if should_shutdown:
            break
    return 0

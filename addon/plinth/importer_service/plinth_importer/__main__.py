# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line and JSON-lines stdio entry point for the Plinth importer worker."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from .quality import QUALITY_PRESETS
from .worker import PROTOCOL_VERSION, capabilities, serve_stdio


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m plinth_importer",
        description="Plinth out-of-process STEP/IGES importer (JSON-lines over stdio or direct).",
    )
    parser.add_argument("input", nargs="?", help="STEP/IGES file for a one-shot import")
    parser.add_argument(
        "--stdio",
        "--worker",
        dest="stdio",
        action="store_true",
        help="run the JSON-lines worker loop",
    )
    parser.add_argument(
        "--ping",
        action="store_true",
        help="print worker capabilities as JSON and exit",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="print protocol version and exit",
    )
    parser.add_argument("--output-dir", "--out-dir", dest="output_dir", default=None)
    parser.add_argument("--glb", dest="glb", default=None, help="explicit output GLB path")
    parser.add_argument(
        "--sidecar",
        dest="sidecar",
        default=None,
        help="explicit output sidecar JSON path",
    )
    parser.add_argument("--quality", default="standard", choices=sorted(QUALITY_PRESETS))
    parser.add_argument(
        "--linear-mm",
        dest="linear_mm",
        type=float,
        default=None,
        help="override linear mesh deflection in millimetres",
    )
    parser.add_argument(
        "--angular-deg",
        dest="angular_deg",
        type=float,
        default=None,
        help="override angular mesh deflection in degrees",
    )
    parser.add_argument(
        "--no-brep",
        dest="no_brep",
        action="store_true",
        help="skip B-rep cache writing",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="print compact JSON instead of indented JSON",
    )
    return parser


def _write_json(stream: Any, payload: dict[str, Any], compact: bool) -> None:
    if compact:
        text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    else:
        text = json.dumps(payload, indent=2, ensure_ascii=False)
    stream.write(text + "\n")
    stream.flush()


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.version:
        print(json.dumps({"protocol": PROTOCOL_VERSION, "worker": "plinth_importer"}))
        return 0
    if args.ping:
        print(json.dumps({"protocol": PROTOCOL_VERSION, "ok": True, **capabilities()}))
        return 0
    if args.stdio or not args.input:
        return serve_stdio()
    from .pipeline import run_import

    output_dir = Path(args.output_dir).expanduser() if args.output_dir else None
    glb_name = None
    sidecar_name = None
    if args.glb:
        glb_path = Path(args.glb).expanduser()
        output_dir = output_dir or glb_path.parent
        glb_name = glb_path.name
    if args.sidecar:
        sidecar_path = Path(args.sidecar).expanduser()
        output_dir = output_dir or sidecar_path.parent
        sidecar_name = sidecar_path.name
    # Keep OCCT C++ stdout diagnostics away from the JSON result printed below.
    result_stream: Any = sys.stdout
    saved_fd: int | None = None
    try:
        if sys.stdout.fileno() >= 0:
            saved_fd = os.dup(sys.stdout.fileno())
            result_stream = os.fdopen(saved_fd, "w", encoding="utf-8", buffering=1)
            os.dup2(2, sys.stdout.fileno())
    except (AttributeError, OSError, ValueError):
        result_stream = sys.stdout
    try:
        result = run_import(
            args.input,
            output_dir=output_dir,
            quality=args.quality,
            linear_mm=args.linear_mm,
            angular_deg=args.angular_deg,
            include_brep=not args.no_brep,
            glb_name=glb_name,
            sidecar_name=sidecar_name,
        )
        payload: dict[str, Any] = {"protocol": PROTOCOL_VERSION, "ok": True, **result}
        _write_json(result_stream, payload, args.compact)
        return 0
    except Exception as exc:  # noqa: BLE001
        message = str(exc) or exc.__class__.__name__
        payload = {
            "protocol": PROTOCOL_VERSION,
            "ok": False,
            "error": {"code": "import_failed", "type": exc.__class__.__name__, "message": message},
            "message": message,
        }
        _write_json(result_stream, payload, args.compact)
        print(f"plinth_importer: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

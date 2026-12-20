# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reusable two-way .blend compatibility harness (Stage 01c).

All helpers are pure Python and call Blender as a subprocess, so they can be imported from the
headless Blender test suite or from standalone Python (once a Blender binary is configured).
"""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "scripts"
FIXTURES = HERE / "fixtures"
STOCK_SCENE_FIXTURE = FIXTURES / "stock_scene.blend"
PLINTH_STARTUP = (
    REPO_ROOT / "addon" / "plinth" / "app_template" / "plinth_studio" / "startup.blend"
)

BEGIN = "PLINTH_COMPAT_JSON_BEGIN"
END = "PLINTH_COMPAT_JSON_END"
DEFAULT_EXTENSION_MODULE = "bl_ext.user_default.plinth"
MAE_LIMIT = 0.005
P99_LIMIT = 0.03
BLENDER_USER_ENV_KEYS = (
    "BLENDER_USER_CONFIG",
    "BLENDER_USER_SCRIPTS",
    "BLENDER_USER_EXTENSIONS",
    "BLENDER_USER_DATAFILES",
)


def blender_binary(blender: str | os.PathLike[str] | None = None) -> str:
    """Resolve the pinned Blender binary (inside Blender, env override, then PATH)."""
    if blender:
        return str(blender)
    env_blender = os.environ.get("PLINTH_BLENDER")
    if env_blender:
        return env_blender
    try:
        import bpy  # type: ignore[import-not-found]

        return str(bpy.app.binary_path)
    except Exception:  # noqa: BLE001
        discovered = shutil.which("blender")
        if discovered:
            return discovered
        raise RuntimeError(
            "Blender binary not found; pass blender= or set PLINTH_BLENDER"
        ) from None


def _combined(result: subprocess.CompletedProcess[str]) -> str:
    return (result.stdout or "") + "\n" + (result.stderr or "")


def _clean_stock_env() -> tuple[dict[str, str], Path]:
    user_dir = Path(tempfile.mkdtemp(prefix="plinth-compat-stock-"))
    env = os.environ.copy()
    for key in BLENDER_USER_ENV_KEYS:
        env.pop(key, None)
    env["BLENDER_USER_RESOURCES"] = str(user_dir)
    env.pop("PLINTH_COMPAT_ENABLE_MODULE", None)
    return env, user_dir


def _run_checked(
    command: list[str], *, env: dict[str, str], timeout: float, check: bool = True
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if check and result.returncode != 0:
        raise AssertionError(
            f"command exited {result.returncode}: {' '.join(command)}\n{_combined(result)}"
        )
    return result


def run_stock(
    file: str | os.PathLike[str] | None,
    script: str | os.PathLike[str],
    *args: Any,
    blender: str | os.PathLike[str] | None = None,
    timeout: float = 300.0,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run Blender 5.2 headless with ``--factory-startup`` and Plinth not installed.

    Each call gets a fresh temporary ``BLENDER_USER_RESOURCES`` directory with no extensions,
    add-ons or preferences from the developer/CI machine.
    """
    env, user_dir = _clean_stock_env()
    script_path = Path(script)
    if not script_path.is_absolute():
        script_path = SCRIPTS / script_path
    command = [
        blender_binary(blender),
        "-b",
        "--factory-startup",
        "--python-exit-code",
        "1",
        "--python",
        str(script_path),
        "--",
    ]
    if file is not None:
        command.append(str(file))
    command.extend(str(arg) for arg in args)
    try:
        result = _run_checked(command, env=env, timeout=timeout, check=check)
    except subprocess.TimeoutExpired as exc:
        raise AssertionError(f"stock Blender timed out: {' '.join(command)}") from exc
    finally:
        shutil.rmtree(user_dir, ignore_errors=True)
    return result


def run_plinth(
    file: str | os.PathLike[str] | None,
    script: str | os.PathLike[str],
    *args: Any,
    blender: str | os.PathLike[str] | None = None,
    module: str | None = None,
    studio: bool = False,
    timeout: float = 300.0,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run Blender headless with the installed Plinth extension enabled by the script.

    The caller runs inside the test harness user resources where the extension is installed
    (``BLENDER_USER_RESOURCES``); the script enables it with ``PLINTH_COMPAT_ENABLE_MODULE``.
    ``studio=True`` sets ``PLINTH_COMPAT_STUDIO=1`` for scripts that support the Studio load
    path (``render_scene.py`` opens Studio, opens the file, runs activation, then renders).
    """
    base_env = os.environ.copy()
    if not base_env.get("BLENDER_USER_RESOURCES"):
        raise RuntimeError(
            "run_plinth needs BLENDER_USER_RESOURCES with the PyPI extension installed "
            "(use tests/blender/run.py)"
        )
    script_path = Path(script)
    if not script_path.is_absolute():
        script_path = SCRIPTS / script_path
    extension_module = (
        module
        or base_env.get("PLINTH_EXTENSION_MODULE")
        or DEFAULT_EXTENSION_MODULE
    )
    base_env["PLINTH_COMPAT_ENABLE_MODULE"] = extension_module
    if studio:
        base_env["PLINTH_COMPAT_STUDIO"] = "1"
    else:
        base_env.pop("PLINTH_COMPAT_STUDIO", None)
    command = [
        blender_binary(blender),
        "-b",
        "--factory-startup",
        "--python-exit-code",
        "1",
        "--python",
        str(script_path),
        "--",
    ]
    if file is not None:
        command.append(str(file))
    command.extend(str(arg) for arg in args)
    try:
        result = _run_checked(command, env=base_env, timeout=timeout, check=check)
    except subprocess.TimeoutExpired as exc:
        raise AssertionError(f"Plinth Blender timed out: {' '.join(command)}") from exc
    return result


def parse_json(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    output = _combined(result)
    if BEGIN not in output or END not in output:
        raise AssertionError(f"missing compat JSON markers in output:\n{output}")
    payload = output.split(BEGIN, 1)[1].split(END, 1)[0]
    start = payload.find("{")
    if start < 0:
        raise AssertionError(f"missing compat JSON object:\n{output}")
    value, _end = json.JSONDecoder().raw_decode(payload[start:])
    return value


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png_rgb(path: str | os.PathLike[str]) -> tuple[int, int, bytes]:
    """Decode an 8-bit RGB/RGBA non-interlaced PNG to packed RGB bytes."""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"not a PNG: {path}")
    pos = 8
    width = height = 0
    color_type = 6
    idat = bytearray()
    while pos + 8 <= len(data):
        length, chunk_type = struct.unpack(">I4s", data[pos : pos + 8])
        pos += 8
        chunk = data[pos : pos + length]
        pos += length + 4
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, _compress, _filter, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
            if bit_depth != 8 or interlace != 0 or color_type not in (2, 6):
                raise ValueError(
                    f"unsupported PNG format in {path}: depth={bit_depth} color={color_type}"
                )
        elif chunk_type == b"IDAT":
            idat.extend(chunk)
        elif chunk_type == b"IEND":
            break
    if not width or not height or not idat:
        raise ValueError(f"incomplete PNG: {path}")
    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    raw = zlib.decompress(bytes(idat))
    rows: list[bytes] = []
    previous = bytearray(stride)
    offset = 0
    for _row in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset : offset + stride])
        offset += stride
        for index in range(stride):
            left = line[index - bpp] if index >= bpp else 0
            up = previous[index]
            up_left = previous[index - bpp] if index >= bpp else 0
            if filter_type == 1:
                line[index] = (line[index] + left) & 0xFF
            elif filter_type == 2:
                line[index] = (line[index] + up) & 0xFF
            elif filter_type == 3:
                line[index] = (line[index] + ((left + up) >> 1)) & 0xFF
            elif filter_type == 4:
                line[index] = (line[index] + _paeth(left, up, up_left)) & 0xFF
        rows.append(bytes(line))
        previous = line
    if bpp == 3:
        return width, height, b"".join(rows)
    rgb = bytearray()
    for row in rows:
        for index in range(0, len(row), 4):
            rgb.extend(row[index : index + 3])
    return width, height, bytes(rgb)


def compare_pngs(path_a: str | os.PathLike[str], path_b: str | os.PathLike[str]) -> dict[str, Any]:
    """Compare two PNGs by normalized MAE and 99th-percentile pixel difference."""
    width_a, height_a, rgb_a = read_png_rgb(path_a)
    width_b, height_b, rgb_b = read_png_rgb(path_b)
    if (width_a, height_a) != (width_b, height_b):
        raise AssertionError(
            f"render size mismatch: {width_a}x{height_a} vs {width_b}x{height_b}"
        )
    pixel_count = width_a * height_a
    if pixel_count == 0:
        raise AssertionError("empty render")
    total = 0
    pixel_diffs = []
    for offset in range(0, len(rgb_a), 3):
        dr = abs(rgb_a[offset] - rgb_b[offset])
        dg = abs(rgb_a[offset + 1] - rgb_b[offset + 1])
        db = abs(rgb_a[offset + 2] - rgb_b[offset + 2])
        total += dr + dg + db
        pixel_diffs.append(max(dr, dg, db))
    mae = total / (pixel_count * 3 * 255.0)
    pixel_diffs.sort()
    index = min(pixel_count - 1, max(0, math.ceil(0.99 * pixel_count) - 1))
    p99 = pixel_diffs[index] / 255.0
    return {
        "width": width_a,
        "height": height_a,
        "mae": mae,
        "p99": p99,
        "mae_percent": mae * 100.0,
        "p99_percent": p99 * 100.0,
        "within_tolerance": mae <= MAE_LIMIT and p99 <= P99_LIMIT,
        "mae_limit": MAE_LIMIT,
        "p99_limit": P99_LIMIT,
    }


def _render_one(
    file: str | os.PathLike[str],
    runner: str,
    out_path: Path,
    *,
    blender: str | os.PathLike[str] | None,
    scene: str | None,
) -> None:
    args: list[Any] = [out_path]
    if scene:
        args.append(scene)
    if runner == "stock":
        run_stock(file, "render_scene.py", *args, blender=blender)
    elif runner == "plinth":
        run_plinth(file, "render_scene.py", *args, blender=blender, studio=False)
    elif runner == "plinth_studio":
        run_plinth(file, "render_scene.py", *args, blender=blender, studio=True)
    else:
        raise ValueError(f"unknown render runner: {runner!r}")
    if not out_path.is_file():
        raise AssertionError(f"render did not produce {out_path}")


def render_compare(
    file_a: str | os.PathLike[str],
    file_b: str | os.PathLike[str],
    *,
    a_runner: str = "stock",
    b_runner: str = "plinth",
    studio: bool = False,
    blender: str | os.PathLike[str] | None = None,
    out_dir: str | os.PathLike[str] | None = None,
    scene: str | None = None,
) -> dict[str, Any]:
    """Render two files at 256x256, fixed seed, 64 samples, denoise off and compare.

    Defaults to rendering ``file_a`` in stock Blender (no Plinth installed) and ``file_b``
    in a Plinth-enabled process, which is the "stock vs plinth" comparison. Runners are
    ``"stock"``, ``"plinth"`` and ``"plinth_studio"``; ``studio=True`` upgrades a ``"plinth"``
    runner to the Studio load path (open Studio, open file, activation, then render settings).
    """
    if studio and b_runner == "plinth":
        b_runner = "plinth_studio"
    own_tmp = out_dir is None
    work_dir = Path(tempfile.mkdtemp(prefix="plinth-compat-render-")) if own_tmp else Path(out_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        render_a = work_dir / "a.png"
        render_b = work_dir / "b.png"
        _render_one(file_a, a_runner, render_a, blender=blender, scene=scene)
        _render_one(file_b, b_runner, render_b, blender=blender, scene=scene)
        metrics = compare_pngs(render_a, render_b)
        metrics.update(
            {
                "file_a": str(file_a),
                "file_b": str(file_b),
                "a_runner": a_runner,
                "b_runner": b_runner,
                "render_a": str(render_a),
                "render_b": str(render_b),
            }
        )
        return metrics
    finally:
        if own_tmp:
            shutil.rmtree(work_dir, ignore_errors=True)


def assert_render_match(metrics: dict[str, Any]) -> None:
    """Assert a render_compare result is within MAE <= 0.5% and p99 <= 3%."""
    assert metrics["mae"] <= MAE_LIMIT, (
        f"MAE {metrics['mae_percent']:.4f}% exceeds {MAE_LIMIT * 100:.1f}% "
        f"({metrics['file_a']} vs {metrics['file_b']})"
    )
    assert metrics["p99"] <= P99_LIMIT, (
        f"p99 {metrics['p99_percent']:.4f}% exceeds {P99_LIMIT * 100:.1f}% "
        f"({metrics['file_a']} vs {metrics['file_b']})"
    )




def metadata_survives(
    file: str | os.PathLike[str],
    *,
    blender: str | os.PathLike[str] | None = None,
    work_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Plinth save -> stock open+save -> Plinth open; assert plinth metadata is identical."""
    own_tmp = work_dir is None
    temp = Path(tempfile.mkdtemp(prefix="plinth-compat-metadata-")) if own_tmp else Path(work_dir)
    temp.mkdir(parents=True, exist_ok=True)
    try:
        plinth_saved = temp / "plinth_saved.blend"
        stock_resaved = temp / "stock_resaved.blend"
        first = parse_json(
            run_plinth(file, "plinth_open_save.py", plinth_saved, blender=blender)
        )
        run_stock(plinth_saved, "stock_open_save.py", stock_resaved, blender=blender)
        final = parse_json(
            run_plinth(stock_resaved, "plinth_snapshot.py", blender=blender)
        )
        if first["metadata"] != final["metadata"]:
            raise AssertionError(
                "plinth metadata changed after stock open/save:\n"
                f"before={json.dumps(first['metadata'], sort_keys=True)}\n"
                f"after={json.dumps(final['metadata'], sort_keys=True)}"
            )
        return {
            "file": str(file),
            "plinth_saved": str(plinth_saved),
            "stock_resaved": str(stock_resaved),
            "metadata": first["metadata"],
        }
    finally:
        if own_tmp:
            shutil.rmtree(temp, ignore_errors=True)


def stock_snapshot(
    file: str | os.PathLike[str], *, blender: str | os.PathLike[str] | None = None
) -> dict[str, Any]:
    """Return a stock-Blender snapshot of IDs, custom properties, scene and objects."""
    return parse_json(run_stock(file, "stock_snapshot.py", blender=blender))["snapshot"]


def scan_python_drivers(
    file: str | os.PathLike[str], *, blender: str | os.PathLike[str] | None = None
) -> dict[str, Any]:
    """Independently scan a saved file in stock Blender for Python (SCRIPTED) drivers."""
    return parse_json(run_stock(file, "scan_python_drivers.py", blender=blender))


def open_in_plinth_studio(
    file: str | os.PathLike[str],
    *,
    save_to: str | os.PathLike[str] | None = None,
    blender: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Open a file in Plinth Studio headlessly and return the adoption probe payload."""
    args = [save_to] if save_to is not None else []
    return parse_json(run_plinth(file, "plinth_adopt_probe.py", *args, blender=blender))


def plinth_system_property_check(
    file: str | os.PathLike[str], *, blender: str | os.PathLike[str] | None = None
) -> dict[str, Any]:
    """Stock-Blender check for a stored system ``plinth`` property (``scene.plinth``)."""
    return parse_json(
        run_stock(file, "stock_plinth_system_property.py", blender=blender)
    )


def ordinary_snapshot(
    file: str | os.PathLike[str], *, blender: str | os.PathLike[str] | None = None
) -> dict[str, Any]:
    """Stock-Blender snapshot of drivers, image paths and system properties."""
    return parse_json(run_stock(file, "stock_ordinary_check.py", blender=blender))[
        "snapshot"
    ]


def create_studio_only_seed(
    source: str | os.PathLike[str],
    target: str | os.PathLike[str],
    *,
    blender: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Create an ordinary file with a Studio workspace and no Layout workspace."""
    return parse_json(
        run_stock(source, "stock_studio_only_seed.py", target, blender=blender)
    )


def create_ordinary_fixture(
    source: str | os.PathLike[str],
    target: str | os.PathLike[str],
    image_path: str | os.PathLike[str],
    *,
    blender: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Create an ordinary file with simple + Python drivers and an absolute image path."""
    return parse_json(
        run_stock(
            source,
            "stock_ordinary_fixture.py",
            target,
            image_path,
            blender=blender,
        )
    )


def create_hdri_fixture(
    source: str | os.PathLike[str],
    target: str | os.PathLike[str],
    *,
    blender: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Create a scene with a custom HDRI world, 64 samples and AgX."""
    return parse_json(
        run_stock(source, "stock_hdri_fixture.py", target, blender=blender)
    )


def custom_snapshot(
    file: str | os.PathLike[str], *, blender: str | os.PathLike[str] | None = None
) -> dict[str, Any]:
    """Stock-Blender snapshot of world nodes/links, samples, view transform and render."""
    return parse_json(run_stock(file, "stock_custom_snapshot.py", blender=blender))[
        "snapshot"
    ]


def prepare_metadata_file(
    source: str | os.PathLike[str],
    target: str | os.PathLike[str],
    *,
    blender: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Create a copy with raw and registered ``plinth`` metadata for survival tests."""
    return parse_json(
        run_plinth(source, "plinth_prepare_metadata.py", target, blender=blender)
    )


def create_missing_externals_fixture(
    source: str | os.PathLike[str],
    target: str | os.PathLike[str],
    *,
    blender: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Create a Plinth file with a missing label image and a missing B-rep cache path."""
    return parse_json(
        run_plinth(source, "plinth_missing_fixture.py", target, blender=blender)
    )


def create_newer_schema_fixture(
    source: str | os.PathLike[str],
    target: str | os.PathLike[str],
    *,
    blender: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Create a Plinth file whose schema version is current + 1."""
    return parse_json(
        run_plinth(source, "plinth_newer_schema_fixture.py", target, blender=blender)
    )


def copy_active_scene(
    source: str | os.PathLike[str],
    target: str | os.PathLike[str],
    scene: str,
    *,
    blender: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Use stock Blender to save a copy with a named scene active."""
    return parse_json(
        run_stock(source, "stock_copy_active_scene.py", target, scene, blender=blender)
    )




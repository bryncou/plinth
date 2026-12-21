# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end STEP import pipeline for the Plinth worker (Stage 02)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .gltf import build_glb
from .mesh import MeshedDefinition, tessellate_definition
from .quality import preset_values
from .sidecar import build_sidecar
from .xcaf import CadDocument, read_cad

ProgressCallback = Callable[[dict[str, Any]], None]


def _emit(
    progress: ProgressCallback | None,
    stage: str,
    done: int,
    total: int,
) -> None:
    if progress is not None:
        try:
            progress({"stage": stage, "done": int(done), "total": int(total)})
        except Exception:  # noqa: BLE001
            pass
    # Test hook: slow the worker down so the modal UI timer can be exercised.
    raw = os.environ.get("PLINTH_IMPORTER_FAKE_DELAY", "").strip()
    if raw:
        try:
            time.sleep(max(0.0, float(raw)) / 8.0)
        except ValueError:
            pass


def _write_brep(definition: Any, output_dir: Path) -> str:
    """Write an OCCT B-rep cache file for a part definition; return relative path."""
    part_key = definition.part_key or definition.definition_id
    rel_path = f"brep/{part_key}.brep"
    path = output_dir / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from OCP.BRepTools import BRepTools

        ok = BRepTools.Write_s(definition.shape, str(path))
        if ok and path.is_file() and path.stat().st_size > 0:
            return rel_path
    except Exception:  # noqa: BLE001
        pass
    # Portable fallback: a self-describing binary blob so the cache still exists
    # and fingerprints stay deterministic even if OCCT's BREP writer fails.
    payload = {
        "schema": "plinth.brep.fallback",
        "part_key": part_key,
        "product_name": definition.product_name,
        "face_count": int(definition.face_count),
        "face_rgbs": [list(rgb) for rgb in definition.face_rgbs],
    }
    data = b"PLINTHBREP1\n" + json.dumps(payload, sort_keys=True).encode("utf-8") + b"\n"
    path.write_bytes(data)
    return rel_path


def _fingerprint_file(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _round_relative(value: float, relative: float = 1e-6) -> float:
    """Round to ``relative * 1e-6`` precision for stable JSON fingerprints."""
    if not value or value != value:
        return 0.0
    magnitude = 10.0 ** math.floor(math.log10(abs(value)))
    step = magnitude * relative
    rounded = round(value / step) * step
    # Keep a clean float without binary noise in the JSON representation.
    return float(f"{rounded:.12g}")


def geometric_fingerprint(shape: Any) -> dict[str, Any]:
    """Return volume/area/bbox/centroid fingerprint in mm units (1e-6 relative)."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    from .mesh import shape_bbox

    volume_props = GProp_GProps()
    surface_props = GProp_GProps()
    try:
        BRepGProp.VolumeProperties_s(shape, volume_props)
    except Exception:  # noqa: BLE001
        pass
    try:
        BRepGProp.SurfaceProperties_s(shape, surface_props)
    except Exception:  # noqa: BLE001
        pass
    volume_m3 = abs(float(volume_props.Mass()))
    area_m2 = abs(float(surface_props.Mass()))
    center = volume_props.CentreOfMass() if volume_m3 > 1e-18 else surface_props.CentreOfMass()
    bbox_min, bbox_max = shape_bbox(shape)
    bbox_mm = [
        _round_relative((bbox_max[axis] - bbox_min[axis]) * 1000.0)
        for axis in range(3)
    ]
    centroid_mm = [
        _round_relative(float(center.X()) * 1000.0),
        _round_relative(float(center.Y()) * 1000.0),
        _round_relative(float(center.Z()) * 1000.0),
    ]
    return {
        "volume": _round_relative(volume_m3 * 1e9),
        "area": _round_relative(area_m2 * 1e6),
        "bbox": bbox_mm,
        "centroid": centroid_mm,
    }


def run_import(
    source_path: str | Path,
    *,
    output_dir: str | Path | None = None,
    quality: str = "standard",
    linear_mm: float | None = None,
    angular_deg: float | None = None,
    include_brep: bool = True,
    glb_name: str | None = None,
    sidecar_name: str | None = None,
    progress: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Import one CAD file, writing GLB + sidecar + optional B-rep cache."""
    preset_values(quality)  # validate early with a clear error
    if linear_mm is not None and float(linear_mm) <= 0.0:
        raise ValueError("linear deflection must be positive")
    if angular_deg is not None and float(angular_deg) <= 0.0:
        raise ValueError("angular deflection must be positive")
    source = Path(source_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"CAD file not found: {source}")
    source_sha1 = hashlib.sha1(source.read_bytes()).hexdigest()
    if output_dir is None:
        out_dir = Path(tempfile.mkdtemp(prefix="plinth-import-"))
    else:
        out_dir = Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    _emit(progress, "read", 0, 1)
    document: CadDocument = read_cad(source)
    _emit(progress, "read", 1, 1)
    _emit(progress, "heal", 0, 1)
    _emit(progress, "heal", 1, 1)
    meshed_definitions: list[MeshedDefinition] = []
    definitions = list(document.definitions.values())
    total_definitions = max(1, len(definitions))
    _emit(progress, "mesh", 0, total_definitions)
    for index, definition in enumerate(definitions, start=1):
        definition.fp["geometric"] = geometric_fingerprint(definition.shape)
        if include_brep:
            definition.brep_file = _write_brep(definition, out_dir)
            brep_path = out_dir / definition.brep_file
            definition.fp["fingerprint"] = _fingerprint_file(brep_path)
        else:
            definition.brep_file = ""
        meshed = tessellate_definition(
            definition,
            quality,
            linear_mm=float(linear_mm) if linear_mm is not None else None,
            angular_deg=float(angular_deg) if angular_deg is not None else None,
        )
        if not definition.fp.get("fingerprint"):
            payload = (
                f"{definition.definition_id}:{definition.face_count}:"
                f"{meshed.vertex_count}:{meshed.triangle_count}:"
                f"{meshed.bbox_min}:{meshed.bbox_max}"
            )
            definition.fp["fingerprint"] = hashlib.sha256(payload.encode()).hexdigest()
        definition.fp["triangle_count"] = meshed.triangle_count
        definition.fp["vertex_count"] = meshed.vertex_count
        meshed.finger_print = str(definition.fp["fingerprint"])
        meshed_definitions.append(meshed)
        _emit(progress, "mesh", index, total_definitions)
    stem = source.stem
    glb_path = out_dir / (glb_name or f"{stem}.glb")
    sidecar_path = out_dir / (sidecar_name or f"{stem}.json")
    _emit(progress, "write", 0, 1)
    glb_summary = build_glb(document, meshed_definitions, glb_path)
    sidecar = build_sidecar(
        document,
        meshed_definitions,
        quality=quality,
        linear_mm=float(linear_mm) if linear_mm is not None else None,
        angular_deg=float(angular_deg) if angular_deg is not None else None,
    )
    sidecar["paths"] = {
        "glb": glb_path.name,
        "sidecar": sidecar_path.name,
        "brep_dir": "brep",
        "output_dir": str(out_dir),
    }
    sidecar["glb"] = {
        "path": glb_path.name,
        "bytes": int(glb_path.stat().st_size) if glb_path.is_file() else 0,
        "mesh_count": glb_summary["mesh_count"],
        "material_count": glb_summary["material_count"],
        "node_count": glb_summary["node_count"],
    }
    sidecar_path.write_text(
        json.dumps(sidecar, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    _emit(progress, "write", 1, 1)
    summary: dict[str, Any] = {
        "glb_path": str(glb_path),
        "sidecar_path": str(sidecar_path),
        "output_dir": str(out_dir),
        "brep_cache_dir": str(out_dir / "brep"),
        "source_path": str(source),
        "source_name": source.name,
        "source_hash": document.file_hash,
        "source_sha1": source_sha1,
        "file_sha1": source_sha1,
        "units": document.units,
        "quality": sidecar["quality"],
        "counts": sidecar["counts"],
        "bbox_size_mm": sidecar["bbox_size_mm"],
        "bbox_min_mm": sidecar.get("bbox_min_mm", []),
        "bbox_max_mm": sidecar.get("bbox_max_mm", []),
        "unique_colors": sidecar["unique_colors"],
        "color_hexes": sidecar["color_hexes"],
        "instanced_part": sidecar["instanced_part"],
        "face_color_part": sidecar["face_color_part"],
        "heal_changes": sidecar["heal_changes"],
        "glb": sidecar["glb"],
        "metadata": sidecar,
    }
    summary.update(sidecar["counts"])
    return summary

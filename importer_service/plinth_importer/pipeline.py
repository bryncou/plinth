# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end STEP import pipeline for the Plinth worker (Stage 02)."""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from .gltf import build_glb
from .mesh import MeshedDefinition, tessellate_definition
from .quality import preset_values
from .sidecar import build_sidecar
from .xcaf import CadDocument, read_cad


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
    if output_dir is None:
        out_dir = Path(tempfile.mkdtemp(prefix="plinth-import-"))
    else:
        out_dir = Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    document: CadDocument = read_cad(source)
    meshed_definitions: list[MeshedDefinition] = []
    for definition in document.definitions.values():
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
    stem = source.stem
    glb_path = out_dir / (glb_name or f"{stem}.glb")
    sidecar_path = out_dir / (sidecar_name or f"{stem}.json")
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
    summary: dict[str, Any] = {
        "glb_path": str(glb_path),
        "sidecar_path": str(sidecar_path),
        "output_dir": str(out_dir),
        "brep_cache_dir": str(out_dir / "brep"),
        "source_path": str(source),
        "source_name": source.name,
        "source_hash": document.file_hash,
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

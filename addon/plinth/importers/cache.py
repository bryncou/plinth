# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""B-rep cache location, relative path handling and save migration (Stage 02)."""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import Any

from . import bootstrap


def file_sha1(path: str | Path) -> str:
    try:
        return hashlib.sha1(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def _extension_user_root() -> Path:
    try:
        import bpy

        package = str(__package__ or "")
        candidates = []
        if package.endswith(".importers"):
            candidates.append(package[: -len(".importers")])
        candidates.append(package.rsplit(".", 1)[0])
        for candidate in candidates:
            if not candidate:
                continue
            try:
                value = bpy.utils.extension_path_user(candidate, create=True)
                if value:
                    return Path(str(value))
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return bootstrap.extension_root()


def blend_directory() -> Path | None:
    try:
        import bpy

        filepath = str(bpy.data.filepath or "")
        if filepath:
            return Path(filepath).resolve().parent
    except Exception:  # noqa: BLE001
        pass
    return None


def cache_root() -> Path:
    base = blend_directory()
    if base is not None:
        return base / ".plinth_cache"
    return _extension_user_root() / "cache"


def relative_cache_root() -> str:
    return "//.plinth_cache"


def relative_brep_path(file_sha1_value: str, part_key: str) -> str:
    return f"{relative_cache_root()}/{file_sha1_value}/{part_key}.brep"


def cache_brep_path(file_sha1_value: str, part_key: str) -> Path:
    return cache_root() / file_sha1_value / f"{part_key}.brep"


def resolve_brep_path(path_text: str) -> Path | None:
    if not path_text:
        return None
    try:
        import bpy

        resolved = bpy.path.abspath(path_text)
    except Exception:  # noqa: BLE001
        resolved = path_text
    return Path(resolved).expanduser()


def brep_cache_available(obj: Any) -> bool:
    """Return whether an object's referenced B-rep cache exists; never raises."""
    try:
        if obj is None:
            return False
        path_text = ""
        try:
            group = getattr(obj, "plinth", None)
            if group is not None:
                path_text = str(getattr(group, "brep_cache", "") or "")
        except Exception:  # noqa: BLE001
            path_text = ""
        if not path_text:
            try:
                path_text = str(obj.get("plinth_brep_cache", "") or "")
            except Exception:  # noqa: BLE001
                path_text = ""
        if not path_text:
            return False
        resolved = resolve_brep_path(path_text)
        if resolved is None:
            return False
        return resolved.is_file() and resolved.stat().st_size > 0
    except Exception:  # noqa: BLE001
        return False


def install_brep_for_objects(
    objects: list[Any],
    response: dict[str, Any],
    *,
    source_path: str | Path | None = None,
) -> None:
    """Copy worker B-rep files into the cache location and rewrite metadata."""
    output_dir = Path(str(response.get("output_dir") or ""))
    file_sha = str(
        response.get("file_sha1")
        or response.get("source_sha1")
        or response.get("source_hash")
        or ""
    )
    if not file_sha and source_path is not None:
        file_sha = file_sha1(source_path)
    metadata = response.get("metadata") or {}
    definitions = metadata.get("definitions") or {}
    nodes = metadata.get("nodes") or []
    node_by_key = {
        str(item.get("part_key")): item for item in nodes if item.get("part_key")
    }
    saved = blend_directory() is not None
    for obj in objects:
        try:
            if getattr(obj, "type", "") != "MESH":
                continue
            group = obj.plinth
            part_key = str(group.part_key or obj.get("plinth_part_key") or "")
            if not part_key:
                continue
            definition_id = str(obj.get("plinth_definition_id") or "")
            source_rel = ""
            definition = definitions.get(definition_id) if isinstance(definitions, dict) else None
            if isinstance(definition, dict):
                source_rel = str(definition.get("brep_cache") or "")
            if not source_rel:
                node = node_by_key.get(str(obj.get("plinth_part_key") or part_key))
                if isinstance(node, dict):
                    source_rel = str(node.get("brep_cache") or "")
            if not source_rel:
                source_rel = f"brep/{part_key}.brep"
            source = output_dir / source_rel
            if not source.is_file():
                fallback = output_dir / "brep" / Path(source_rel).name
                if fallback.is_file():
                    source = fallback
            if file_sha:
                target = cache_brep_path(file_sha, part_key)
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.is_file():
                    if target.resolve() != source.resolve():
                        shutil.copy2(source, target)
                stored = (
                    relative_brep_path(file_sha, part_key)
                    if saved
                    else str(target)
                )
            else:
                stored = str(source) if source.is_file() else ""
            group.brep_cache = stored
            try:
                obj["plinth_brep_cache"] = stored
                obj["plinth_brep_sha"] = file_sha
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001
            continue


def migrate_cache_to_saved_blend(base_dir: str | Path | None = None) -> list[str]:
    """Move unsaved-import B-rep caches next to a newly saved .blend; rewrite paths."""
    base = Path(base_dir).expanduser().resolve() if base_dir is not None else blend_directory()
    if base is None:
        return []
    changed: list[str] = []
    try:
        import bpy

        objects = list(bpy.data.objects)
    except Exception:  # noqa: BLE001
        return []
    for obj in objects:
        try:
            group = None
            try:
                getter = getattr(obj, "bl_system_properties_get", None)
                props = getter() if getter is not None else None
                if props is None or props.get("plinth") is not None:
                    group = getattr(obj, "plinth", None)
            except Exception:  # noqa: BLE001
                group = getattr(obj, "plinth", None)
            path_text = ""
            if group is not None:
                path_text = str(getattr(group, "brep_cache", "") or "")
            if not path_text:
                path_text = str(obj.get("plinth_brep_cache", "") or "")
            if not path_text or path_text.startswith("//"):
                continue
            resolved = resolve_brep_path(path_text)
            sha = str(obj.get("plinth_brep_sha", "") or "")
            if not sha and resolved is not None:
                sha = resolved.parent.name
            part_key = ""
            if group is not None:
                part_key = str(getattr(group, "part_key", "") or "")
            if not part_key:
                part_key = str(obj.get("plinth_part_key", "") or obj.name)
            if not sha:
                continue
            relative = relative_brep_path(sha, part_key)
            target = base / ".plinth_cache" / sha / f"{part_key}.brep"
            target.parent.mkdir(parents=True, exist_ok=True)
            if resolved is not None and resolved.is_file():
                if resolved.resolve() != target.resolve():
                    try:
                        shutil.move(str(resolved), str(target))
                    except Exception:  # noqa: BLE001
                        shutil.copy2(resolved, target)
            if group is not None:
                group.brep_cache = relative
            try:
                obj["plinth_brep_cache"] = relative
            except Exception:  # noqa: BLE001
                pass
            changed.append(relative)
        except Exception:  # noqa: BLE001
            continue
    return changed


def relative_cache_path_for(file_sha_value: str, part_key: str, saved: bool | None = None) -> str:
    if saved is None:
        saved = blend_directory() is not None
    if saved:
        return relative_brep_path(file_sha_value, part_key)
    return str(cache_brep_path(file_sha_value, part_key))


__all__ = [
    "blend_directory",
    "brep_cache_available",
    "cache_brep_path",
    "cache_root",
    "file_sha1",
    "install_brep_for_objects",
    "migrate_cache_to_saved_blend",
    "relative_brep_path",
    "relative_cache_path_for",
    "resolve_brep_path",
]


# Keep os imported for tests that monkeypatch path separators.
_ = os


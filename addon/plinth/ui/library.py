# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender asset-system integration for the Stage 04 Library panel.

Blender's asset system is the library: Plinth registers the bundled ``assets/`` folder (which
holds ``finishes.blend``, ``lighting.blend`` and ``blender_assets.cats.txt``) as the
"Plinth Finishes" asset library and a plain "My Finishes" folder in the user's datafiles on
enable, and lists material assets from every asset library the user already has in Blender
(``preferences.filepaths.asset_libraries``) plus the bundled Essentials library. Nothing is
copied or moved.

The registered library is the **folder**, not ``finishes.blend``: Blender only loads
``blender_assets.cats.txt`` from a library directory, so a .blend-file library shows no
catalog tree (Stage 01b Step B item 1).

Asset discovery appends each library's materials into the running session, reads their
``AssetMetaData`` (catalog, description) and stored preview, and removes exactly the
IDs it appended again, so scanning never leaves data in the user's file. Materials are
reused: Plinth Finishes by ``plinth_finish_id``, other Blender material assets by asset
library + asset name (the Python equivalent of Blender's ``APPEND_REUSE`` import method,
which the registered libraries also use for native drag-drop).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import bpy

from ..core import colour as colour_core
from ..core import drops as drops_core
from ..core import finishes as finishes_core
from ..core import library as library_core
from ..core import lighting as lighting_core
from ..core import rules as rules_core
from . import finish_builder

PLINTH_LIBRARY_NAME = "Plinth Finishes"
LIGHTING_LIBRARY_NAME = "Plinth Lighting"
LIGHTING_FILE = "lighting.blend"
LIGHTING_THUMBNAILS = ("thumbnails", "lighting")
MY_FINISHES_LIBRARY_NAME = "My Finishes"
FAVOURITES_LIBRARY_NAME = "Plinth Favourites"
ESSENTIALS_LIBRARY_NAME = "Essentials"
CATALOG_FILE = finishes_core.CATALOG_FILE
IMPORT_METHOD = "APPEND_REUSE"  # .blend libraries: reuse appended IDs by name
DIRECTORY_IMPORT_METHOD = "APPEND"  # plain folders of .blend files (My Finishes, user libraries)

MY_FINISHES_CATALOG_PATH = "My Finishes/Saved"
MY_FINISHES_CATALOG_NAME = "Saved"
MY_FINISHES_CATALOG_UUID = "8f2c5d1a-2b4e-4c6d-9a1b-7c3e5f6a7b8c"

FAVOURITES_FILENAME = "plinth_favourites.json"
RULES_FOLDER = rules_core.PRESET_FOLDER

# Custom properties used to track appended Blender material assets (APPEND_REUSE equivalent).
KEY_ASSET_LIBRARY = "plinth_asset_library"
KEY_ASSET_NAME = "plinth_asset_name"
KEY_VARIANT_OF = "plinth_variant_of"
KEY_UNIQUE_COPY = "plinth_unique_copy"

_ID_COLLECTIONS = (
    "actions",
    "armatures",
    "brushes",
    "cache_files",
    "cameras",
    "collections",
    "curves",
    "fonts",
    "grease_pencils",
    "images",
    "lattices",
    "libraries",
    "lights",
    "lightprobes",
    "linestyles",
    "masks",
    "materials",
    "meshes",
    "movieclips",
    "node_groups",
    "objects",
    "paint_curves",
    "palettes",
    "particles",
    "pointclouds",
    "scenes",
    "sounds",
    "speakers",
    "texts",
    "textures",
    "volumes",
    "worlds",
)


class LibraryError(RuntimeError):
    """Raised when a Finish or material asset cannot be found or appended."""


@dataclass(frozen=True)
class PreviewData:
    """Stored asset preview pixels (RGBA8, top row first)."""

    width: int
    height: int
    rgba: bytes = b""

    @property
    def valid(self) -> bool:
        return self.width > 0 and self.height > 0 and len(self.rgba) == self.width * self.height * 4


@dataclass
class LibraryIndex:
    """The scanned asset index: assets, previews, sources and scan warnings."""

    assets: list[library_core.LibraryAsset] = field(default_factory=list)
    previews: dict[str, PreviewData] = field(default_factory=dict)
    sources: list[library_core.LibrarySource] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0


_ADDED_LIBRARIES: list[tuple[str, str]] = []
_INDEX: LibraryIndex | None = None
_FAVOURITES: set[str] | None = None


# ---------------------------------------------------------------------------
# User folders


def _user_dir(kind: str, path: str) -> Path:
    try:
        resolved = bpy.utils.user_resource(kind, path=path, create=True)
        return Path(resolved)
    except Exception:  # noqa: BLE001 - never break enable on a read-only config dir
        return Path(bpy.utils.user_resource(kind) or ".") / path


def my_finishes_dir() -> Path:
    """Return the plain folder of ``.blend`` files that is the My Finishes asset library."""
    folder = _user_dir("DATAFILES", "plinth/My Finishes")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def config_dir() -> Path:
    folder = _user_dir("CONFIG", "plinth")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def rules_config_dir() -> Path:
    """Return the user config folder Finish Rule presets are stored in."""
    folder = _user_dir("CONFIG", "plinth/finish_rules")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def favourites_dir() -> Path:
    """Return the plain folder of ``.blend`` files that is the Plinth Favourites library."""
    target = _user_dir("DATAFILES", "plinth/Favourites")
    target.mkdir(parents=True, exist_ok=True)
    return target


def favourites_path() -> Path:
    return config_dir() / FAVOURITES_FILENAME


def plinth_library_dir() -> Path:
    """Return the bundled ``assets/`` folder registered as the Plinth asset library."""
    return finish_builder.assets_dir()


def finishes_library_file() -> Path:
    return finish_builder.finishes_library_path()


def lighting_library_file() -> Path:
    """Return the bundled Stage 05 lighting library (the six preset collection assets)."""
    return finish_builder.assets_dir() / LIGHTING_FILE


def lighting_thumbnail_path(preset_id: str) -> Path:
    return finish_builder.assets_dir().joinpath(*LIGHTING_THUMBNAILS) / f"{preset_id}.png"


def essentials_dir() -> Path:
    """Return Blender's bundled Essentials asset library folder."""
    try:
        return Path(bpy.utils.system_resource("DATAFILES", path="assets") or "")
    except Exception:  # noqa: BLE001
        return Path("")


# ---------------------------------------------------------------------------
# Asset library registration


def _preferences_libraries():
    try:
        return bpy.context.preferences.filepaths.asset_libraries
    except Exception:  # noqa: BLE001
        return None


def _set_import_method(entry, path: str) -> None:
    """Use Append (Reuse Data) for .blend libraries where Blender allows it, else Append."""
    preferred = IMPORT_METHOD if str(path).lower().endswith(".blend") else DIRECTORY_IMPORT_METHOD
    for candidate in (preferred, DIRECTORY_IMPORT_METHOD):
        try:
            entry.import_method = candidate
            return
        except Exception:  # noqa: BLE001 - Blender rejects APPEND_REUSE in some states
            continue


def register_asset_libraries() -> list[str]:
    """Register Plinth's libraries and the user's own two as asset libraries (idempotent).

    Only libraries Plinth itself adds (or a My Finishes entry that already points at
    Plinth's own folder) are remembered for removal on disable. An existing library with
    the same name is never duplicated; a stale Plinth Finishes path is re-created.
    """
    global _ADDED_LIBRARIES
    libraries = _preferences_libraries()
    if libraries is None:
        return []
    my_dir = my_finishes_dir()
    plinth_path = str(plinth_library_dir())
    added: list[str] = []
    entries = [
        (PLINTH_LIBRARY_NAME, plinth_path),
        (MY_FINISHES_LIBRARY_NAME, str(my_dir)),
        (FAVOURITES_LIBRARY_NAME, str(favourites_dir())),
    ]
    for name, path in entries:
        is_file = path.lower().endswith(".blend")
        existing = next((item for item in libraries if item.name == name), None)
        if existing is not None:
            try:
                current = str(existing.path or "")
            except Exception:  # noqa: BLE001
                current = ""
            if name == PLINTH_LIBRARY_NAME:
                if current != path:
                    # Blender's path setter turns a .blend path into its folder: re-create instead.
                    try:
                        libraries.remove(existing)
                    except Exception:  # noqa: BLE001
                        pass
                    existing = None
            elif current != path:
                # A My Finishes entry pointing somewhere else is the user's own: leave it.
                continue
            if existing is not None:
                if not is_file:
                    try:
                        existing.path = path
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    existing.enabled = True
                except Exception:  # noqa: BLE001
                    pass
                _set_import_method(existing, path)
                if (name, path) not in _ADDED_LIBRARIES:
                    _ADDED_LIBRARIES.append((name, path))
                continue
        try:
            entry = libraries.new(name=name, directory=path)
        except Exception:  # noqa: BLE001
            continue
        try:
            entry.enabled = True
        except Exception:  # noqa: BLE001
            pass
        _set_import_method(entry, path)
        _ADDED_LIBRARIES.append((name, path))
        added.append(name)
    return added


def unregister_asset_libraries() -> list[str]:
    """Remove the asset libraries Plinth added on enable; user libraries are untouched."""
    global _ADDED_LIBRARIES
    libraries = _preferences_libraries()
    removed: list[str] = []
    if libraries is not None:
        for name, path in reversed(_ADDED_LIBRARIES):
            for entry in list(libraries):
                if entry.name == name and entry.path == path:
                    try:
                        libraries.remove(entry)
                        removed.append(name)
                    except Exception:  # noqa: BLE001
                        pass
    _ADDED_LIBRARIES = []
    return removed


def registered_library_names() -> list[str]:
    return [name for name, _path in _ADDED_LIBRARIES]


def asset_library_sources() -> list[library_core.LibrarySource]:
    """Return every asset library the Finishes tab lists, in display order."""
    sources: list[library_core.LibrarySource] = []
    seen_names: set[str] = set()
    seen_paths: set[str] = set()
    plinth_file = finishes_library_file()
    sources.append(
        library_core.LibrarySource(
            name=PLINTH_LIBRARY_NAME,
            path=str(plinth_file),
            kind="file",
            owned=True,
        )
    )
    seen_names.add(PLINTH_LIBRARY_NAME)
    seen_paths.add(str(plinth_file))
    my_dir = my_finishes_dir()
    sources.append(
        library_core.LibrarySource(
            name=MY_FINISHES_LIBRARY_NAME, path=str(my_dir), kind="directory", owned=True
        )
    )
    seen_names.add(MY_FINISHES_LIBRARY_NAME)
    seen_paths.add(str(my_dir))
    libraries = _preferences_libraries()
    if libraries is not None:
        for entry in libraries:
            name = str(entry.name or "")
            path = str(entry.path or "")
            if not name or name in seen_names or path in seen_paths:
                continue
            try:
                if not bool(entry.enabled):
                    continue
            except Exception:  # noqa: BLE001
                pass
            kind = "file" if path.lower().endswith(".blend") else "directory"
            sources.append(library_core.LibrarySource(name=name, path=path, kind=kind))
            seen_names.add(name)
            seen_paths.add(path)
    essentials = essentials_dir()
    if str(essentials) not in ("", ".") and ESSENTIALS_LIBRARY_NAME not in seen_names:
        sources.append(
            library_core.LibrarySource(
                name=ESSENTIALS_LIBRARY_NAME,
                path=str(essentials),
                kind="directory",
                builtin=True,
            )
        )
    return sources


def read_catalogs(library_path: str | Path) -> dict[str, str]:
    """Read ``blender_assets.cats.txt`` next to a library; returns ``uuid -> catalog path``."""
    path = Path(library_path)
    folder = path.parent if path.suffix.lower() == ".blend" else path
    catalog_file = folder / CATALOG_FILE
    if not catalog_file.is_file():
        return {}
    catalogs: dict[str, str] = {}
    try:
        text = catalog_file.read_text(encoding="utf-8")
    except OSError:
        return catalogs
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.upper().startswith("VERSION"):
            continue
        parts = line.split(":")
        if len(parts) < 2:
            continue
        catalog_id = parts[0].strip()
        catalog_path = parts[1].strip()
        if catalog_id and catalog_path:
            catalogs[catalog_id] = catalog_path
    return catalogs


# ---------------------------------------------------------------------------
# Scanning asset libraries (read metadata + previews, then remove what we appended)


def _blend_files(source: library_core.LibrarySource) -> list[Path]:
    """The files of a library that hold finishes."""
    path = Path(source.path)
    if path == favourites_dir():
        return []  # copies of what the other libraries hold
    if path == plinth_library_dir():
        return [finishes_library_file()]  # the others are colours, models and worlds
    if source.kind == "file" or path.suffix.lower() == ".blend":
        return [path] if path.is_file() else []
    if not path.is_dir():
        return []
    return sorted(item for item in path.glob("*.blend") if item.is_file())


def _id_snapshot() -> dict[str, set[Any]]:
    snapshot: dict[str, set[Any]] = {}
    for name in _ID_COLLECTIONS:
        collection = getattr(bpy.data, name, None)
        if collection is None:
            continue
        try:
            snapshot[name] = set(collection)
        except Exception:  # noqa: BLE001
            snapshot[name] = set()
    return snapshot


def _remove_appended(before: dict[str, set[Any]]) -> None:
    """Remove every ID appended since ``before``, children before parents."""
    order = (
        "materials",
        "node_groups",
        "textures",
        "images",
        "meshes",
        "curves",
        "materials",
        "brushes",
        "palettes",
        "collections",
        "objects",
        "worlds",
        "lights",
        "cameras",
        "libraries",
    )
    done: set[str] = set()
    for name in order:
        if name in done:
            continue
        done.add(name)
        collection = getattr(bpy.data, name, None)
        if collection is None:
            continue
        previous = before.get(name, set())
        for block in list(collection):
            if block in previous:
                continue
            try:
                users = int(getattr(block, "users", 0) or 0)
            except Exception:  # noqa: BLE001
                users = 0
            if name == "materials" or users == 0:
                try:
                    collection.remove(block)
                except Exception:  # noqa: BLE001
                    pass
    # Any other collection that gained unreferenced IDs (actions, fonts, ...).
    for name, previous in before.items():
        if name in done:
            continue
        collection = getattr(bpy.data, name, None)
        if collection is None:
            continue
        for block in list(collection):
            if block in previous:
                continue
            try:
                if int(getattr(block, "users", 0) or 0) == 0:
                    collection.remove(block)
            except Exception:  # noqa: BLE001
                pass


def _preview_bytes(material) -> PreviewData:
    """Decode a material's stored preview into RGBA8 bytes (top row first)."""
    try:
        preview = material.preview
    except Exception:  # noqa: BLE001
        preview = None
    if preview is None:
        return PreviewData(0, 0, b"")
    try:
        width, height = (int(value) for value in preview.image_size)
    except Exception:  # noqa: BLE001
        return PreviewData(0, 0, b"")
    if width <= 0 or height <= 0:
        return PreviewData(0, 0, b"")
    try:
        import numpy as np

        packed = np.asarray(preview.image_pixels, dtype=np.int32)
        rgba = packed.view(np.uint8).reshape(-1, 4)
        expected = width * height
        if rgba.shape[0] < expected:
            return PreviewData(0, 0, b"")
        data = rgba[:expected].tobytes()
        return PreviewData(width, height, data)
    except Exception:  # noqa: BLE001
        return PreviewData(0, 0, b"")


def material_swatch_hex(material) -> str:
    """Return a display hex swatch for a material (finish colour, else Principled Base Color)."""
    if material is None:
        return ""
    node = finish_builder.finish_group_node(material)
    if node is not None:
        for socket_name in ("Colour", "Base colour", "Tint"):
            socket = node.inputs.get(socket_name)
            if socket is not None and hasattr(socket, "default_value"):
                try:
                    if socket.type == "RGBA":
                        return colour_core.linear_rgba_to_hex(tuple(socket.default_value))
                except Exception:  # noqa: BLE001
                    continue
    tree = getattr(material, "node_tree", None)
    if tree is not None:
        for node in tree.nodes:
            if node.type != "BSDF_PRINCIPLED":
                continue
            socket = node.inputs.get("Base Color")
            if socket is not None and not socket.is_linked:
                try:
                    return colour_core.linear_rgba_to_hex(tuple(socket.default_value))
                except Exception:  # noqa: BLE001
                    break
            break
    return ""


def _scan_blend(
    blend: Path,
    source: library_core.LibrarySource,
    catalogs: dict[str, str],
) -> tuple[list[library_core.LibraryAsset], dict[str, PreviewData]]:
    """Append one .blend's materials to read asset metadata, then remove them again."""
    before = _id_snapshot()
    assets: list[library_core.LibraryAsset] = []
    previews: dict[str, PreviewData] = {}
    try:
        with bpy.data.libraries.load(str(blend), link=False) as (data_from, data_to):
            requested = [str(name) for name in data_from.materials]
            data_to.materials = list(requested)
        added = [material for material in bpy.data.materials if material not in before["materials"]]
        # Appended materials keep the library's own order, not the requested order: match by name.
        by_stem: dict[str, Any] = {}
        for material in added:
            stem = re.sub(r"\.\d{3}$", "", str(material.name))
            by_stem.setdefault(stem, material)
            by_stem.setdefault(str(material.name), material)
        pairs = [(name, by_stem[name]) for name in requested if name in by_stem]
        for asset_name, material in pairs:
            try:
                data = material.asset_data
            except Exception:  # noqa: BLE001
                data = None
            if data is None:
                continue
            catalog_id = str(getattr(data, "catalog_id", "") or "")
            finish_id = ""
            description = ""
            category = ""
            try:
                finish_id = str(material.get(finishes_core.KEY_FINISH_ID, "") or "")
                category = str(material.get(finishes_core.KEY_CATEGORY, "") or "")
                description = str(getattr(data, "description", "") or "")
            except Exception:  # noqa: BLE001
                pass
            swatch = material_swatch_hex(material)
            preview = _preview_bytes(material)
            asset = library_core.LibraryAsset(
                library=source.name,
                name=str(asset_name),
                kind=library_core.KIND_PLINTH if finish_id else library_core.KIND_ASSET,
                finish_id=finish_id,
                catalog=catalogs.get(catalog_id, ""),
                catalog_id=catalog_id,
                path=str(blend),
                description=description,
                category=category,
                swatch=swatch,
            )
            assets.append(asset)
            if preview.valid:
                previews[asset.key] = preview
    finally:
        _remove_appended(before)
        finish_builder._drop_empty_libraries()
    return assets, previews


def _image_preview(path: Path) -> PreviewData:
    """Decode a PNG thumbnail into RGBA8 preview bytes (top row first)."""
    if not path.is_file():
        return PreviewData(0, 0, b"")
    image = None
    try:
        import numpy as np

        image = bpy.data.images.load(str(path), check_existing=False)
        width, height = (int(value) for value in image.size)
        if width <= 0 or height <= 0:
            return PreviewData(0, 0, b"")
        # Read the thumbnail's display-referred bytes, not a linearised copy.
        try:
            image.colorspace_settings.name = "Non-Color"
        except Exception:  # noqa: BLE001
            pass
        flat = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(flat)
        rows = flat.reshape(height, width, 4)[::-1]
        rgba = np.clip(np.rint(rows * 255.0), 0, 255).astype(np.uint8).tobytes()
        return PreviewData(width, height, rgba)
    except Exception:  # noqa: BLE001 - a missing thumbnail falls back to the swatch
        return PreviewData(0, 0, b"")
    finally:
        if image is not None:
            try:
                bpy.data.images.remove(image)
            except Exception:  # noqa: BLE001
                pass


def lighting_preset_assets() -> list[library_core.LibraryAsset]:
    """Return the six studio preset collection assets for the Library → Lighting tab."""
    blend = lighting_library_file()
    assets: list[library_core.LibraryAsset] = []
    for preset in lighting_core.PRESETS:
        try:
            swatch = colour_core.linear_rgba_to_hex((*preset.camera_backdrop_colour, 1.0))
        except Exception:  # noqa: BLE001
            swatch = ""
        assets.append(
            library_core.LibraryAsset(
                library=LIGHTING_LIBRARY_NAME,
                name=preset.name,
                kind=library_core.KIND_PRESET,
                preset_id=preset.id,
                catalog=lighting_core.catalog_path(preset.category),
                catalog_id=lighting_core.catalog_uuid(preset.category),
                path=str(blend),
                description=preset.description,
                category=preset.category,
                swatch=swatch,
            )
        )
    return assets


def lighting_preset_previews(
    assets: list[library_core.LibraryAsset] | None = None,
) -> dict[str, PreviewData]:
    """Load the preset thumbnails from ``assets/thumbnails/lighting/`` as previews."""
    previews: dict[str, PreviewData] = {}
    for asset in assets if assets is not None else lighting_preset_assets():
        if not asset.preset_id:
            continue
        preview = _image_preview(lighting_thumbnail_path(asset.preset_id))
        if preview.valid:
            previews[asset.key] = preview
    return previews


def scan_sources(
    sources: list[library_core.LibrarySource] | None = None,
) -> LibraryIndex:
    """Scan every asset library and build a fresh :class:`LibraryIndex`."""
    import time

    started = time.perf_counter()
    source_list = list(sources) if sources is not None else asset_library_sources()
    index = LibraryIndex(sources=source_list)
    for source in source_list:
        catalogs = read_catalogs(source.path)
        for blend in _blend_files(source):
            try:
                assets, previews = _scan_blend(blend, source, catalogs)
            except Exception as exc:  # noqa: BLE001 - a broken library must not break the panel
                index.warnings.append(f"Asset library {source.name}: {blend.name}: {exc}")
                continue
            index.assets.extend(assets)
            index.previews.update(previews)
    # Stage 05 Lighting tab: the six preset collection assets in lighting.blend, with
    # their thumbnails from assets/thumbnails/lighting/.
    try:
        lighting_assets = lighting_preset_assets()
        index.assets.extend(lighting_assets)
        index.previews.update(lighting_preset_previews(lighting_assets))
        if not lighting_library_file().is_file():
            index.warnings.append(
                f"Asset library {LIGHTING_LIBRARY_NAME}: {LIGHTING_FILE} is missing"
            )
    except Exception as exc:  # noqa: BLE001 - the Lighting tab must not break the panel
        index.warnings.append(f"Asset library {LIGHTING_LIBRARY_NAME}: {exc}")
    index.elapsed_ms = (time.perf_counter() - started) * 1000.0
    return index


def get_index(force: bool = False) -> LibraryIndex:
    """Return the cached Library index, scanning asset libraries again when ``force``."""
    global _INDEX
    if _INDEX is None or force:
        _INDEX = scan_sources()
    return _INDEX


def invalidate_index() -> None:
    global _INDEX
    _INDEX = None


def index_assets() -> list[library_core.LibraryAsset]:
    return list(get_index().assets)


def available_asset_pairs() -> set[tuple[str, str]]:
    return {(asset.library, asset.name) for asset in get_index().assets}


# ---------------------------------------------------------------------------
# Materials: reuse by plinth_finish_id / asset library + name


def _name_has_suffix(name: str) -> bool:
    return bool(re.search(r"\.\d{3}$", str(name or "")))


def find_material_by_finish_id(finish_id: str):
    """Return the existing material with ``plinth_finish_id == finish_id``, else ``None``.

    A part's own copy (another colour, or "New copy") is not the finish from the Library.
    """
    if not finish_id:
        return None
    matches = []
    for material in bpy.data.materials:
        try:
            if material.get(KEY_UNIQUE_COPY, False):
                continue
            if str(material.get(finishes_core.KEY_FINISH_ID, "") or "") == finish_id:
                matches.append(material)
        except Exception:  # noqa: BLE001
            continue
    if not matches:
        return None
    matches.sort(key=lambda item: (_name_has_suffix(item.name), item.name))
    return matches[0]


def find_material_by_asset(library: str, asset_name: str):
    """Return the material already appended for a Blender material asset, else ``None``."""
    if not library or not asset_name:
        return None
    for material in bpy.data.materials:
        try:
            if (
                str(material.get(KEY_ASSET_LIBRARY, "") or "") == library
                and str(material.get(KEY_ASSET_NAME, "") or "") == asset_name
            ):
                return material
        except Exception:  # noqa: BLE001
            continue
    return None


def _append_material(blend: Path, asset_name: str):
    """Append one material by name from ``blend``; returns the new material or ``None``."""
    if not Path(blend).is_file():
        return None
    before = set(bpy.data.materials)
    try:
        with bpy.data.libraries.load(str(blend), link=False) as (data_from, data_to):
            available = [str(name) for name in data_from.materials]
            if asset_name not in available:
                return None
            data_to.materials = [asset_name]
    except Exception:  # noqa: BLE001
        return None
    finally:
        finish_builder._drop_empty_libraries()
    added = [material for material in bpy.data.materials if material not in before]
    if not added:
        return None
    return added[0]


def find_library_asset(
    *,
    finish_id: str = "",
    library: str = "",
    asset_name: str = "",
) -> library_core.LibraryAsset | None:
    """Find an asset in the index by finish id or by library + material name."""
    assets = get_index().assets
    if finish_id:
        matches = [asset for asset in assets if asset.finish_id == finish_id]
        if matches:
            matches.sort(
                key=lambda item: (
                    0 if item.library == PLINTH_LIBRARY_NAME else 1,
                    library_core.library_rank(item.library),
                    item.name.lower(),
                )
            )
            return matches[0]
        spec = finishes_core.library_spec(finish_id)
        if spec is not None:
            return library_core.LibraryAsset(
                library=PLINTH_LIBRARY_NAME,
                name=spec.name,
                kind=library_core.KIND_PLINTH,
                finish_id=spec.id,
                catalog=finishes_core.catalog_path(spec.category),
                catalog_id=finishes_core.catalog_uuid(spec.category),
                path=str(finishes_library_file()),
                category=spec.category,
            )
        return None
    for asset in assets:
        if asset.library == library and asset.name == asset_name:
            return asset
    return None


def ensure_finish_material(finish_id: str):
    """Return the material for a Plinth Finish id, appending it once and reusing it after."""
    finish_id = str(finish_id or "")
    if not finish_id:
        raise LibraryError("no finish id given")
    existing = find_material_by_finish_id(finish_id)
    if existing is not None:
        return existing
    asset = find_library_asset(finish_id=finish_id)
    if asset is None:
        raise LibraryError(f"Finish {finish_id!r} is not in the Library")
    material = _append_material(Path(asset.path), asset.name)
    if material is None:
        raise LibraryError(
            f"Finish {finish_id!r} ({asset.name}) could not be appended from {asset.path}"
        )
    if not str(material.get(finishes_core.KEY_FINISH_ID, "") or ""):
        material[finishes_core.KEY_FINISH_ID] = finish_id
    return material


def ensure_asset_material(library: str, asset_name: str):
    """Return a Blender material asset, reusing the appended copy (library + asset name)."""
    library = str(library or "")
    asset_name = str(asset_name or "")
    if not library or not asset_name:
        raise LibraryError("material asset needs a library and an asset name")
    existing = find_material_by_asset(library, asset_name)
    if existing is not None:
        return existing
    asset = find_library_asset(library=library, asset_name=asset_name)
    if asset is None:
        raise LibraryError(f"Material asset {library}/{asset_name} is not in the Library")
    material = _append_material(Path(asset.path), asset_name)
    if material is None:
        raise LibraryError(
            f"Material asset {library}/{asset_name} could not be appended from {asset.path}"
        )
    material[KEY_ASSET_LIBRARY] = library
    material[KEY_ASSET_NAME] = asset_name
    return material


def ensure_source_material(source: drops_core.DropSource):
    """Resolve a drop source to a material: finish id, material asset or plain material."""
    if source.finish_id:
        return ensure_finish_material(source.finish_id)
    if source.asset_library and source.asset_name:
        return ensure_asset_material(source.asset_library, source.asset_name)
    if source.material_name:
        material = bpy.data.materials.get(source.material_name)
        if material is not None:
            return material
        raise LibraryError(f"Material {source.material_name!r} is no longer in this file")
    raise LibraryError("nothing to drop: no finish, asset or material")


def material_identity(material) -> str:
    """Return the identity key of a material used for linked-drop comparisons."""
    if material is None:
        return ""
    try:
        if material.get(KEY_UNIQUE_COPY, False):
            return drops_core.material_ref_key(str(material.name))
        finish_id = str(material.get(finishes_core.KEY_FINISH_ID, "") or "")
        if finish_id:
            return drops_core.finish_key(finish_id)
        library = str(material.get(KEY_ASSET_LIBRARY, "") or "")
        asset_name = str(material.get(KEY_ASSET_NAME, "") or "")
        if library and asset_name:
            return drops_core.asset_key(library, asset_name)
    except Exception:  # noqa: BLE001
        pass
    return drops_core.material_ref_key(str(material.name))


def material_finish_name(material) -> str:
    """Return the user-facing name of a material (Finish name, else material name)."""
    if material is None:
        return ""
    try:
        name = str(material.get(finishes_core.KEY_FINISH_NAME, "") or "")
        if name:
            return name
    except Exception:  # noqa: BLE001
        pass
    return str(material.name)


def source_from_material(material) -> drops_core.DropSource:
    """Build the drop/clipboard source for a material (finish, asset or plain material)."""
    if material is None:
        return drops_core.DropSource()
    label = material_finish_name(material)
    try:
        if material.get(KEY_UNIQUE_COPY, False):
            return drops_core.DropSource(material_name=str(material.name), label=label)
    except Exception:  # noqa: BLE001
        pass
    try:
        finish_id = str(material.get(finishes_core.KEY_FINISH_ID, "") or "")
        library = str(material.get(KEY_ASSET_LIBRARY, "") or "")
        asset_name = str(material.get(KEY_ASSET_NAME, "") or "")
    except Exception:  # noqa: BLE001
        finish_id = library = asset_name = ""
    if finish_id:
        return drops_core.DropSource(finish_id=finish_id, label=label)
    if library and asset_name:
        return drops_core.DropSource(asset_library=library, asset_name=asset_name, label=label)
    return drops_core.DropSource(material_name=str(material.name), label=label)


def known_finish_ids() -> set[str]:
    """Every Finish id a rule target may name: library, My Finishes and current materials."""
    ids = set(finishes_core.FINISH_LIBRARY_BY_ID)
    for material in bpy.data.materials:
        try:
            finish_id = str(material.get(finishes_core.KEY_FINISH_ID, "") or "")
        except Exception:  # noqa: BLE001
            finish_id = ""
        if finish_id:
            ids.add(finish_id)
    for asset in get_index().assets:
        if asset.finish_id:
            ids.add(asset.finish_id)
    return ids


# ---------------------------------------------------------------------------
# Favourites


def favourites() -> set[str]:
    global _FAVOURITES
    if _FAVOURITES is None:
        _FAVOURITES = library_core.load_favourites(favourites_path())
    return set(_FAVOURITES)


def toggle_favourite(asset_key: str) -> set[str]:
    key = str(asset_key)
    return set_favourite(key, key not in favourites())


def set_favourite(asset_key: str, value: bool) -> set[str]:
    global _FAVOURITES
    current = favourites()
    if value:
        current.add(str(asset_key))
    else:
        current.discard(str(asset_key))
    library_core.save_favourites(favourites_path(), current)
    _FAVOURITES = current
    return set(current)


def reload_favourites() -> set[str]:
    global _FAVOURITES
    _FAVOURITES = None
    return favourites()


# ---------------------------------------------------------------------------
# Save to My Finishes (mark as asset, preview, writes a .blend into the library folder)


def _swatch_preview_pixels(hex_colour: str, size: int = 64) -> list[float]:
    """Return ``size*size`` RGBA floats: a soft vertical shade of ``hex_colour``."""
    try:
        r, g, b, _a = colour_core.hex_to_linear_rgba(hex_colour)
    except ValueError:
        r, g, b = colour_core.NEUTRAL_SRGB

    # Stored previews are display-referred bytes; convert linear back to sRGB.
    def to_srgb(value: float) -> float:
        return colour_core.linear_to_srgb(max(0.0, min(1.0, value)))

    sr, sg, sb = to_srgb(r), to_srgb(g), to_srgb(b)
    rows: list[float] = []
    for y in range(size):
        t = y / max(1, size - 1)
        shade = 1.18 - 0.36 * t  # lighter at the top, darker at the bottom
        red = max(0.0, min(1.0, sr * shade))
        green = max(0.0, min(1.0, sg * shade))
        blue = max(0.0, min(1.0, sb * shade))
        rows.extend([red, green, blue, 1.0] * size)
    return rows


def ensure_asset_preview(material, size: int = 64) -> tuple[int, int]:
    """Give ``material`` a stored preview: keep its own, else a colour swatch preview."""
    existing = _preview_bytes(material)
    if existing.valid:
        return existing.width, existing.height
    try:
        preview = material.preview_ensure()
    except Exception:  # noqa: BLE001
        return 0, 0
    if preview is None:
        return 0, 0
    try:
        preview.image_size = (size, size)
        preview.image_pixels_float = _swatch_preview_pixels(material_swatch_hex(material), size)
    except Exception:  # noqa: BLE001
        return 0, 0
    return size, size


def ensure_catalog_file(folder: Path) -> Path | None:
    """Make sure ``blender_assets.cats.txt`` in ``folder`` lists the My Finishes catalog."""
    catalog_file = folder / CATALOG_FILE
    entry = f"{MY_FINISHES_CATALOG_UUID}:{MY_FINISHES_CATALOG_PATH}:{MY_FINISHES_CATALOG_NAME}"
    if catalog_file.is_file():
        try:
            text = catalog_file.read_text(encoding="utf-8")
        except OSError:
            return None
        if MY_FINISHES_CATALOG_UUID in text:
            return catalog_file
        if text and not text.endswith("\n"):
            text += "\n"
        try:
            catalog_file.write_text(text + entry + "\n", encoding="utf-8")
        except OSError:
            return None
        return catalog_file
    lines = [
        "# This is an Asset Catalog Definition file for Blender.",
        "#",
        "# Empty lines and lines starting with `#` will be ignored.",
        "# The first non-ignored line should be the version indicator.",
        '# Other lines are of the format "UUID:CATALOG_NAME:CATALOG_SIMPLE_NAME"',
        "",
        "VERSION 1",
        "",
        entry,
        "",
    ]
    try:
        catalog_file.write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        return None
    return catalog_file


def save_material_to_my_finishes(material, name: str = "") -> dict[str, Any]:
    """Mark ``material`` as an asset with a preview and save it into My Finishes.

    The material (with its node groups and packed images) is written to its own ``.blend``
    in the My Finishes folder with asset metadata: the ``Saved`` catalog, a description and
    a stored preview. The Blender Library panel lists it on the next refresh or restart.
    """
    if material is None:
        raise LibraryError("No material to save to My Finishes")
    base = str(name or "").strip() or material_finish_name(material) or str(material.name)
    base = re.sub(r"\.\d{3}$", "", base).strip() or "Finish"
    folder = my_finishes_dir()
    target = folder / f"{rules_core.preset_filename(base)}.blend"
    if material.asset_data is None:
        material.asset_mark()
    data = material.asset_data
    try:
        data.catalog_id = MY_FINISHES_CATALOG_UUID
        if not str(data.description or ""):
            data.description = f"Plinth Finish saved to My Finishes: {base}"
    except Exception:  # noqa: BLE001
        pass
    preview_size = ensure_asset_preview(material)
    catalog_file = ensure_catalog_file(folder)
    if target.exists():
        try:
            target.unlink()
        except OSError as exc:
            raise LibraryError(f"Could not replace {target.name}: {exc}") from exc
    try:
        # Blender 5.2 returns None on success; the written file is the evidence.
        bpy.data.libraries.write(
            filepath=str(target), datablocks={material}, path_remap="NONE", fake_user=True
        )
    except Exception as exc:  # noqa: BLE001
        raise LibraryError(f"Could not save {base} to My Finishes: {exc}") from exc
    if not target.is_file() or target.stat().st_size == 0:
        raise LibraryError(f"Could not save {base} to My Finishes: Blender wrote no file")
    invalidate_index()
    return {
        "name": base,
        "path": str(target),
        "folder": str(folder),
        "library": MY_FINISHES_LIBRARY_NAME,
        "catalog": MY_FINISHES_CATALOG_PATH,
        "catalog_uuid": MY_FINISHES_CATALOG_UUID,
        "catalog_file": str(catalog_file) if catalog_file else "",
        "preview_size": preview_size,
        "material": str(material.name),
    }


def my_finishes_files() -> list[Path]:
    """Every .blend saved into My Finishes."""
    folder = my_finishes_dir()
    return sorted(item for item in folder.glob("*.blend") if item.is_file())


# ---------------------------------------------------------------------------
# Panel state (search, size, catalog, favourites filter, selection, drag)


@dataclass
class PanelState:
    """Transient UI state of the Stage 04 Library panel (not stored in the .blend)."""

    tab: str = library_core.TAB_FINISHES
    search: str = ""
    size: float = 0.5
    catalog: str = ""
    favourites_only: bool = False
    flat: bool = False
    selected_key: str = ""
    drag_key: str = ""
    toast: str = ""
    toast_until: float = 0.0
    tree_hidden: set[str] = field(default_factory=set)
    tree_isolated: str = ""
    last_search_ms: float = 0.0
    search_focus: bool = False
    grid_scroll: float = 0.0
    tree_scroll: float = 0.0
    size_drag: bool = False


_STATE = PanelState()


def state() -> PanelState:
    return _STATE


def reset_state() -> None:
    global _STATE
    _STATE = PanelState()


def show_toast(text: str, seconds: float = 2.0) -> None:
    import time

    _STATE.toast = str(text or "")
    _STATE.toast_until = time.monotonic() + float(seconds)


def say(text: str) -> None:
    """Tell the user something in Blender's status bar, also from inside a handler."""
    show_toast(text)
    if bpy.app.background:
        return

    def report() -> None:
        bpy.ops.plinth.library_message("INVOKE_DEFAULT", text=text)

    bpy.app.timers.register(report, first_interval=0.0)


class PLINTH_OT_library_message(bpy.types.Operator):
    """Show a message from the Library in the status bar."""

    bl_idname = "plinth.library_message"
    bl_label = "Library Message"
    bl_options = {"INTERNAL"}

    text: bpy.props.StringProperty()  # type: ignore[valid-type]

    def execute(self, _context: Any):
        self.report({"INFO"}, self.text)
        return {"FINISHED"}


def active_toast() -> str:
    import time

    if _STATE.toast and time.monotonic() <= _STATE.toast_until:
        return _STATE.toast
    return ""


def thumbnail_px(size: float | None = None) -> int:
    """Thumbnail edge in pixels for the 0..1 size slider (48..160 px)."""
    value = _STATE.size if size is None else float(size)
    value = max(0.0, min(1.0, value))
    return int(round(48 + value * 112))


def split_catalog_key(key: str) -> tuple[str, str]:
    """Split a catalog folder key (``Library::catalog``) into ``(library, catalog)``."""
    text = str(key or "")
    if "::" in text:
        library, catalog = text.split("::", 1)
        return library, catalog
    return "", text


def visible_assets() -> list[library_core.LibraryAsset]:
    """Assets shown for the panel's current tab, catalog, favourites filter and search."""
    tab_list = library_core.tab_assets(_STATE.tab, get_index().assets)
    library, catalog = split_catalog_key(_STATE.catalog)
    results, elapsed_ms = library_core.timed_search(
        tab_list,
        _STATE.search,
        favourites=favourites(),
        favourites_only=_STATE.favourites_only,
        library=library,
        catalog=catalog,
    )
    _STATE.last_search_ms = elapsed_ms
    return results


def folders_for_tab() -> list[library_core.CatalogFolder]:
    """Catalog folders (with counts) for the current tab and favourites filter."""
    assets = library_core.tab_assets(_STATE.tab, get_index().assets)
    assets = library_core.filter_assets(
        assets, favourites=favourites(), favourites_only=_STATE.favourites_only
    )
    return library_core.catalog_tree(assets)


def asset_by_key(key: str) -> library_core.LibraryAsset | None:
    for asset in get_index().assets:
        if asset.key == key:
            return asset
    return None


def selected_asset() -> library_core.LibraryAsset | None:
    if not _STATE.selected_key:
        return None
    return asset_by_key(_STATE.selected_key)


def preview_for(asset_key: str) -> PreviewData:
    return get_index().previews.get(asset_key, PreviewData(0, 0, b""))


def refresh_library() -> LibraryIndex:
    """Rescan asset libraries (after asset changes) and drop stale selection/catalog."""
    index = get_index(force=True)
    keys = {asset.key for asset in index.assets}
    if _STATE.selected_key and _STATE.selected_key not in keys:
        _STATE.selected_key = ""
    catalogs = {folder.path for folder in library_core.catalog_tree(index.assets)}
    if _STATE.catalog and _STATE.catalog not in catalogs:
        _STATE.catalog = ""
    return index


# ---------------------------------------------------------------------------
# Asset Shelf classes (registered for the 3D Viewport Asset Shelf popover)


def _material_asset_poll(asset) -> bool:
    try:
        return str(asset.file_data.id_type) == "MATERIAL"
    except Exception:  # noqa: BLE001
        return True


def _studio_shelf_blocked() -> bool:
    """True while Plinth Studio is active: the Studio shelf is hidden (layout-spec §2.1)."""
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


class PLINTH_AS_plinth_finishes(bpy.types.AssetShelf):
    """Asset Shelf showing the bundled Plinth Finishes library; drags use our drop semantics."""

    bl_space_type = "VIEW_3D"
    bl_idname = "VIEW3D_AST_plinth_finishes"
    bl_label = PLINTH_LIBRARY_NAME
    asset_library_reference = PLINTH_LIBRARY_NAME
    filter_material = True
    bl_default_preview_size = 96
    bl_drag_operator = "plinth.asset_drag"

    @classmethod
    def poll(cls, context):
        if _studio_shelf_blocked():
            return False
        return getattr(context, "mode", "OBJECT") in {"OBJECT", "EDIT", "POSE"}

    @classmethod
    def asset_poll(cls, asset) -> bool:
        return _material_asset_poll(asset)


class PLINTH_AS_my_finishes(bpy.types.AssetShelf):
    """Asset Shelf showing the My Finishes user library; drags use our drop semantics."""

    bl_space_type = "VIEW_3D"
    bl_idname = "VIEW3D_AST_my_finishes"
    bl_label = MY_FINISHES_LIBRARY_NAME
    asset_library_reference = MY_FINISHES_LIBRARY_NAME
    filter_material = True
    bl_default_preview_size = 96
    bl_drag_operator = "plinth.asset_drag"

    @classmethod
    def poll(cls, context):
        if _studio_shelf_blocked():
            return False
        return getattr(context, "mode", "OBJECT") in {"OBJECT", "EDIT", "POSE"}

    @classmethod
    def asset_poll(cls, asset) -> bool:
        return _material_asset_poll(asset)


asset_shelf_classes: tuple[type[Any], ...] = (PLINTH_AS_plinth_finishes, PLINTH_AS_my_finishes)

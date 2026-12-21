# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure helpers for the Stage 04 Library: asset search, grouping, catalogs and favourites.

The Library panel is drawn with GPU/blf and reads Blender's asset system (asset libraries,
asset metadata, catalogs and previews) through ``plinth.ui.library``. This module holds the
framework-free half: the :class:`LibraryAsset` record, library grouping, catalog folders,
fast search, favourites persistence (JSON in the user config dir) and tab rules. Everything
here is unit-tested without Blender.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import studio as studio_core

TABS: tuple[str, ...] = studio_core.LIBRARY_TABS
TAB_FINISHES = TABS[0]
TAB_LIGHTING = TABS[1]
TAB_PLACEHOLDERS: dict[str, str] = {
    "Backdrops": "Backdrop library arrives in Stage 09",
    "Textures": "Textures are in the Finishes library under Textured",
}

KIND_PLINTH = "plinth"
KIND_ASSET = "asset"
KIND_PRESET = "preset"
UNCATEGORISED = "Uncategorised"

# Preferred display order of asset libraries, by name. Unknown libraries sort alphabetically
# after these; Essentials is always last because it has no material assets.
PREFERRED_LIBRARY_ORDER: tuple[str, ...] = (
    "Plinth Finishes",
    "My Finishes",
)
LAST_LIBRARIES: tuple[str, ...] = ("Essentials",)

FAVOURITES_KEY = "plinth_favourites"
FAVOURITES_SCHEMA = 1
FAVOURITES_FILE = "plinth_favourites.json"


@dataclass(frozen=True)
class LibrarySource:
    """One Blender asset library as the Library panel sees it."""

    name: str
    path: str
    kind: str = "directory"  # "directory" or "file"
    builtin: bool = False
    owned: bool = False  # registered by Plinth itself (Plinth Finishes, My Finishes)


@dataclass(frozen=True)
class LibraryAsset:
    """One material asset in a Blender asset library (a Plinth Finish or any material)."""

    library: str
    name: str
    kind: str = KIND_ASSET
    finish_id: str = ""
    preset_id: str = ""
    catalog: str = ""
    catalog_id: str = ""
    path: str = ""
    description: str = ""
    category: str = ""
    swatch: str = ""

    @property
    def key(self) -> str:
        """Stable identity of the asset across sessions: ``library/name``."""
        return asset_key(self.library, self.name)

    @property
    def is_plinth_finish(self) -> bool:
        return self.kind == KIND_PLINTH or bool(self.finish_id)

    @property
    def is_lighting_preset(self) -> bool:
        return self.kind == KIND_PRESET or bool(self.preset_id)

    @property
    def asset_reference(self) -> str:
        return f"asset:{self.library}/{self.name}"

    @property
    def catalog_label(self) -> str:
        return self.catalog or UNCATEGORISED

    def search_text(self) -> str:
        return " ".join(
            part
            for part in (
                self.name,
                self.finish_id,
                self.preset_id,
                self.library,
                self.catalog,
                self.category,
                self.description,
            )
            if part
        ).lower()

    def to_dict(self) -> dict[str, Any]:
        return {
            "plinth_library": self.library,
            "plinth_name": self.name,
            "plinth_kind": self.kind,
            "plinth_finish_id": self.finish_id,
            "plinth_preset_id": self.preset_id,
            "plinth_catalog": self.catalog,
            "plinth_catalog_id": self.catalog_id,
            "plinth_path": self.path,
            "plinth_description": self.description,
            "plinth_category": self.category,
            "plinth_swatch": self.swatch,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LibraryAsset:
        return cls(
            library=str(data.get("plinth_library", "")),
            name=str(data.get("plinth_name", "")),
            kind=str(data.get("plinth_kind", KIND_ASSET)),
            finish_id=str(data.get("plinth_finish_id", "")),
            preset_id=str(data.get("plinth_preset_id", "")),
            catalog=str(data.get("plinth_catalog", "")),
            catalog_id=str(data.get("plinth_catalog_id", "")),
            path=str(data.get("plinth_path", "")),
            description=str(data.get("plinth_description", "")),
            category=str(data.get("plinth_category", "")),
            swatch=str(data.get("plinth_swatch", "")),
        )


def asset_key(library: str, name: str) -> str:
    return f"{library}/{name}"


def library_rank(name: str) -> tuple[int, int, str]:
    """Sort key putting Plinth Finishes first, My Finishes next and Essentials last."""
    if name in PREFERRED_LIBRARY_ORDER:
        return (0, PREFERRED_LIBRARY_ORDER.index(name), name.lower())
    if name in LAST_LIBRARIES:
        return (2, LAST_LIBRARIES.index(name), name.lower())
    return (1, 0, name.lower())


def group_by_library(assets: Iterable[LibraryAsset]) -> list[tuple[str, list[LibraryAsset]]]:
    """Group assets by library name in display order, keeping each library's catalogs."""
    grouped: dict[str, list[LibraryAsset]] = {}
    for asset in assets:
        grouped.setdefault(asset.library, []).append(asset)
    ordered: list[tuple[str, list[LibraryAsset]]] = []
    for library in sorted(grouped, key=library_rank):
        items = sorted(
            grouped[library], key=lambda item: (item.catalog or UNCATEGORISED, item.name.lower())
        )
        ordered.append((library, items))
    return ordered


@dataclass(frozen=True)
class CatalogFolder:
    """One folder row of the catalogue list: a library or a nested catalog path."""

    path: str  # full path used for filtering, e.g. "Plinth Finishes/Finishes/Metals"
    library: str
    label: str
    depth: int
    count: int
    catalog: str = ""  # catalog path inside the library ("" for the library root)


CATALOG_SEPARATOR = " / "


def catalog_parts(catalog: str) -> list[str]:
    """Split a Blender catalog path (``Finishes/Metals``) into its folder names."""
    return [part for part in str(catalog or "").replace("\\", "/").split("/") if part]


def folder_key(library: str, catalog_prefix: str = "") -> str:
    """Return the filter key of a library root or catalog folder."""
    return f"{library}::{catalog_prefix}"


def catalog_tree(assets: Iterable[LibraryAsset]) -> list[CatalogFolder]:
    """Build the folder list: each library root, then its catalogs nested by path."""
    folders: list[CatalogFolder] = []
    for library, items in group_by_library(assets):
        folders.append(
            CatalogFolder(
                path=folder_key(library, ""),
                library=library,
                label=library,
                depth=0,
                count=len(items),
                catalog="",
            )
        )
        prefixes: dict[tuple[str, ...], int] = {}
        uncategorised = 0
        for asset in items:
            parts = catalog_parts(asset.catalog)
            if not parts:
                uncategorised += 1
                continue
            for depth in range(1, len(parts) + 1):
                prefix = tuple(parts[:depth])
                prefixes[prefix] = prefixes.get(prefix, 0) + 1
        for prefix in sorted(prefixes, key=lambda value: tuple(part.lower() for part in value)):
            folders.append(
                CatalogFolder(
                    path=folder_key(library, "/".join(prefix)),
                    library=library,
                    label=prefix[-1],
                    depth=len(prefix),
                    count=prefixes[prefix],
                    catalog="/".join(prefix),
                )
            )
        if uncategorised:
            folders.append(
                CatalogFolder(
                    path=folder_key(library, UNCATEGORISED),
                    library=library,
                    label=UNCATEGORISED,
                    depth=1,
                    count=uncategorised,
                    catalog="",
                )
            )
    return folders


def in_catalog(asset: LibraryAsset, library: str, catalog: str) -> bool:
    """Whether ``asset`` belongs to a library root or a catalog folder (incl. children)."""
    if library and asset.library != library:
        return False
    if not catalog or catalog == UNCATEGORISED:
        return True if catalog != UNCATEGORISED else not catalog_parts(asset.catalog)
    path = asset.catalog
    return path == catalog or path.startswith(catalog + "/")


def filter_assets(
    assets: Iterable[LibraryAsset],
    *,
    library: str = "",
    catalog: str = "",
    favourites: set[str] | None = None,
    favourites_only: bool = False,
) -> list[LibraryAsset]:
    """Filter assets by library, catalog folder and favourites."""
    favourite_keys = favourites or set()
    result: list[LibraryAsset] = []
    for asset in assets:
        if library and asset.library != library:
            continue
        if catalog and not in_catalog(asset, library, catalog):
            continue
        if favourites_only and asset.key not in favourite_keys:
            continue
        result.append(asset)
    return result


def _match_score(asset: LibraryAsset, tokens: Sequence[str]) -> int | None:
    """Return a relevance score for ``asset`` (lower is better), or ``None`` if no match."""
    haystack = asset.search_text()
    name = asset.name.lower()
    words = name.replace("-", " ").replace("_", " ").split()
    finish_id = asset.finish_id.lower()
    score = 0
    for token in tokens:
        if token not in haystack:
            return None
        if name.startswith(token) or (finish_id and finish_id.startswith(token)):
            continue
        if any(word.startswith(token) for word in words):
            score += 1
            continue
        score += 2
    return score


def search(
    assets: Iterable[LibraryAsset],
    query: str = "",
    *,
    favourites: set[str] | None = None,
    favourites_only: bool = False,
    library: str = "",
    catalog: str = "",
) -> list[LibraryAsset]:
    """Return assets matching ``query`` (all terms, case-insensitive), best matches first."""
    candidates = filter_assets(
        assets,
        library=library,
        catalog=catalog,
        favourites=favourites,
        favourites_only=favourites_only,
    )
    tokens = [token for token in str(query or "").lower().split() if token]
    if not tokens:
        return sorted(
            candidates,
            key=lambda item: (
                library_rank(item.library),
                item.catalog or UNCATEGORISED,
                item.name.lower(),
            ),
        )
    scored: list[tuple[int, tuple[int, int, str], str, LibraryAsset]] = []
    for asset in candidates:
        score = _match_score(asset, tokens)
        if score is None:
            continue
        scored.append((score, library_rank(asset.library), asset.name.lower(), asset))
    scored.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
    return [entry[3] for entry in scored]


def timed_search(
    assets: Iterable[LibraryAsset],
    query: str = "",
    *,
    favourites: set[str] | None = None,
    favourites_only: bool = False,
    library: str = "",
    catalog: str = "",
) -> tuple[list[LibraryAsset], float]:
    """Run :func:`search` and return ``(results, elapsed_ms)``."""
    asset_list = list(assets)
    started = time.perf_counter()
    results = search(
        asset_list,
        query,
        favourites=favourites,
        favourites_only=favourites_only,
        library=library,
        catalog=catalog,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return results, elapsed_ms


def tab_assets(tab: str, assets: Iterable[LibraryAsset]) -> list[LibraryAsset]:
    """Return the assets shown on a Library tab (Finishes: materials, Lighting: presets)."""
    if tab == TAB_FINISHES:
        return [asset for asset in assets if not asset.is_lighting_preset]
    if tab == TAB_LIGHTING:
        return [asset for asset in assets if asset.is_lighting_preset]
    return []


def tab_placeholder(tab: str) -> str:
    """Return the placeholder text for a tab without a library yet (empty with assets)."""
    if tab in (TAB_FINISHES, TAB_LIGHTING):
        return ""
    return TAB_PLACEHOLDERS.get(tab, "Nothing here yet")


# ---------------------------------------------------------------------------
# Favourites (JSON in the user config dir)


def load_favourites(path: str | Path) -> set[str]:
    """Load favourite asset keys from ``path``; a missing or invalid file is empty."""
    file_path = Path(path)
    if not file_path.is_file():
        return set()
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(data, dict):
        return set()
    raw = data.get(FAVOURITES_KEY, [])
    if not isinstance(raw, list):
        return set()
    return {str(item) for item in raw if isinstance(item, (str, int))}


def save_favourites(path: str | Path, keys: Iterable[str]) -> Path:
    """Write favourite asset keys to ``path`` as JSON; returns the file path."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "plinth_schema": 1,
        FAVOURITES_KEY: sorted({str(key) for key in keys}),
    }
    file_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return file_path


def toggle_favourite(keys: Iterable[str], key: str) -> set[str]:
    """Return a new favourite set with ``key`` added or removed."""
    updated = {str(item) for item in keys}
    if key in updated:
        updated.remove(key)
    else:
        updated.add(key)
    return updated


def is_favourite(keys: Iterable[str], asset: LibraryAsset) -> bool:
    return asset.key in set(keys)

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Plinth asset-library catalog layout (Stage 01b, layout-spec §2.1).

One ``blender_assets.cats.txt`` in ``addon/plinth/assets/`` defines every catalog of the
Plinth asset library:

* ``Materials/<family>`` -- the 66 finishes (Plastics, Metals, Rubber & TPU, Paint, Glass,
  Emissive, Textured); the family UUIDs are Stage 03's stable ones.
* ``Environments/<Studio|Interior|Outdoor|Sun & sky>`` -- Stage 05b environments.
* ``Lighting/<preset family>`` -- Stage 05's six studio presets (Bright, Studio, Moody).
* ``Backplates/<…>`` -- Stage 05b backplates (empty until then).
* ``Models/<Props|Fixtures>`` -- props and stand models.

Every category has its own **root** catalog so the Asset Browser header's category buttons
can set ``params.catalog_id`` to the root and show the whole family (no extra
"Plinth Finishes > Finishes" level). Nothing here imports ``bpy``, so the layout is
unit-tested without Blender.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import finishes as finishes_core
from . import lighting as lighting_core

# Category names used by the Asset Browser header's category row (spec §2.1).
CATEGORY_MATERIALS = "Materials"
CATEGORY_ENVIRONMENTS = "Environments"
CATEGORY_LIGHTING = "Lighting"
CATEGORY_BACKPLATES = "Backplates"
CATEGORY_MODELS = "Models"

CATEGORIES: tuple[str, ...] = (
    CATEGORY_MATERIALS,
    CATEGORY_ENVIRONMENTS,
    CATEGORY_LIGHTING,
    CATEGORY_BACKPLATES,
    CATEGORY_MODELS,
)

# Stable root-catalog UUIDs (one per category button) and sub-catalog UUIDs.
ROOT_UUIDS: dict[str, str] = {
    CATEGORY_MATERIALS: "5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e00",
    CATEGORY_ENVIRONMENTS: "b1a4e7c2-5d8f-4a3b-9e6c-2f7d1a8b4c01",
    CATEGORY_LIGHTING: "7f3a1c20-5b6d-4e8a-9c01-2d4e6f8a0000",
    CATEGORY_BACKPLATES: "c2b5f8d3-6e9a-4b4c-8f7d-3a8e2b9c5d01",
    CATEGORY_MODELS: "d3c6a9e4-7f0b-4c5d-9a8e-4b9f3c0d6e01",
}

ENVIRONMENT_FAMILIES: tuple[str, ...] = ("Studio", "Interior", "Outdoor", "Sun & sky")
ENVIRONMENT_UUIDS: dict[str, str] = {
    "Studio": "b1a4e7c2-5d8f-4a3b-9e6c-2f7d1a8b4c02",
    "Interior": "b1a4e7c2-5d8f-4a3b-9e6c-2f7d1a8b4c03",
    "Outdoor": "b1a4e7c2-5d8f-4a3b-9e6c-2f7d1a8b4c04",
    "Sun & sky": "b1a4e7c2-5d8f-4a3b-9e6c-2f7d1a8b4c05",
}

MODEL_FAMILIES: tuple[str, ...] = ("Props", "Fixtures")
MODEL_UUIDS: dict[str, str] = {
    "Props": "d3c6a9e4-7f0b-4c5d-9a8e-4b9f3c0d6e02",
    "Fixtures": "d3c6a9e4-7f0b-4c5d-9a8e-4b9f3c0d6e03",
}


@dataclass(frozen=True)
class CatalogSpec:
    """One catalog line of ``blender_assets.cats.txt``."""

    uuid: str
    path: str
    name: str

    def line(self) -> str:
        return f"{self.uuid}:{self.path}:{self.name}"


def material_catalogs() -> list[CatalogSpec]:
    """The ``Materials/<family>`` catalogs (Stage 03's stable finish-family UUIDs)."""
    return [
        CatalogSpec(
            finishes_core.catalog_uuid(family),
            finishes_core.catalog_path(family),
            family,
        )
        for family in finishes_core.CATEGORIES
    ]


def lighting_catalogs() -> list[CatalogSpec]:
    """The ``Lighting/<family>`` catalogs (Stage 05's stable preset-family UUIDs)."""
    return [
        CatalogSpec(
            lighting_core.catalog_uuid(family),
            lighting_core.catalog_path(family),
            family,
        )
        for family in lighting_core.CATEGORIES
    ]


def environment_catalogs() -> list[CatalogSpec]:
    root = f"{CATEGORY_ENVIRONMENTS}/{{family}}"
    return [
        CatalogSpec(ENVIRONMENT_UUIDS[family], root.format(family=family), family)
        for family in ENVIRONMENT_FAMILIES
    ]


def model_catalogs() -> list[CatalogSpec]:
    root = f"{CATEGORY_MODELS}/{{family}}"
    return [
        CatalogSpec(MODEL_UUIDS[family], root.format(family=family), family)
        for family in MODEL_FAMILIES
    ]


def catalog_specs() -> list[CatalogSpec]:
    """Every catalog of the Plinth library, roots first then their families."""
    specs: list[CatalogSpec] = []
    for category in CATEGORIES:
        specs.append(CatalogSpec(ROOT_UUIDS[category], category, category))
        if category == CATEGORY_MATERIALS:
            specs.extend(material_catalogs())
        elif category == CATEGORY_ENVIRONMENTS:
            specs.extend(environment_catalogs())
        elif category == CATEGORY_LIGHTING:
            specs.extend(lighting_catalogs())
        elif category == CATEGORY_MODELS:
            specs.extend(model_catalogs())
        # Backplates has only its root catalog until Stage 05b ships the assets.
    return specs


def catalog_lines() -> list[str]:
    """Every catalog line for ``blender_assets.cats.txt``."""
    return [spec.line() for spec in catalog_specs()]


def root_uuid(category: str) -> str:
    """The catalog UUID of a category root (what the header category buttons set)."""
    return ROOT_UUIDS[category]


def root_path(category: str) -> str:
    return str(category)

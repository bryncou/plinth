# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Studio presets, Softboxes, Ground, LightMix and tone rules as pure data (Stage 05).

A *studio preset* is a photographic lighting rig: a Backdrop (one of Blender's
bundled CC0 studio HDRIs), one to four Softboxes, a Ground setting and a view
exposure. The specs here describe a reference product whose bounding box is
``DESIGN_SIZE`` metres across, centred on the origin; ``rig_scale`` maps them to
any model's bounding box so the same preset works for a 30 mm earbud and a 2 m
chair (light distances, sizes and ordinary light power scale together, keeping
the exposure the same).

Nothing here imports ``bpy``: the maths (EV <-> ordinary light power, scaling,
the highlight reflection, LightMix pass names and catalog definitions) is
unit-tested without Blender. ``addon/plinth/ui/lighting_builder.py`` turns the
specs into ordinary Blender lights, world nodes, light groups and a shadow
catcher plane, so a lit project renders the same in stock Blender.

Units follow ``docs/CONVENTIONS.md``: user-facing dimensions are millimetres
(``size_mm``), stored values are metres, exposure is EV and colour temperature
is Kelvin. Softbox brightness is stored on the light as ordinary Watts and the
EV shown in the Inspector is derived from it with :func:`ev_from_energy`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from . import units

# The reference product the preset rigs are authored around: a 20 cm tall
# product with its bounding-box centre on the origin (z from -0.1 to +0.1 m).
DESIGN_SIZE = 0.2

# Softbox EV is relative to the scene at the model's own scale: energy in Watts
# equals 2**EV * EV_REFERENCE_W * rig_scale**2. EV_REFERENCE_W = 0.25 W is the
# calibration that keeps the presets well exposed under Khronos PBR Neutral: a
# 4.65 EV strip light on a 200 mm product is 2**4.65 * 0.25 = 6.3 W.
EV_REFERENCE_W = 0.25
EV_MIN = 0.0
EV_MAX = 10.0
EV_STEP = 0.05

# Photographic ranges (native units: EV, Kelvin, degrees, millimetres).
TEMPERATURE_MIN = 800.0
TEMPERATURE_MAX = 20000.0
TEMPERATURE_STEP = 50.0
TEMPERATURE_DEFAULT = 6500.0
SPREAD_MIN = 0.0
SPREAD_MAX = 180.0
SIZE_MM_MIN = 10.0
SIZE_MM_MAX = 3000.0

EXPOSURE_MIN = -6.0
EXPOSURE_MAX = 6.0
EXPOSURE_STEP = 0.05
WHITE_BALANCE_MIN = 2000.0
WHITE_BALANCE_MAX = 12000.0
WHITE_BALANCE_STEP = 50.0
WHITE_BALANCE_TINT = 10.0

VIEW_TRANSFORMS: tuple[str, ...] = ("Khronos PBR Neutral", "AgX")
DEFAULT_VIEW_TRANSFORM = "Khronos PBR Neutral"

# Softbox shapes as designers name them. Strip lights are rectangular area
# lights with a long aspect ratio; the metadata keeps the three distinct.
SHAPE_RECTANGLE = "rectangle"
SHAPE_DISK = "disk"
SHAPE_STRIP = "strip"
SHAPES: tuple[str, ...] = (SHAPE_RECTANGLE, SHAPE_DISK, SHAPE_STRIP)
SHAPE_LABELS: dict[str, str] = {
    SHAPE_RECTANGLE: "Rectangle",
    SHAPE_DISK: "Disk",
    SHAPE_STRIP: "Strip",
}
STRIP_ASPECT = 8.0

# LightMix: each Softbox and the Backdrop get their own Cycles light group.
BACKDROP_GROUP = "Backdrop"
LIGHTMIX_PASS_PREFIX = "Combined_"

# Asset catalogs in the shared ``blender_assets.cats.txt`` (the Lighting library
# lives next to the Finishes library and shares its catalog definition file).
CATALOG_FILE = "blender_assets.cats.txt"
CATALOG_ROOT = "Lighting"
CATEGORIES: tuple[str, ...] = ("Bright", "Studio", "Moody")
CATALOG_UUIDS: dict[str, str] = {
    "Bright": "7f3a1c20-5b6d-4e8a-9c01-2d4e6f8a0001",
    "Studio": "7f3a1c20-5b6d-4e8a-9c01-2d4e6f8a0002",
    "Moody": "7f3a1c20-5b6d-4e8a-9c01-2d4e6f8a0003",
}

# Blender's bundled CC0 studio HDRIs (never copied into the repository; they are
# read from Blender's own datafiles and packed into a project when a preset is
# applied). See addon/plinth/assets/LICENSES.md.
BACKDROP_DIR = "studiolights/world"
BACKDROP_FILES: tuple[str, ...] = (
    "studio.exr",
    "interior.exr",
    "courtyard.exr",
    "sunset.exr",
    "sunrise.exr",
    "city.exr",
    "forest.exr",
    "night.exr",
)

# Metadata keys (custom properties) written on rig objects, worlds and scenes.
KEY_RIG_OBJECT = "plinth_rig_object"
KEY_PRESET_ID = "plinth_preset_id"
KEY_SOFTBOX = "plinth_softbox"
KEY_SOFTBOX_KEY = "plinth_softbox_key"
KEY_GROUP = "plinth_light_group"
KEY_RIG_SCALE = "plinth_rig_scale"
KEY_LIGHT_ON = "plinth_light_on"
KEY_GROUND = "plinth_ground"
KEY_GROUND_ROLE = "plinth_ground_role"
KEY_GROUND_TRANSPARENT = "plinth_ground_transparent"
KEY_GROUND_ROUGHNESS = "plinth_ground_roughness"
KEY_GROUND_REFLECTIONS = "plinth_ground_reflections"
KEY_GROUND_SHADOWS = "plinth_ground_shadows"
KEY_GROUND_SHADOW_STRENGTH = "plinth_ground_shadow_strength"
KEY_GROUND_OCCLUSION = "plinth_ground_occlusion"
KEY_GROUND_OCCLUSION_STRENGTH = "plinth_ground_occlusion_strength"
KEY_GROUND_SIZE = "plinth_ground_size"

# The three flat ground planes: roles stored in KEY_GROUND_ROLE on each object.
GROUND_ROLE_SHADOW = "shadow"
GROUND_ROLE_REFLECTION = "reflection"
GROUND_ROLE_OCCLUSION = "occlusion"
GROUND_ROLES: tuple[str, ...] = (GROUND_ROLE_SHADOW, GROUND_ROLE_REFLECTION, GROUND_ROLE_OCCLUSION)

# Ground overlay placement relative to the model's min Z, as a fraction of the
# Ground size (Stage 05c findings: reflection 0.0005, occlusion 0.001).
GROUND_REFLECTION_OFFSET = 0.0005
GROUND_OCCLUSION_OFFSET = 0.001
# Ambient Occlusion node setup for the contact-shadow overlay.
GROUND_OCCLUSION_DISTANCE_FACTOR = 0.3
GROUND_OCCLUSION_SAMPLES = 16
# Shadow strength -> shadow-catcher Emission lift. 100 % = 0 (full shadow);
# 0 % = where the shadow disappears under Khronos PBR Neutral (spike: ~2.0).
SHADOW_LIFT_MAX = 2.0
# Ground size defaults to 12x the model's largest bounding-box dimension.
GROUND_SIZE_FACTOR = 12.0
GROUND_SIZE_MM_MIN = 50.0
GROUND_SIZE_MM_MAX = 200000.0
GROUND_SIZE_STEP = 10.0
KEY_BACKDROP = "plinth_backdrop"
KEY_BACKDROP_PRESET = "plinth_backdrop_preset"
KEY_BACKDROP_FILE = "plinth_backdrop_file"
KEY_ASSSET_KIND = "plinth_asset_kind"
KEY_PRESET_JSON = "plinth_preset_json"
KEY_ASPECT = "plinth_softbox_aspect"
KEY_SHAPE = "plinth_softbox_shape"
KEY_BASE_EV = "plinth_base_ev"
KEY_BACKDROP_EV = "plinth_backdrop_ev"
KEY_BACKDROP_ON = "plinth_backdrop_on"
KEY_SHADOW_STRENGTH_APPLIED = "plinth_shadow_strength"
KEY_LIGHTMIX_GROUPS = "plinth_lightmix_groups"
KEY_HIGHLIGHT_POINT = "plinth_highlight_point"
KEY_HIGHLIGHT_MODE = "plinth_highlight_mode"

ASSET_KIND = "lighting_preset"


@dataclass(frozen=True)
class SoftboxSpec:
    """One Softbox of a studio preset, authored at the reference model size."""

    key: str
    label: str
    shape: str
    size_mm: float
    aspect: float
    position: tuple[float, float, float]
    target: tuple[float, float, float]
    brightness_ev: float
    kelvin: float = TEMPERATURE_DEFAULT
    spread_deg: float = 120.0
    reflections_only: bool = True
    description: str = ""

    @property
    def group(self) -> str:
        """Cycles light group name (the label is unique inside one preset)."""
        return self.label


@dataclass(frozen=True)
class GroundSpec:
    """The three-plane Ground settings: shadows, occlusion, reflections and size."""

    enabled: bool = True
    transparent: bool = False
    shadows: bool = True
    shadow_strength: float = 1.0
    occlusion: bool = True
    occlusion_strength: float = 0.5
    reflections: float = 0.35
    roughness: float = 0.35
    # Ground edge length in metres; None = auto (12x the model bounding box).
    size_m: float | None = None


@dataclass(frozen=True)
class StudioPreset:
    """A complete studio lighting preset."""

    id: str
    name: str
    category: str
    description: str
    backdrop: str
    backdrop_strength: float
    softboxes: tuple[SoftboxSpec, ...]
    ground: GroundSpec
    exposure_ev: float
    white_balance_kelvin: float = TEMPERATURE_DEFAULT
    view_transform: str = DEFAULT_VIEW_TRANSFORM
    backdrop_rotation_deg: float = 0.0
    # Camera-visible designed backdrop (linear RGB). The HDRI is used only for
    # lighting and reflections (Light Path "Is Camera Ray" mix); when
    # ``camera_backdrop_top`` is given the camera sees a smooth vertical gradient.
    camera_backdrop_colour: tuple[float, float, float] = (0.18, 0.18, 0.18)
    camera_backdrop_top: tuple[float, float, float] | None = None

    @property
    def collection_name(self) -> str:
        return self.name

    @property
    def groups(self) -> tuple[str, ...]:
        return tuple(spec.group for spec in self.softboxes) + (BACKDROP_GROUP,)

    def softbox(self, key: str) -> SoftboxSpec | None:
        for spec in self.softboxes:
            if spec.key == key:
                return spec
        return None


# ---------------------------------------------------------------------------
# The six studio presets


def _rect(
    key: str,
    label: str,
    size_mm: float,
    position: tuple[float, float, float],
    target: tuple[float, float, float],
    ev: float,
    *,
    kelvin: float = TEMPERATURE_DEFAULT,
    spread_deg: float = 120.0,
    aspect: float = 1.0,
    reflections_only: bool = True,
    description: str = "",
) -> SoftboxSpec:
    return SoftboxSpec(
        key=key,
        label=label,
        shape=SHAPE_RECTANGLE,
        size_mm=size_mm,
        aspect=aspect,
        position=position,
        target=target,
        brightness_ev=ev,
        kelvin=kelvin,
        spread_deg=spread_deg,
        reflections_only=reflections_only,
        description=description,
    )


def _disk(
    key: str,
    label: str,
    size_mm: float,
    position: tuple[float, float, float],
    target: tuple[float, float, float],
    ev: float,
    *,
    kelvin: float = TEMPERATURE_DEFAULT,
    spread_deg: float = 120.0,
    reflections_only: bool = True,
    description: str = "",
) -> SoftboxSpec:
    return SoftboxSpec(
        key=key,
        label=label,
        shape=SHAPE_DISK,
        size_mm=size_mm,
        aspect=1.0,
        position=position,
        target=target,
        brightness_ev=ev,
        kelvin=kelvin,
        spread_deg=spread_deg,
        reflections_only=reflections_only,
        description=description,
    )


def _strip(
    key: str,
    label: str,
    size_mm: float,
    position: tuple[float, float, float],
    target: tuple[float, float, float],
    ev: float,
    *,
    kelvin: float = TEMPERATURE_DEFAULT,
    spread_deg: float = 60.0,
    aspect: float = STRIP_ASPECT,
    reflections_only: bool = True,
    description: str = "",
) -> SoftboxSpec:
    return SoftboxSpec(
        key=key,
        label=label,
        shape=SHAPE_STRIP,
        size_mm=size_mm,
        aspect=aspect,
        position=position,
        target=target,
        brightness_ev=ev,
        kelvin=kelvin,
        spread_deg=spread_deg,
        reflections_only=reflections_only,
        description=description,
    )


PRESETS: tuple[StudioPreset, ...] = (
    StudioPreset(
        id="clean_white",
        name="Clean white",
        category="Bright",
        description="Bright white seamless studio: big soft key and fill with a soft shadow",
        backdrop="studio.exr",
        backdrop_strength=0.32,
        softboxes=(
            _rect(
                "key",
                "Key",
                760.0,
                (-0.48, -0.56, 0.58),
                (0.0, 0.0, 0.03),
                4.05,
                kelvin=5700.0,
                spread_deg=140.0,
                aspect=1.15,
                description="Large soft key from the front left",
            ),
            _rect(
                "fill",
                "Fill",
                950.0,
                (0.58, -0.44, 0.30),
                (0.0, 0.0, 0.02),
                3.55,
                kelvin=6000.0,
                spread_deg=150.0,
                description="Soft fill from the front right",
            ),
            _rect(
                "top",
                "Top",
                1100.0,
                (0.0, 0.08, 0.85),
                (0.0, 0.0, 0.02),
                3.95,
                kelvin=5900.0,
                spread_deg=140.0,
                description="Broad overhead light for clean top surfaces",
            ),
        ),
        ground=GroundSpec(
            enabled=True,
            transparent=False,
            shadows=True,
            shadow_strength=0.70,
            occlusion=True,
            occlusion_strength=0.35,
            roughness=0.55,
            reflections=0.12,
        ),
        exposure_ev=-0.25,
        camera_backdrop_colour=(0.82, 0.82, 0.83),
    ),
    StudioPreset(
        id="soft_grey",
        name="Soft grey",
        category="Studio",
        description="Mid-grey seamless studio with softer contrast and a subtle rim",
        backdrop="studio.exr",
        backdrop_strength=0.28,
        softboxes=(
            _disk(
                "key",
                "Key",
                850.0,
                (-0.50, -0.52, 0.50),
                (0.0, 0.0, 0.03),
                3.45,
                kelvin=5400.0,
                spread_deg=120.0,
                description="Round key softbox from the front left",
            ),
            _rect(
                "fill",
                "Fill",
                1000.0,
                (0.56, -0.34, 0.28),
                (0.0, 0.0, 0.02),
                2.95,
                kelvin=6000.0,
                spread_deg=140.0,
                description="Low fill from the right",
                aspect=0.8,
            ),
            _strip(
                "rim",
                "Rim",
                320.0,
                (0.16, 0.56, 0.48),
                (0.0, 0.0, 0.04),
                2.55,
                kelvin=6400.0,
                spread_deg=70.0,
                description="Strip rim light along the back edge",
                aspect=5.0,
            ),
            _rect(
                "back",
                "Back",
                950.0,
                (0.0, 0.66, 0.48),
                (0.0, 0.10, 0.16),
                4.00,
                kelvin=6000.0,
                spread_deg=150.0,
                description="Gentle background wash for the mid-grey sweep",
                aspect=0.8,
            ),
        ),
        ground=GroundSpec(
            enabled=True,
            transparent=False,
            shadows=True,
            shadow_strength=0.70,
            occlusion=True,
            occlusion_strength=0.35,
            roughness=0.60,
            reflections=0.10,
        ),
        exposure_ev=0.10,
        camera_backdrop_colour=(0.32, 0.33, 0.35),
    ),
    StudioPreset(
        id="dark_dramatic",
        name="Dark dramatic",
        category="Moody",
        description="Near-black studio: one strong warm key and a cool rim, deep shadows",
        backdrop="night.exr",
        backdrop_strength=0.10,
        softboxes=(
            _rect(
                "key",
                "Key",
                340.0,
                (-0.55, -0.35, 0.56),
                (0.0, 0.0, 0.04),
                4.90,
                kelvin=4500.0,
                spread_deg=55.0,
                description="Narrow dramatic warm key from the left",
                aspect=1.6,
            ),
            _strip(
                "rim",
                "Rim",
                200.0,
                (0.46, 0.50, 0.52),
                (0.0, 0.0, 0.05),
                5.10,
                kelvin=7600.0,
                spread_deg=45.0,
                description="Cool strip rim light from behind",
                aspect=6.0,
            ),
        ),
        ground=GroundSpec(
            enabled=True,
            transparent=False,
            shadows=True,
            shadow_strength=0.90,
            occlusion=True,
            occlusion_strength=0.50,
            roughness=0.30,
            reflections=0.35,
        ),
        exposure_ev=-0.15,
        camera_backdrop_colour=(0.024, 0.026, 0.032),
    ),
    StudioPreset(
        id="gradient_sweep",
        name="Gradient sweep",
        category="Studio",
        description="Smooth light-to-dark gradient sweep backdrop with a warm key and cool fill",
        backdrop="sunrise.exr",
        backdrop_strength=0.12,
        backdrop_rotation_deg=35.0,
        softboxes=(
            _rect(
                "key",
                "Key",
                760.0,
                (-0.42, -0.60, 0.52),
                (0.0, 0.0, 0.03),
                4.00,
                kelvin=4900.0,
                spread_deg=120.0,
                description="Soft warm key from the front left",
                aspect=0.75,
            ),
            _rect(
                "fill",
                "Fill",
                900.0,
                (0.52, -0.44, 0.36),
                (0.0, 0.0, 0.02),
                3.10,
                kelvin=6800.0,
                spread_deg=140.0,
                description="Cool fill balancing the warm key",
                aspect=0.65,
            ),
        ),
        ground=GroundSpec(
            enabled=True,
            transparent=False,
            shadows=True,
            shadow_strength=0.75,
            occlusion=True,
            occlusion_strength=0.35,
            roughness=0.60,
            reflections=0.12,
        ),
        exposure_ev=-0.20,
        camera_backdrop_colour=(0.62, 0.63, 0.66),
        camera_backdrop_top=(0.045, 0.050, 0.065),
    ),
    StudioPreset(
        id="high_key_ecommerce",
        name="High-key e-commerce",
        category="Bright",
        description="Even high-key e-commerce lighting on a seamless near-white sweep",
        backdrop="studio.exr",
        backdrop_strength=0.40,
        softboxes=(
            _rect(
                "key",
                "Key",
                1100.0,
                (-0.38, -0.58, 0.56),
                (0.0, 0.0, 0.03),
                4.35,
                kelvin=5800.0,
                spread_deg=155.0,
                description="Broad even key",
            ),
            _rect(
                "fill",
                "Fill",
                1100.0,
                (0.48, -0.50, 0.42),
                (0.0, 0.0, 0.02),
                4.30,
                kelvin=5800.0,
                spread_deg=155.0,
                description="Matching fill from the right",
            ),
            _rect(
                "top",
                "Top",
                1300.0,
                (0.0, 0.0, 0.85),
                (0.0, 0.0, 0.02),
                4.25,
                kelvin=6000.0,
                spread_deg=160.0,
                description="Overhead bank",
            ),
            _rect(
                "back",
                "Back",
                1100.0,
                (0.0, 0.66, 0.40),
                (0.0, 0.0, 0.03),
                4.30,
                kelvin=6000.0,
                spread_deg=160.0,
                description="Background wash for the seamless sweep",
                aspect=0.75,
            ),
        ),
        ground=GroundSpec(
            enabled=True,
            transparent=False,
            shadows=True,
            shadow_strength=0.55,
            occlusion=True,
            occlusion_strength=0.25,
            roughness=0.70,
            reflections=0.06,
        ),
        exposure_ev=-0.30,
        camera_backdrop_colour=(1.0, 1.0, 1.0),
    ),
    StudioPreset(
        id="glossy_product",
        name="Glossy product (strip lights)",
        category="Moody",
        description="Near-black studio with long strip lights for crisp glossy reflections",
        backdrop="studio.exr",
        backdrop_strength=0.14,
        softboxes=(
            _strip(
                "strip_left",
                "Strip left",
                150.0,
                (-0.46, -0.26, 0.46),
                (0.0, 0.0, 0.03),
                4.52,
                kelvin=6500.0,
                spread_deg=40.0,
                description="Tall strip light on the left for crisp reflections",
                aspect=8.75,
            ),
            _strip(
                "strip_right",
                "Strip right",
                150.0,
                (0.46, -0.26, 0.46),
                (0.0, 0.0, 0.03),
                4.57,
                kelvin=6500.0,
                spread_deg=40.0,
                description="Tall strip light on the right",
                aspect=8.75,
            ),
            _strip(
                "strip_top",
                "Strip top",
                170.0,
                (0.0, 0.26, 0.74),
                (0.0, 0.0, 0.02),
                4.05,
                kelvin=6500.0,
                spread_deg=55.0,
                description="Overhead strip for a long top reflection",
                aspect=6.5,
            ),
        ),
        ground=GroundSpec(
            enabled=True,
            transparent=False,
            shadows=True,
            shadow_strength=1.0,
            occlusion=True,
            occlusion_strength=0.50,
            roughness=0.10,
            reflections=0.65,
        ),
        exposure_ev=-0.45,
        camera_backdrop_colour=(0.0010, 0.0012, 0.0016),
    ),
)

PRESETS_BY_ID: dict[str, StudioPreset] = {item.id: item for item in PRESETS}


def preset(preset_id: str) -> StudioPreset:
    """Return the studio preset with ``preset_id`` or raise ``KeyError``."""
    try:
        return PRESETS_BY_ID[preset_id]
    except KeyError:
        raise KeyError(f"unknown studio preset {preset_id!r}") from None


def preset_names() -> tuple[str, ...]:
    return tuple(item.id for item in PRESETS)


def preset_summary() -> dict[str, Any]:
    """Return a compact JSON-serialisable summary of every preset."""
    return {
        "presets": [
            {
                "id": item.id,
                "name": item.name,
                "category": item.category,
                "backdrop": item.backdrop,
                "camera_backdrop_colour": list(item.camera_backdrop_colour),
                "camera_backdrop_top": (
                    list(item.camera_backdrop_top)
                    if item.camera_backdrop_top is not None
                    else None
                ),
                "exposure_ev": item.exposure_ev,
                "softboxes": [
                    {
                        "key": box.key,
                        "label": box.label,
                        "shape": box.shape,
                        "size_mm": box.size_mm,
                        "aspect": box.aspect,
                        "brightness_ev": box.brightness_ev,
                        "kelvin": box.kelvin,
                        "spread_deg": box.spread_deg,
                        "reflections_only": box.reflections_only,
                        "group": box.group,
                    }
                    for box in item.softboxes
                ],
                "ground": {
                    "enabled": item.ground.enabled,
                    "transparent": item.ground.transparent,
                    "shadows": item.ground.shadows,
                    "shadow_strength": item.ground.shadow_strength,
                    "occlusion": item.ground.occlusion,
                    "occlusion_strength": item.ground.occlusion_strength,
                    "roughness": item.ground.roughness,
                    "reflections": item.ground.reflections,
                    "size_m": item.ground.size_m,
                },
                "groups": list(item.groups),
            }
            for item in PRESETS
        ],
        "design_size": DESIGN_SIZE,
        "ev_reference_w": EV_REFERENCE_W,
    }


# ---------------------------------------------------------------------------
# Catalog definitions


def catalog_path(category: str) -> str:
    return f"{CATALOG_ROOT}/{category}"


def catalog_uuid(category: str) -> str:
    return CATALOG_UUIDS[category]


def catalog_lines() -> list[str]:
    """Return the catalog lines the Lighting library adds to ``blender_assets.cats.txt``."""
    return [
        f"{catalog_uuid(category)}:{catalog_path(category)}:{category}"
        for category in CATEGORIES
    ]


# ---------------------------------------------------------------------------
# Auto-scaling and EV <-> ordinary light power


def bbox_extents(
    points: list[tuple[float, float, float]],
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Return ``(centre, dimensions)`` for a list of world-space points."""
    if not points:
        return (0.0, 0.0, 0.0), (DESIGN_SIZE, DESIGN_SIZE, DESIGN_SIZE)
    xs = [float(point[0]) for point in points]
    ys = [float(point[1]) for point in points]
    zs = [float(point[2]) for point in points]
    low = (min(xs), min(ys), min(zs))
    high = (max(xs), max(ys), max(zs))
    centre = (
        (low[0] + high[0]) * 0.5,
        (low[1] + high[1]) * 0.5,
        (low[2] + high[2]) * 0.5,
    )
    dims = (high[0] - low[0], high[1] - low[1], high[2] - low[2])
    return centre, dims


def rig_scale(bbox_dims: tuple[float, float, float]) -> float:
    """Return the preset scale factor for a model bounding box.

    The longest bounding-box dimension divided by :data:`DESIGN_SIZE`. A 200 mm
    product has scale 1.0; a 30 mm earbud 0.15; a 2 m chair 10.0. A model with
    no measurable size falls back to scale 1.0.
    """
    largest = max((float(value) for value in bbox_dims), default=0.0)
    if largest <= 0.0:
        return 1.0
    return max(1.0e-4, min(1.0e4, largest / DESIGN_SIZE))


def scaled_position(
    position: tuple[float, float, float],
    centre: tuple[float, float, float],
    scale: float,
) -> tuple[float, float, float]:
    """Map a preset-relative position (relative to the design bbox centre) to world."""
    return (
        centre[0] + float(position[0]) * scale,
        centre[1] + float(position[1]) * scale,
        centre[2] + float(position[2]) * scale,
    )


def scaled_size_m(spec: SoftboxSpec, scale: float) -> float:
    """Return the Softbox width (or disk diameter) in metres at ``scale``."""
    return units.mm_to_m(spec.size_mm) * float(scale)


def scaled_size_y_m(spec: SoftboxSpec, scale: float) -> float:
    """Return the Softbox height in metres for rectangular and strip lights."""
    if spec.shape == SHAPE_DISK:
        return scaled_size_m(spec, scale)
    return units.mm_to_m(spec.size_mm * spec.aspect) * float(scale)


def blender_shape(spec: SoftboxSpec) -> str:
    """Return the Blender area-light ``shape`` for a Softbox spec."""
    return "DISK" if spec.shape == SHAPE_DISK else "RECTANGLE"


def energy_from_ev(ev: float, scale: float) -> float:
    """Return the ordinary light power (Watts) for an EV at ``scale``."""
    return (2.0 ** float(ev)) * EV_REFERENCE_W * float(scale) * float(scale)


def ev_from_energy(energy: float, scale: float) -> float:
    """Derive the Inspector's EV view from the stored light power (Watts)."""
    reference = EV_REFERENCE_W * float(scale) * float(scale)
    if reference <= 0.0:
        reference = EV_REFERENCE_W
    value = max(float(energy), 1.0e-9)
    return math.log2(value / reference)


def ground_plane_size_m(bbox_dims: tuple[float, float, float]) -> float:
    """Return the auto-placed Ground plane edge length in metres.

    Scales strictly with the model's longest dimension (12x) so the three Ground
    planes stay self-similar for a 30 mm earbud and a 2 m chair alike.
    """
    largest = max((float(value) for value in bbox_dims), default=DESIGN_SIZE)
    if largest <= 0.0:
        return DESIGN_SIZE * GROUND_SIZE_FACTOR
    return largest * GROUND_SIZE_FACTOR


def shadow_lift(shadow_strength: float) -> float:
    """Return the shadow-catcher Emission lift for a 0..1 shadow strength.

    100 % shadow strength gives 0 (full shadow); 0 % gives :data:`SHADOW_LIFT_MAX`,
    the point where the shadow disappears against the background.
    """
    strength = max(0.0, min(1.0, float(shadow_strength)))
    return (1.0 - strength) * SHADOW_LIFT_MAX


def ground_occlusion_distance(model_height: float) -> float:
    """Return the Ambient Occlusion node Distance (0.3 x the model height)."""
    return max(float(model_height), 1.0e-4) * GROUND_OCCLUSION_DISTANCE_FACTOR


def clamp_ground_size_mm(value: float) -> float:
    return max(GROUND_SIZE_MM_MIN, min(GROUND_SIZE_MM_MAX, float(value)))


def pbr_neutral_rgb(
    colour: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Return a linear RGB colour after the Khronos PBR Neutral tone map.

    The Khronos PBR Neutral reference implementation (the ``pbrNeutral.cube``
    curve Blender uses); used to retune and test the preset camera backdrop
    colours under Khronos PBR Neutral. Blender's LUT interpolation differs by
    less than 2/255 from the analytic curve.
    """
    start_compression = 0.8 - 0.04
    desaturation = 0.15
    red, green, blue = (float(component) for component in colour[:3])
    low = min(red, green, blue)
    offset = low - 6.25 * low * low if low < 0.08 else 0.04
    red, green, blue = red - offset, green - offset, blue - offset
    peak = max(red, green, blue)
    if peak < start_compression:
        return (red, green, blue)
    delta = 1.0 - start_compression
    new_peak = 1.0 - delta * delta / (peak + delta - start_compression)
    scale = new_peak / peak
    red, green, blue = red * scale, green * scale, blue * scale
    grey = 1.0 - 1.0 / (desaturation * (peak - new_peak) + 1.0)
    return (
        red * (1.0 - grey) + new_peak * grey,
        green * (1.0 - grey) + new_peak * grey,
        blue * (1.0 - grey) + new_peak * grey,
    )


def pbr_neutral_channel(value: float) -> float:
    """Return one grey linear channel after the Khronos PBR Neutral tone map."""
    return pbr_neutral_rgb((float(value), float(value), float(value)))[0]


def linear_to_srgb(value: float) -> float:
    """Return the sRGB-encoded value for one linear channel (clamped 0..1)."""
    clamped = max(0.0, min(1.0, float(value)))
    if clamped <= 0.0031308:
        return clamped * 12.92
    return 1.055 * (clamped ** (1.0 / 2.4)) - 0.055


def tone_mapped_srgb(
    colour: tuple[float, float, float], exposure_ev: float = 0.0
) -> tuple[float, float, float]:
    """Return the displayed sRGB (0..1) of a linear camera-backdrop colour.

    Applies the view exposure (linear scale ``2**EV``) and the Khronos PBR
    Neutral tone map, matching the presets' default view settings.
    """
    gain = 2.0 ** float(exposure_ev)
    red, green, blue = (float(component) * gain for component in colour[:3])
    mapped = pbr_neutral_rgb((red, green, blue))
    return (
        linear_to_srgb(mapped[0]),
        linear_to_srgb(mapped[1]),
        linear_to_srgb(mapped[2]),
    )


def ground_plane_design_size() -> float:
    """Ground plane edge length in the preset asset collections (design scale)."""
    return ground_plane_size_m((DESIGN_SIZE, DESIGN_SIZE, DESIGN_SIZE))


def ground_min_z(points: list[tuple[float, float, float]]) -> float:
    """Return the model's minimum Z (where the Ground plane is auto-placed)."""
    if not points:
        return 0.0
    return min(float(point[2]) for point in points)


# ---------------------------------------------------------------------------
# LightMix


def pass_name(group: str) -> str:
    """Return the Cycles Render Layers output name of a light group pass."""
    return f"{LIGHTMIX_PASS_PREFIX}{group}"


def remix_gain(ev_delta: float) -> float:
    """Return the linear gain for a light group when its EV changes by ``ev_delta``."""
    return 2.0 ** float(ev_delta)


def sanitize_group_name(name: str) -> str:
    """Return a non-empty light group name."""
    text = str(name).strip()
    return text or BACKDROP_GROUP


def backdrop_ev(strength: float) -> float:
    """Return the EV view of the backdrop Background strength (2**EV = strength)."""
    value = max(float(strength), 1.0e-6)
    return math.log2(value)


def backdrop_strength_from_ev(ev: float) -> float:
    """Return the Background strength for an EV value."""
    return 2.0 ** float(ev)


# ---------------------------------------------------------------------------
# Exposure and tone


def clamp_exposure(value: float) -> float:
    return max(EXPOSURE_MIN, min(EXPOSURE_MAX, float(value)))


def clamp_temperature(value: float) -> float:
    return max(TEMPERATURE_MIN, min(TEMPERATURE_MAX, float(value)))


def clamp_white_balance(value: float) -> float:
    return max(WHITE_BALANCE_MIN, min(WHITE_BALANCE_MAX, float(value)))


def clamp_spread(degrees: float) -> float:
    return max(SPREAD_MIN, min(SPREAD_MAX, float(degrees)))


def clamp_size_mm(value: float) -> float:
    return max(SIZE_MM_MIN, min(SIZE_MM_MAX, float(value)))


def clamp_ev(value: float) -> float:
    return max(EV_MIN, min(EV_MAX, float(value)))


def spread_radians(degrees: float) -> float:
    """Convert a UI spread in degrees (0-180) to Blender's area-light radians."""
    return math.radians(clamp_spread(degrees))


def is_backdrop_file(filename: str) -> bool:
    return filename in BACKDROP_FILES


# ---------------------------------------------------------------------------
# Softbox size and aim Gizmo helpers


def direction_angles(direction: tuple[float, float, float]) -> tuple[float, float]:
    """Return ``(azimuth, elevation)`` in degrees for a 3D direction."""
    x, y, z = (float(component) for component in direction)
    horizontal = math.hypot(x, y)
    azimuth = math.degrees(math.atan2(y, x)) if horizontal > 1.0e-12 else 0.0
    elevation = math.degrees(math.atan2(z, horizontal))
    return azimuth, elevation


def direction_from_angles(
    azimuth_deg: float, elevation_deg: float
) -> tuple[float, float, float]:
    """Return the unit direction for an azimuth/elevation pair in degrees."""
    azimuth = math.radians(float(azimuth_deg))
    elevation = math.radians(max(-89.0, min(89.0, float(elevation_deg))))
    horizontal = math.cos(elevation)
    return (
        horizontal * math.cos(azimuth),
        horizontal * math.sin(azimuth),
        math.sin(elevation),
    )


def nudge_aim_direction(
    direction: tuple[float, float, float],
    delta_x: float,
    delta_y: float,
    *,
    degrees_per_pixel: float = 0.5,
) -> tuple[float, float, float]:
    """Rotate an aim direction by a mouse drag (azimuth on X, elevation on Y)."""
    azimuth, elevation = direction_angles(direction)
    return direction_from_angles(
        azimuth + float(delta_x) * float(degrees_per_pixel),
        elevation + float(delta_y) * float(degrees_per_pixel),
    )


def nudge_size_mm(
    size_mm: float,
    delta_x: float,
    *,
    percent_per_pixel: float = 0.5,
) -> float:
    """Scale a Softbox size by a mouse drag, clamped to the UI range."""
    factor = max(1.0 + float(delta_x) * float(percent_per_pixel) / 100.0, 1.0e-3)
    return clamp_size_mm(max(float(size_mm), SIZE_MM_MIN) * factor)


GIZMO_SHAPE_LENGTH = 0.6


def gizmo_scale(model_size: float, *, fraction: float = 0.35) -> float:
    """Return the Gizmo handle scale for a model of ``model_size`` metres.

    The handle geometry is authored at ``GIZMO_SHAPE_LENGTH`` units; this maps
    it to a comfortable on-screen size (``fraction`` of the model) for both a
    30 mm earbud and a 2 m chair.
    """
    return max(float(model_size) * float(fraction) / GIZMO_SHAPE_LENGTH, 1.0e-4)


# Viewport framing after a preset is applied: the product fills roughly 60 % of
# the view height with the default 50 mm Studio perspective view (vertical FOV
# ~39.6°, visible height at distance d is ~0.72 d; two product spans with margin).
FRAME_DISTANCE_FACTOR = 2.2


def frame_view_distance(dims: tuple[float, float, float]) -> float:
    """Return the viewport camera distance that frames a model with extent ``dims``."""
    largest = max(float(value) for value in dims) if dims else 0.0
    return max(largest, 1.0e-4) * FRAME_DISTANCE_FACTOR

# Shader colour data for the ground and backdrop node trees (linear RGBA).
SHADER_WHITE = (1.0, 1.0, 1.0, 1.0)
SHADER_BLACK = (0.0, 0.0, 0.0, 1.0)

# Rec.709 luminance of linear RGB.
LUMINANCE_WEIGHTS = (0.2126, 0.7152, 0.0722)

# First colours of the Environment tab's Colour and Gradient backgrounds (linear).
BACKGROUND_COLOUR = (1.0, 1.0, 1.0)
BACKGROUND_GRADIENT_TOP = (0.35, 0.35, 0.35)

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Finish types and the starter Finishes library as pure data (Stage 03).

A *finish type* is a ``ShaderNodeTree`` node group named ``PL_Type_<Name>`` with a
small set of designer-facing **Basic** controls (at most six) and a collapsed
**Advanced** panel. This module holds the declarative specification that
``addon/plinth/ui/finish_builder.py`` turns into real node groups and
``bpy.types.Material`` data, plus the ~60 curated Finishes of the starter library.
Nothing here imports ``bpy``, so the rules (control counts, ranges, ids, catalogue
names, colour maths) are unit-tested without Blender.

Control kinds:

``colour``
    A colour socket (hex/RGB/HSV and the eyedropper come from Blender's own colour
    popup; see ``core/colour.py`` for the pure conversions).
``float``
    A bounded float socket with a unit subtype (``PERCENTAGE`` shows ``%``,
    ``COLOR_TEMPERATURE`` shows Kelvin, ``ANGLE`` shows degrees).
``toggle``
    A boolean socket, drawn as a checkbox.
``choice``
    A float socket holding an option index, drawn as a dropdown (for example
    brush direction linear/radial). The graph itself switches on the socket value,
    so changing it still only changes a socket default.
``preset``
    An inspector dropdown (for example the metal preset) that writes the default
    values of other Basic sockets from ``METAL_PRESETS``. It is listed as a Basic
    control but has no interface socket of its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MAX_BASIC_CONTROLS = 6
FINISH_TYPE_VERSION = 1
GROUP_PREFIX = "PL_Type_"
CATALOG_FILE = "blender_assets.cats.txt"
CATALOG_ROOT = "Finishes"

# Control kinds.
KIND_COLOUR = "colour"
KIND_FLOAT = "float"
KIND_TOGGLE = "toggle"
KIND_CHOICE = "choice"
KIND_PRESET = "preset"

# Socket types used by the builder for each kind.
SOCKET_FOR_KIND = {
    KIND_COLOUR: "NodeSocketColor",
    KIND_FLOAT: "NodeSocketFloat",
    KIND_TOGGLE: "NodeSocketBool",
    KIND_CHOICE: "NodeSocketFloat",
}

# Metadata keys stored on finish materials (``plinth_*`` custom properties).
KEY_FINISH_ID = "plinth_finish_id"
KEY_FINISH_NAME = "plinth_finish_name"
KEY_CATEGORY = "plinth_category"
KEY_CODES = "plinth_codes"
KEY_TYPE = "plinth_type"
KEY_TEXTURE = "plinth_texture"


@dataclass(frozen=True)
class Control:
    """One designer-facing control of a finish type."""

    key: str
    label: str
    kind: str
    default: Any
    socket: str = ""
    minimum: float = 0.0
    maximum: float = 1.0
    subtype: str = "NONE"
    choices: tuple[tuple[str, str], ...] = ()
    description: str = ""
    show_in_inspector: bool = True

    @property
    def is_socket(self) -> bool:
        return self.kind != KIND_PRESET


@dataclass(frozen=True)
class MetalPreset:
    """A physical conductor preset: linear F0 colour, gloss and grazing tint."""

    key: str
    label: str
    colour: tuple[float, float, float]
    gloss: float
    edge_tint: tuple[float, float, float]


# F0 reflectance colours are linear RGB (they are socket default values, not
# display colours). Gloss is the 0-100 designer value.
METAL_PRESETS: tuple[MetalPreset, ...] = (
    MetalPreset("aluminium", "Aluminium", (0.913, 0.921, 0.925), 88.0, (0.96, 0.97, 0.99)),
    MetalPreset("stainless", "Stainless", (0.727, 0.737, 0.741), 86.0, (0.94, 0.95, 0.96)),
    MetalPreset("chrome", "Chrome", (0.549, 0.556, 0.554), 98.0, (0.95, 0.96, 0.96)),
    MetalPreset("gold", "Gold", (1.000, 0.766, 0.336), 92.0, (1.00, 0.90, 0.72)),
    MetalPreset("copper", "Copper", (0.955, 0.638, 0.538), 90.0, (1.00, 0.86, 0.80)),
    MetalPreset("brass", "Brass", (0.910, 0.778, 0.423), 88.0, (1.00, 0.93, 0.76)),
    MetalPreset("titanium", "Titanium", (0.618, 0.601, 0.567), 80.0, (0.84, 0.83, 0.81)),
)
METAL_PRESET_BY_KEY = {preset.key: preset for preset in METAL_PRESETS}
CUSTOM_PRESET_KEY = "custom"
CUSTOM_PRESET_LABEL = "Custom"


@dataclass(frozen=True)
class FinishType:
    """A finish type: a node group with Basic and Advanced controls."""

    name: str
    label: str
    summary: str
    basic: tuple[Control, ...]
    advanced: tuple[Control, ...] = ()
    has_volume: bool = False

    @property
    def group(self) -> str:
        return GROUP_PREFIX + "".join(part.capitalize() for part in self.name.split("_"))

    @property
    def basic_sockets(self) -> tuple[Control, ...]:
        return tuple(control for control in self.basic if control.is_socket)

    @property
    def advanced_sockets(self) -> tuple[Control, ...]:
        return tuple(control for control in self.advanced if control.is_socket)

    @property
    def inspector_controls(self) -> tuple[Control, ...]:
        return tuple(control for control in self.basic if control.show_in_inspector)

    def control(self, key: str) -> Control | None:
        for control in (*self.basic, *self.advanced):
            if control.key == key:
                return control
        return None

    def control_for_socket(self, socket: str) -> Control | None:
        for control in (*self.basic, *self.advanced):
            if control.socket == socket:
                return control
        return None

def _control(
    key: str,
    label: str,
    kind: str,
    default: Any,
    *,
    socket: str | None = None,
    minimum: float = 0.0,
    maximum: float = 1.0,
    subtype: str = "NONE",
    choices: tuple[tuple[str, str], ...] = (),
    description: str = "",
    show_in_inspector: bool = True,
) -> Control:
    if socket is None:
        socket = label if kind != KIND_PRESET else ""
    return Control(
        key=key,
        label=label,
        kind=kind,
        default=default,
        socket=socket,
        minimum=minimum,
        maximum=maximum,
        subtype=subtype,
        choices=choices,
        description=description,
        show_in_inspector=show_in_inspector,
    )


def _percent(key: str, label: str, default: float, description: str = "") -> Control:
    return _control(
        key,
        label,
        KIND_FLOAT,
        default,
        minimum=0.0,
        maximum=100.0,
        subtype="PERCENTAGE",
        description=description,
    )


def _colour(
    key: str,
    label: str,
    rgb: tuple[float, float, float],
    description: str = "",
    *,
    show_in_inspector: bool = True,
) -> Control:
    return _control(
        key,
        label,
        KIND_COLOUR,
        (rgb[0], rgb[1], rgb[2], 1.0),
        subtype="COLOR",
        description=description,
        show_in_inspector=show_in_inspector,
    )


def _angle(key: str, label: str, default: float, description: str = "") -> Control:
    return _control(
        key,
        label,
        KIND_FLOAT,
        default,
        minimum=0.0,
        maximum=360.0,
        subtype="ANGLE",
        description=description,
    )


def _toggle(key: str, label: str, default: bool, description: str = "") -> Control:
    return _control(
        key,
        label,
        KIND_TOGGLE,
        bool(default),
        minimum=0.0,
        maximum=1.0,
        description=description,
    )


def _metal_preset_control(label: str = "Metal preset") -> Control:
    return _control(
        "preset",
        label,
        KIND_PRESET,
        METAL_PRESETS[0].key,
        choices=tuple((preset.key, preset.label) for preset in METAL_PRESETS),
        description="Physical conductor preset (F82): sets colour, gloss and edge tint",
    )


def _brush_direction_control() -> Control:
    return _control(
        "brush_direction",
        "Brush direction",
        KIND_CHOICE,
        0.0,
        minimum=0.0,
        maximum=1.0,
        choices=(("linear", "Linear"), ("radial", "Radial")),
        description="Direction of the brushed streaks: linear (parallel to Z) or radial about Z",
    )


_ALUMINIUM = METAL_PRESETS[0]

def _build_types() -> tuple[FinishType, ...]:
    plastic = FinishType(
        name="plastic",
        label="Plastic",
        summary="Moulded plastic: colour, gloss and an optional moulded texture",
        basic=(
            _colour("colour", "Colour", (0.80, 0.80, 0.78), "Plastic colour"),
            _percent("gloss", "Gloss", 70.0, "0 = matte, 100 = mirror"),
            _percent("texture_strength", "Texture strength", 0.0, "Moulded surface texture"),
        ),
        advanced=(
            _control("ior", "IOR", KIND_FLOAT, 1.46, minimum=1.0, maximum=2.0),
            _percent("specular", "Specular", 50.0, "Specular IOR level"),
            _percent("coat", "Coat", 0.0, "Clear coat weight"),
        ),
    )
    soft_touch = FinishType(
        name="soft_touch",
        label="Soft-touch",
        summary="Soft-touch coating: matte, velvety sheen",
        basic=(
            _colour("colour", "Colour", (0.10, 0.10, 0.10), "Coating colour"),
            _percent("softness", "Softness", 60.0, "How velvety and matte the surface feels"),
        ),
        advanced=(
            _percent("sheen", "Sheen", 50.0, "Sheen weight"),
            _percent("sheen_roughness", "Sheen roughness", 45.0),
            _control("ior", "IOR", KIND_FLOAT, 1.50, minimum=1.0, maximum=2.0),
        ),
    )
    clear_plastic = FinishType(
        name="clear_plastic",
        label="Clear plastic",
        summary="Clear or frosted transparent plastic with an absorption tint",
        basic=(
            _colour("tint", "Tint", (0.95, 0.97, 0.98), "Absorption tint"),
            _percent("clarity", "Clarity", 90.0, "How much light passes through"),
            _percent("gloss", "Gloss", 88.0, "0 = matte, 100 = mirror"),
        ),
        advanced=(
            _control("density", "Absorption density", KIND_FLOAT, 8.0, maximum=50.0),
            _control("ior", "IOR", KIND_FLOAT, 1.49, minimum=1.0, maximum=2.0),
            _percent("specular", "Specular", 50.0),
        ),
        has_volume=True,
    )
    translucent = FinishType(
        name="translucent",
        label="Translucent",
        summary="Light-scattering plastic that glows when backlit",
        basic=(
            _colour("colour", "Colour", (0.92, 0.92, 0.88), "Scattering colour"),
            _percent("pass_through", "Light pass-through", 95.0, "How much light scatters through"),
            _toggle("thin_wall", "Thin wall", True, "Treat thin walls as one translucent skin"),
        ),
        advanced=(
            _percent("anisotropy", "Scatter anisotropy", 0.0),
            _control("ior", "IOR", KIND_FLOAT, 1.45, minimum=1.0, maximum=2.0),
            _percent("sheen", "Sheen", 0.0),
        ),
    )
    rubber = FinishType(
        name="rubber",
        label="Rubber / TPU",
        summary="Rubber and TPU: soft satin-to-matte with a slight sheen",
        basic=(
            _colour("colour", "Colour", (0.02, 0.02, 0.022), "Rubber colour"),
            _percent("gloss", "Gloss", 15.0, "0 = matte, 100 = smooth (roughness 0.8 to 0.5)"),
        ),
        advanced=(
            _percent("sheen", "Sheen", 20.0, "Sheen weight"),
            _control("ior", "IOR", KIND_FLOAT, 1.52, minimum=1.0, maximum=2.0),
            _percent("specular", "Specular", 40.0),
        ),
    )
    metal = FinishType(
        name="metal",
        label="Metal",
        summary="Bare metal: physical conductor (F82) with gloss",
        basic=(
            _metal_preset_control(),
            _colour("colour", "Colour", _ALUMINIUM.colour, "Conductor F0 colour"),
            _percent("gloss", "Gloss", _ALUMINIUM.gloss, "0 = matte, 100 = mirror"),
        ),
        advanced=(
            _colour("edge_tint", "Edge tint", _ALUMINIUM.edge_tint, "F82 grazing-angle tint"),
            _angle("rotation", "Rotation", 0.0),
            _percent("anisotropy", "Anisotropy", 0.0, "Anisotropy of the highlights"),
        ),
    )
    brushed_metal = FinishType(
        name="brushed_metal",
        label="Brushed metal",
        summary="Anisotropic brushed metal: linear or radial streaks",
        basic=(
            _metal_preset_control(),
            _colour(
                "colour",
                "Colour",
                _ALUMINIUM.colour,
                "Conductor F0 colour ",
                show_in_inspector=False,
            ),
            _brush_direction_control(),
            _percent("brush_strength", "Brush strength", 100.0, "Anisotropy of the streaks"),
            _percent("gloss", "Gloss", 55.0, "0 = matte, 100 = mirror"),
        ),
        advanced=(
            _angle("rotation", "Rotation", 0.0),
            _percent("specular", "Specular", 50.0, "Specular IOR level"),
            _percent("coat", "Coat", 0.0, "Clear coat weight"),
        ),
    )
    anodised = FinishType(
        name="anodised",
        label="Anodised",
        summary="Anodised aluminium: coloured metal with a thin coat",
        basic=(
            _colour("colour", "Colour", (0.045, 0.14, 0.42), "Anodised colour"),
            _percent("gloss", "Gloss", 55.0, "0 = matte, 100 = satin polish"),
            _toggle("bead_blast", "Bead-blast", False, "Adds a fine bead-blasted micro texture"),
        ),
        advanced=(
            _percent("coat_weight", "Coat", 25.0, "Thin oxide coat weight"),
            _percent("coat_roughness", "Coat roughness", 35.0),
            _control("ior", "IOR", KIND_FLOAT, 1.50, minimum=1.0, maximum=2.0),
        ),
    )
    paint = FinishType(
        name="paint",
        label="Paint",
        summary="Painted metal or plastic: colour, gloss and clearcoat",
        basic=(
            _colour("colour", "Colour", (0.80, 0.80, 0.78), "Paint colour"),
            _percent("gloss", "Gloss", 85.0, "0 = matte, 100 = mirror"),
            _percent("clearcoat", "Clearcoat", 70.0, "Clear coat weight"),
        ),
        advanced=(
            _percent("coat_roughness", "Coat roughness", 5.0),
            _control("ior", "IOR", KIND_FLOAT, 1.50, minimum=1.0, maximum=2.0),
            _percent("specular", "Specular", 50.0),
        ),
    )
    metallic_paint = FinishType(
        name="metallic_paint",
        label="Metallic paint",
        summary="Metallic paint: flake sparkle under a smooth clearcoat",
        basic=(
            _colour("base_colour", "Base colour", (0.40, 0.40, 0.42), "Base paint colour"),
            _colour("flake_colour", "Flake colour", (0.85, 0.85, 0.88), "Metal flake colour"),
            _percent("flake_size", "Flake size", 50.0, "Size of the metal flakes"),
            _percent("flake_amount", "Flake amount", 45.0, "How many flakes are visible"),
            _percent("coat_gloss", "Clearcoat gloss", 90.0, "0 = matte coat, 100 = smooth coat"),
        ),
        advanced=(
            _percent("flake_roughness", "Flake roughness", 25.0),
            _percent("metallic", "Metallic", 70.0),
            _control("ior", "IOR", KIND_FLOAT, 1.50, minimum=1.0, maximum=2.0),
        ),
    )
    glass = FinishType(
        name="glass",
        label="Glass",
        summary="Refractive glass with an absorption tint",
        basic=(
            _colour("tint", "Tint", (0.98, 0.99, 0.99), "Glass tint and absorption colour"),
            _percent("frosted", "Frosted", 0.0, "Surface roughness: 0 = clear, 100 = frosted"),
            _control(
                "ior",
                "Refractive index",
                KIND_FLOAT,
                1.52,
                minimum=1.0,
                maximum=2.0,
                description="Refractive index (1.52 for soda-lime glass)",
            ),
        ),
        advanced=(
            _control("density", "Absorption density", KIND_FLOAT, 3.0, maximum=50.0),
            _percent("weight", "Weight", 100.0),
        ),
        has_volume=True,
    )
    emissive = FinishType(
        name="emissive",
        label="Emissive",
        summary="Light-emitting surface: LED colour or colour temperature",
        basic=(
            _colour("colour", "Colour", (1.0, 1.0, 1.0), "Emission colour"),
            _toggle("by_kelvin", "Colour by Kelvin", False, "Use colour temperature"),
            _control(
                "kelvin",
                "Kelvin",
                KIND_FLOAT,
                6500.0,
                minimum=1500.0,
                maximum=12000.0,
                subtype="COLOR_TEMPERATURE",
                description="Colour temperature in Kelvin",
            ),
            _percent("brightness", "Brightness", 100.0, "Emission brightness"),
        ),
        advanced=(
            _control("strength_scale", "Strength scale", KIND_FLOAT, 1.0, maximum=10.0),
        ),
    )
    return (
        plastic,
        soft_touch,
        clear_plastic,
        translucent,
        rubber,
        metal,
        brushed_metal,
        anodised,
        paint,
        metallic_paint,
        glass,
        emissive,
    )


FINISH_TYPES: tuple[FinishType, ...] = _build_types()
FINISH_TYPES_BY_NAME = {finish_type.name: finish_type for finish_type in FINISH_TYPES}
FINISH_TYPES_BY_GROUP = {finish_type.group: finish_type for finish_type in FINISH_TYPES}


def finish_type(name: str) -> FinishType:
    """Return the finish type with ``name`` (raises ``KeyError`` when unknown)."""
    return FINISH_TYPES_BY_NAME[name]


def finish_type_names() -> tuple[str, ...]:
    return tuple(finish_type.name for finish_type in FINISH_TYPES)


def group_name(name: str) -> str:
    return finish_type(name).group


def finish_type_for_group(group: str) -> FinishType | None:
    return FINISH_TYPES_BY_GROUP.get(group)


def finish_type_for_node_tree(node_tree) -> FinishType | None:
    """Return the finish type a node group implements, from its ``plinth_type`` tag."""
    if node_tree is None:
        return None
    name = ""
    try:
        name = str(node_tree.get("plinth_type", "") or "")
    except Exception:  # noqa: BLE001
        name = ""
    if not name:
        return finish_type_for_group(str(getattr(node_tree, "name", "")))
    return FINISH_TYPES_BY_NAME.get(name)


def type_defaults(name: str) -> dict[str, Any]:
    """Return ``{control key: default}`` for every Basic and Advanced control."""
    finish = finish_type(name)
    defaults: dict[str, Any] = {}
    for control in (*finish.basic, *finish.advanced):
        defaults[control.key] = control.default
    return defaults


def clamp_control_value(control: Control, value: Any) -> Any:
    """Clamp or coerce a value for ``control`` to what its socket accepts."""
    if control.kind == KIND_COLOUR:
        values = list(value) if isinstance(value, (list, tuple)) else [float(value)] * 3
        if len(values) == 3:
            values.append(1.0)
        return tuple(max(0.0, min(1.0, float(component))) for component in values[:4])
    if control.kind == KIND_TOGGLE:
        return bool(value)
    return max(float(control.minimum), min(float(control.maximum), float(value)))


def preset_socket_defaults(type_name: str, preset_key: str) -> dict[str, Any]:
    """Return the socket defaults a metal preset writes for ``type_name``."""
    finish = finish_type(type_name)
    preset = METAL_PRESET_BY_KEY.get(preset_key)
    if preset is None:
        return {}
    defaults: dict[str, Any] = {}
    colour = finish.control("colour")
    if colour is not None and colour.kind == KIND_COLOUR:
        defaults[colour.socket] = (preset.colour[0], preset.colour[1], preset.colour[2], 1.0)
    gloss = finish.control("gloss")
    if gloss is not None and gloss.kind == KIND_FLOAT:
        defaults[gloss.socket] = clamp_control_value(gloss, preset.gloss)
    edge = finish.control("edge_tint")
    if edge is not None and edge.kind == KIND_COLOUR:
        defaults[edge.socket] = (preset.edge_tint[0], preset.edge_tint[1], preset.edge_tint[2], 1.0)
    return defaults


def matching_preset(type_name: str, socket_values: dict[str, Any]) -> str:
    """Return the preset key whose metal matches ``socket_values``, else ``custom``.

    Only the conductor colour and grazing tint identify the metal: Gloss is its own Basic
    control, so a designer tuning the gloss of Aluminium still reads "Aluminium" (the starter
    library's brushed and bead-blasted aluminium finishes rely on this).
    """
    finish = finish_type(type_name)
    if not any(control.kind == KIND_PRESET for control in finish.basic):
        return ""
    gloss = finish.control("gloss")
    gloss_socket = gloss.socket if gloss is not None else ""
    for preset in METAL_PRESETS:
        wanted = preset_socket_defaults(type_name, preset.key)
        if not wanted:
            continue
        matches = True
        for socket, expected in wanted.items():
            if socket == gloss_socket:
                continue
            actual = socket_values.get(socket)
            if actual is None:
                matches = False
                break
            actual_rgb = list(actual)[:3]
            expected_rgb = list(expected)[:3]
            if any(
                abs(float(a) - float(b)) > 0.004
                for a, b in zip(actual_rgb, expected_rgb, strict=False)
            ):
                matches = False
                break
        if matches:
            return preset.key
    return CUSTOM_PRESET_KEY


# ---------------------------------------------------------------------------
# The starter Finishes library

CATEGORIES: tuple[str, ...] = (
    "Plastics",
    "Metals",
    "Rubber & TPU",
    "Paint",
    "Glass",
    "Emissive",
    "Textured",
)

# Stable catalogue UUIDs so regeneration keeps catalog links intact and diffable.
CATALOG_UUIDS: dict[str, str] = {
    "Plastics": "5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e01",
    "Metals": "5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e02",
    "Rubber & TPU": "5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e03",
    "Paint": "5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e04",
    "Glass": "5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e05",
    "Emissive": "5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e06",
    "Textured": "5c3d7a1e-6f0b-4d2a-9c41-1a2b3c4d5e07",
}


def catalog_path(category: str) -> str:
    return f"{CATALOG_ROOT}/{category}"


def catalog_uuid(category: str) -> str:
    return CATALOG_UUIDS[category]


def catalog_file_text() -> str:
    """Return the ``blender_assets.cats.txt`` definition for the Finishes library."""
    lines = [
        "# SPDX-FileCopyrightText: 2026 Plinth contributors",
        "# SPDX-License-Identifier: GPL-3.0-or-later",
        "# Generated by tools/build_finishes.py; do not edit by hand.",
        "#",
        "# This is an Asset Catalog Definition file for Blender.",
        "#",
        "# Empty lines and lines starting with `#` will be ignored.",
        "# The first non-ignored line should be the version indicator.",
        '# Other lines are of the format "UUID:catalog/path/for/assets:simple catalog name"',
        "",
        "VERSION 1",
        "",
    ]
    for category in CATEGORIES:
        lines.append(f"{catalog_uuid(category)}:{catalog_path(category)}:{category}")
    # The Lighting library lives in the same asset directory and shares this
    # catalog definition file (Stage 05).
    from . import lighting as lighting_core

    lines.extend(lighting_core.catalog_lines())
    lines.append("")
    return "\n".join(lines)


@dataclass(frozen=True)
class FinishSpec:
    """One Finish in the starter library."""

    id: str
    name: str
    category: str
    type: str
    params: dict[str, Any] = field(default_factory=dict)
    texture: str = ""
    codes: tuple[str, ...] = ()

    @property
    def finish_type(self) -> FinishType:
        return finish_type(self.type)

    def resolved_params(self) -> dict[str, Any]:
        """Return every control key, filling defaults for controls the spec omits.

        A metal ``preset`` named by the Finish writes its colour, gloss and edge tint
        into the other controls unless the Finish names those controls explicitly.
        A Finish that does not name a preset keeps the finish type's own defaults.
        """
        params = type_defaults(self.type)
        params.update(self.params)
        preset_key = self.params.get("preset")
        if isinstance(preset_key, str) and preset_key in METAL_PRESET_BY_KEY:
            written = preset_socket_defaults(self.type, preset_key)
            finish = self.finish_type
            for control in (*finish.basic, *finish.advanced):
                if control.socket in written and control.key not in self.params:
                    params[control.key] = written[control.socket]
        return params

    def socket_defaults(self) -> dict[str, Any]:
        """Return ``{group input socket name: default value}`` for this finish."""
        finish = self.finish_type
        params = self.resolved_params()
        values: dict[str, Any] = {}
        for control in (*finish.basic_sockets, *finish.advanced_sockets):
            if control.key in params:
                values[control.socket] = clamp_control_value(control, params[control.key])
        return values

    def description(self) -> str:
        return f"Plinth Finish · {self.category} · {self.finish_type.label}"


def _finish(
    finish_id: str,
    name: str,
    category: str,
    finish_type_name: str,
    **params: Any,
) -> FinishSpec:
    if category not in CATEGORIES:
        raise ValueError(f"unknown category {category!r} for {finish_id}")
    finish_type(finish_type_name)
    return FinishSpec(
        id=finish_id,
        name=name,
        category=category,
        type=finish_type_name,
        params=params,
    )


def _textured(
    finish_id: str,
    name: str,
    finish_type_name: str,
    texture: str,
    **params: Any,
) -> FinishSpec:
    spec = _finish(finish_id, name, "Textured", finish_type_name, **params)
    return FinishSpec(
        id=spec.id,
        name=spec.name,
        category=spec.category,
        type=spec.type,
        params=spec.params,
        texture=texture,
    )


def _build_library() -> tuple[FinishSpec, ...]:
    library: list[FinishSpec] = [
        # --- Plastics: gloss, satin and matte in black, white, grey and 4 colours ---
        _finish(
            "plastic_black_gloss",
            "Black Gloss Plastic",
            "Plastics",
            "plastic",
            colour=(0.012, 0.012, 0.013),
            gloss=92.0,
        ),
        _finish(
            "plastic_black_satin",
            "Black Satin Plastic",
            "Plastics",
            "plastic",
            colour=(0.012, 0.012, 0.013),
            gloss=55.0,
        ),
        _finish(
            "plastic_black_matte",
            "Black Matte Plastic",
            "Plastics",
            "plastic",
            colour=(0.014, 0.014, 0.015),
            gloss=12.0,
        ),
        _finish(
            "plastic_white_gloss",
            "White Gloss Plastic",
            "Plastics",
            "plastic",
            colour=(0.82, 0.82, 0.80),
            gloss=92.0,
        ),
        _finish(
            "plastic_white_satin",
            "White Satin Plastic",
            "Plastics",
            "plastic",
            colour=(0.82, 0.82, 0.80),
            gloss=55.0,
        ),
        _finish(
            "plastic_white_matte",
            "White Matte Plastic",
            "Plastics",
            "plastic",
            colour=(0.84, 0.84, 0.82),
            gloss=12.0,
        ),
        _finish(
            "plastic_grey_gloss",
            "Grey Gloss Plastic",
            "Plastics",
            "plastic",
            colour=(0.30, 0.31, 0.32),
            gloss=90.0,
        ),
        _finish(
            "plastic_grey_satin",
            "Grey Satin Plastic",
            "Plastics",
            "plastic",
            colour=(0.30, 0.31, 0.32),
            gloss=55.0,
        ),
        _finish(
            "plastic_grey_matte",
            "Grey Matte Plastic",
            "Plastics",
            "plastic",
            colour=(0.32, 0.33, 0.34),
            gloss=12.0,
        ),
        _finish(
            "plastic_red_gloss",
            "Red Gloss Plastic",
            "Plastics",
            "plastic",
            colour=(0.55, 0.02, 0.02),
            gloss=90.0,
        ),
        _finish(
            "plastic_blue_satin",
            "Blue Satin Plastic",
            "Plastics",
            "plastic",
            colour=(0.02, 0.11, 0.42),
            gloss=55.0,
        ),
        _finish(
            "plastic_green_matte",
            "Green Matte Plastic",
            "Plastics",
            "plastic",
            colour=(0.05, 0.22, 0.08),
            gloss=12.0,
        ),
        _finish(
            "plastic_yellow_gloss",
            "Yellow Gloss Plastic",
            "Plastics",
            "plastic",
            colour=(0.75, 0.52, 0.02),
            gloss=90.0,
        ),
        _finish(
            "plastic_textured_matte",
            "Textured Matte Plastic",
            "Plastics",
            "plastic",
            colour=(0.05, 0.05, 0.055),
            gloss=15.0,
            texture_strength=55.0,
        ),
        _finish(
            "soft_touch_black",
            "Black Soft-touch",
            "Plastics",
            "soft_touch",
            colour=(0.015, 0.015, 0.016),
            softness=70.0,
        ),
        _finish(
            "soft_touch_grey",
            "Grey Soft-touch",
            "Plastics",
            "soft_touch",
            colour=(0.22, 0.22, 0.23),
            softness=65.0,
        ),
        _finish(
            "clear_pc",
            "Clear PC",
            "Plastics",
            "clear_plastic",
            tint=(0.97, 0.98, 0.99),
            clarity=96.0,
            gloss=92.0,
        ),
        _finish(
            "frosted_pc",
            "Frosted PC",
            "Plastics",
            "clear_plastic",
            tint=(0.95, 0.96, 0.97),
            clarity=80.0,
            gloss=28.0,
        ),
        _finish(
            "translucent_white",
            "Translucent White",
            "Plastics",
            "translucent",
            colour=(0.90, 0.90, 0.88),
            pass_through=65.0,
            thin_wall=True,
        ),
        # --- Metals ---
        _finish("aluminium_polished", "Polished Aluminium", "Metals", "metal", preset="aluminium"),
        _finish(
            "aluminium_brushed",
            "Brushed Aluminium",
            "Metals",
            "brushed_metal",
            preset="aluminium",
            brush_direction=0.0,
            brush_strength=55.0,
            gloss=75.0,
        ),
        _finish(
            "aluminium_bead_blast",
            "Bead-blasted Aluminium",
            "Metals",
            "anodised",
            colour=(0.78, 0.79, 0.80),
            gloss=22.0,
            bead_blast=True,
            coat_weight=25.0,
        ),
        _finish("anodised_black", "Anodised Black", "Metals", "anodised",
                colour=(0.02, 0.02, 0.022), gloss=70.0),
        _finish("anodised_silver", "Anodised Silver", "Metals", "anodised",
                colour=(0.72, 0.73, 0.75), gloss=70.0),
        _finish("anodised_blue", "Anodised Blue", "Metals", "anodised",
                colour=(0.04, 0.12, 0.42), gloss=70.0),
        _finish("anodised_red", "Anodised Red", "Metals", "anodised",
                colour=(0.45, 0.02, 0.03), gloss=70.0),
        _finish("stainless_polished", "Polished Stainless", "Metals", "metal",
                preset="stainless", gloss=92.0),
        _finish(
            "stainless_brushed",
            "Brushed Stainless",
            "Metals",
            "brushed_metal",
            preset="stainless",
            brush_direction=0.0,
            brush_strength=60.0,
            gloss=72.0,
        ),
        _finish("chrome", "Chrome", "Metals", "metal", preset="chrome"),
        _finish("gold", "Gold", "Metals", "metal", preset="gold"),
        _finish("copper", "Copper", "Metals", "metal", preset="copper"),
        _finish("brass", "Brass", "Metals", "metal", preset="brass"),
        _finish("titanium", "Titanium", "Metals", "metal", preset="titanium"),
        _finish("gunmetal", "Gunmetal", "Metals", "metal", colour=(0.10, 0.11, 0.12), gloss=80.0),
        _finish(
            "steel_brushed_radial",
            "Radial-brushed Steel",
            "Metals",
            "brushed_metal",
            preset="stainless",
            brush_direction=1.0,
            brush_strength=65.0,
            gloss=70.0,
        ),
        # --- Rubber & TPU ---
        _finish("rubber_black", "Black Rubber", "Rubber & TPU", "rubber",
                colour=(0.015, 0.015, 0.016), gloss=10.0),
        _finish("rubber_grey", "Grey Rubber", "Rubber & TPU", "rubber",
                colour=(0.09, 0.09, 0.095), gloss=20.0),
        _finish("rubber_red", "Red Rubber", "Rubber & TPU", "rubber",
                colour=(0.35, 0.02, 0.02), gloss=25.0),
        _finish("rubber_blue", "Blue Rubber", "Rubber & TPU", "rubber",
                colour=(0.02, 0.07, 0.25), gloss=25.0),
        _finish("tpu_black_satin", "Black TPU Satin", "Rubber & TPU", "rubber",
                colour=(0.02, 0.02, 0.022), gloss=45.0),
        _finish("tpu_clear", "Clear TPU", "Rubber & TPU", "translucent",
                colour=(0.92, 0.93, 0.92), pass_through=80.0, thin_wall=True),
        # --- Paint ---
        _finish("paint_gloss_white", "Gloss White Paint", "Paint", "paint",
                colour=(0.85, 0.85, 0.83), gloss=88.0, clearcoat=75.0),
        _finish("paint_gloss_black", "Gloss Black Paint", "Paint", "paint",
                colour=(0.012, 0.012, 0.013), gloss=88.0, clearcoat=75.0),
        _finish("paint_gloss_red", "Gloss Red Paint", "Paint", "paint",
                colour=(0.50, 0.02, 0.02), gloss=88.0, clearcoat=70.0),
        _finish("paint_matte_white", "Matte White Paint", "Paint", "paint",
                colour=(0.86, 0.86, 0.84), gloss=15.0, clearcoat=0.0),
        _finish("paint_matte_grey", "Matte Grey Paint", "Paint", "paint",
                colour=(0.25, 0.26, 0.27), gloss=12.0, clearcoat=5.0),
        _finish("paint_matte_blue", "Matte Blue Paint", "Paint", "paint",
                colour=(0.03, 0.09, 0.30), gloss=15.0, clearcoat=0.0),
        _finish(
            "metallic_silver",
            "Metallic Silver Paint",
            "Paint",
            "metallic_paint",
            base_colour=(0.72, 0.73, 0.75),
            flake_colour=(0.90, 0.90, 0.92),
            flake_size=55.0,
            flake_amount=45.0,
            coat_gloss=90.0,
        ),
        _finish(
            "metallic_red",
            "Metallic Red Paint",
            "Paint",
            "metallic_paint",
            base_colour=(0.40, 0.02, 0.03),
            flake_colour=(0.85, 0.20, 0.10),
            flake_size=50.0,
            flake_amount=50.0,
            coat_gloss=90.0,
        ),
        _finish(
            "metallic_blue",
            "Metallic Blue Paint",
            "Paint",
            "metallic_paint",
            base_colour=(0.02, 0.08, 0.30),
            flake_colour=(0.30, 0.50, 0.90),
            flake_size=50.0,
            flake_amount=50.0,
            coat_gloss=90.0,
        ),
        _finish(
            "pearl_white",
            "Pearl White",
            "Paint",
            "metallic_paint",
            base_colour=(0.86, 0.85, 0.82),
            flake_colour=(0.95, 0.90, 0.85),
            flake_size=35.0,
            flake_amount=30.0,
            coat_gloss=95.0,
        ),
        # --- Glass ---
        _finish("glass_clear", "Clear Glass", "Glass", "glass",
                tint=(0.98, 0.99, 0.99), frosted=0.0, ior=1.52, density=2.0),
        _finish("glass_tinted", "Tinted Glass", "Glass", "glass",
                tint=(0.45, 0.70, 0.78), frosted=0.0, ior=1.52, density=12.0),
        _finish("glass_frosted", "Frosted Glass", "Glass", "glass",
                tint=(0.95, 0.97, 0.97), frosted=55.0, ior=1.52, density=3.0),
        _finish("glass_smoked", "Smoked Glass", "Glass", "glass",
                tint=(0.16, 0.17, 0.18), frosted=0.0, ior=1.52, density=28.0),
        _finish("glass_lens", "Lens Glass", "Glass", "glass",
                tint=(1.0, 1.0, 1.0), frosted=0.0, ior=1.60, density=0.0),
        # --- Emissive ---
        _finish("led_white", "LED White", "Emissive", "emissive",
                colour=(1.0, 1.0, 1.0), by_kelvin=False, brightness=90.0),
        _finish("warm_white", "Warm White LED", "Emissive", "emissive",
                by_kelvin=True, kelvin=3000.0, brightness=80.0),
        _finish("red_indicator", "Red Indicator", "Emissive", "emissive",
                colour=(1.0, 0.05, 0.05), by_kelvin=False, brightness=70.0),
        _finish("display_glow", "Display Glow", "Emissive", "emissive",
                colour=(0.55, 0.75, 1.0), by_kelvin=True, kelvin=8000.0, brightness=60.0),
        # --- Textured (CC0 Poly Haven textures, see assets/LICENSES.md) ---
        _textured("textured_denim", "Denim - Indigo", "soft_touch",
                  "denim_fabric_diff_1k.jpg", softness=60.0),
        _textured("textured_canvas", "Canvas - Natural", "soft_touch",
                  "fabric_pattern_05_col_01_1k.jpg", softness=50.0),
        _textured("textured_oak", "Oak - Natural", "plastic",
                  "wood_table_001_diff_1k.jpg", gloss=25.0, texture_strength=25.0),
        _textured("textured_walnut", "Walnut - Dark", "plastic",
                  "rosewood_veneer_02_diff_1k.jpg", gloss=30.0, texture_strength=20.0),
        _textured("textured_concrete", "Concrete - Grey", "plastic",
                  "concrete_floor_01_diff_1k.jpg", gloss=10.0, texture_strength=60.0),
        _textured("textured_rubber", "Grip Rubber", "rubber",
                  "rubber_tiles_diff_1k.jpg", gloss=15.0),
    ]
    return tuple(library)


FINISH_LIBRARY: tuple[FinishSpec, ...] = _build_library()
FINISH_LIBRARY_BY_ID = {spec.id: spec for spec in FINISH_LIBRARY}


def library_spec(finish_id: str) -> FinishSpec | None:
    return FINISH_LIBRARY_BY_ID.get(finish_id)


def library_counts() -> dict[str, int]:
    counts: dict[str, int] = {category: 0 for category in CATEGORIES}
    for spec in FINISH_LIBRARY:
        counts[spec.category] = counts.get(spec.category, 0) + 1
    return counts


def library_texture_files() -> tuple[str, ...]:
    files = {spec.texture for spec in FINISH_LIBRARY if spec.texture}
    return tuple(sorted(files))

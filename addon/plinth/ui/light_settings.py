# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lighting tab: presets and settings for how light is calculated.

Every control reads and writes ordinary Cycles data (bounces, caustics, path guiding, the
world's sampling map and the Ground's ray visibility), so stock Blender renders the same. The
user's own presets are a JSON file in Plinth's config folder, shared by every project.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import light_settings as core
from ..core import lighting as lighting_core
from . import icons, lighting_builder

_CUSTOM_PRESETS: dict[str, core.LightSettings] | None = None
_NONE_ITEM = ("NONE", "-", "No saved preset matches the settings below")
# Blender keeps only a pointer to dynamic enum strings, so they need a live reference.
_CUSTOM_ITEMS: list[tuple[str, str, str]] = [_NONE_ITEM]


def _studio_poll() -> bool:
    from . import studio_shell

    return bool(studio_shell.is_studio_mode())


# ---------------------------------------------------------------------------
# Scene values


def _ground(scene: Any) -> Any:
    """The Ground plane light can bounce off; the other two are overlays for the camera."""
    return lighting_builder.ground_objects(scene).get(lighting_core.GROUND_ROLE_SHADOW)


def read(scene: Any) -> core.LightSettings:
    """The scene's real settings."""
    cycles = scene.cycles
    world = scene.world
    quality = core.SHADOW_QUALITY_DEFAULT
    if world is not None and world.cycles.sampling_method == "MANUAL":
        quality = core.quality_from_resolution(world.cycles.sample_map_resolution)
    gi = int(cycles.diffuse_bounces) > 0
    ground = _ground(scene)
    return core.LightSettings(
        shadow_quality=quality,
        ground_illumination=ground is not None and bool(ground.visible_diffuse),
        ray_bounces=int(cycles.max_bounces),
        global_illumination=gi,
        gi_bounces=int(cycles.diffuse_bounces) if gi else 1,
        caustics=bool(cycles.caustics_reflective or cycles.caustics_refractive),
        technique=core.TECHNIQUE_INTERIOR if cycles.use_guiding else core.TECHNIQUE_PRODUCT,
    )


def active_preset(scene: Any) -> str:
    """Key of the built-in preset the scene's settings equal, or ``CUSTOM``."""
    return core.matching_preset(read(scene), has_ground=_ground(scene) is not None)


def write_shadow_quality(scene: Any, quality: int) -> None:
    if scene.world is not None:
        scene.world.cycles.sampling_method = "MANUAL"
        scene.world.cycles.sample_map_resolution = core.map_resolution(quality)


def write_ground_illumination(scene: Any, on: bool) -> None:
    ground = _ground(scene)
    if ground is not None:
        ground.visible_diffuse = bool(on)


def write_ray_bounces(scene: Any, bounces: int) -> None:
    cycles = scene.cycles
    cycles.max_bounces = int(bounces)
    cycles.glossy_bounces = int(bounces)
    cycles.transmission_bounces = int(bounces)
    cycles.transparent_max_bounces = max(core.TRANSPARENT_BOUNCES_MIN, int(bounces))


def write(scene: Any, settings: core.LightSettings) -> None:
    """Write every setting to the scene."""
    cycles = scene.cycles
    write_shadow_quality(scene, settings.shadow_quality)
    write_ground_illumination(scene, settings.ground_illumination)
    write_ray_bounces(scene, settings.ray_bounces)
    cycles.diffuse_bounces = settings.gi_bounces if settings.global_illumination else 0
    cycles.caustics_reflective = settings.caustics
    cycles.caustics_refractive = settings.caustics
    cycles.use_guiding = settings.technique == core.TECHNIQUE_INTERIOR


# ---------------------------------------------------------------------------
# The user's own presets


def _presets_path():
    from . import library

    return library.config_dir() / core.PRESETS_FILENAME


def custom_presets(*, reload: bool = False) -> dict[str, core.LightSettings]:
    global _CUSTOM_PRESETS
    if _CUSTOM_PRESETS is None or reload:
        path = _presets_path()
        _CUSTOM_PRESETS = (
            core.load_presets(path.read_text(encoding="utf-8")) if path.is_file() else {}
        )
    return _CUSTOM_PRESETS


def _store(presets: dict[str, core.LightSettings]) -> None:
    global _CUSTOM_PRESETS
    path = _presets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(core.dump_presets(presets), encoding="utf-8")
    _CUSTOM_PRESETS = presets


# ---------------------------------------------------------------------------
# Properties


_PRESET_ITEMS = (
    *((preset.key, preset.name, preset.description) for preset in core.PRESETS),
    (core.CUSTOM, "Custom", "Your own settings. Save them with the plus button to reuse them"),
)
_PRESET_KEYS = tuple(item[0] for item in _PRESET_ITEMS)


def _custom_items(_self: Any, _context: Any) -> list[tuple[str, str, str]]:
    items = [_NONE_ITEM]
    items += [(name, name, "Your own lighting preset") for name in custom_presets()]
    if items != _CUSTOM_ITEMS:
        _CUSTOM_ITEMS[:] = items
    return _CUSTOM_ITEMS


def _custom_get(self: Any) -> int:
    scene = self.id_data
    if active_preset(scene) != core.CUSTOM:
        return 0
    presets = custom_presets()
    name = core.matching_custom(read(scene), presets, has_ground=_ground(scene) is not None)
    return list(presets).index(name) + 1 if name else 0


def _custom_set(self: Any, value: int) -> None:
    presets = list(custom_presets().values())
    if 1 <= value <= len(presets):
        write(self.id_data, presets[value - 1])


def _gi_set(self: Any, value: bool) -> None:
    cycles = self.id_data.cycles
    if value and cycles.diffuse_bounces == 0:
        cycles.diffuse_bounces = core.LightSettings().gi_bounces
    elif not value:
        cycles.diffuse_bounces = 0


def _caustics_set(self: Any, value: bool) -> None:
    self.id_data.cycles.caustics_reflective = value
    self.id_data.cycles.caustics_refractive = value


_TECHNIQUE_KEYS = tuple(item[0] for item in core.TECHNIQUES)


def _preset_index(scene: Any) -> int:
    return _PRESET_KEYS.index(active_preset(scene))


def _preset_get(self: Any) -> int:
    return _preset_index(self.id_data)


def _preset_set(self: Any, value: int) -> None:
    if value < len(core.PRESETS):
        write(self.id_data, core.PRESETS[value].settings)
    elif custom_presets() and active_preset(self.id_data) != core.CUSTOM:
        write(self.id_data, next(iter(custom_presets().values())))


def _shadow_quality_get(self: Any) -> int:
    return read(self.id_data).shadow_quality


def _shadow_quality_set(self: Any, value: int) -> None:
    write_shadow_quality(self.id_data, value)


def _ground_illumination_get(self: Any) -> bool:
    return read(self.id_data).ground_illumination


def _ground_illumination_set(self: Any, value: bool) -> None:
    write_ground_illumination(self.id_data, value)


def _ray_bounces_get(self: Any) -> int:
    return int(self.id_data.cycles.max_bounces)


def _ray_bounces_set(self: Any, value: int) -> None:
    write_ray_bounces(self.id_data, value)


def _global_illumination_get(self: Any) -> bool:
    return self.id_data.cycles.diffuse_bounces > 0


def _gi_bounces_get(self: Any) -> int:
    return max(1, int(self.id_data.cycles.diffuse_bounces))


def _gi_bounces_set(self: Any, value: int) -> None:
    self.id_data.cycles.diffuse_bounces = value


def _caustics_get(self: Any) -> bool:
    return read(self.id_data).caustics


def _technique_get(self: Any) -> int:
    return _TECHNIQUE_KEYS.index(read(self.id_data).technique)


def _technique_set(self: Any, value: int) -> None:
    self.id_data.cycles.use_guiding = _TECHNIQUE_KEYS[value] == core.TECHNIQUE_INTERIOR


class PLINTH_PG_light_settings(bpy.types.PropertyGroup):
    """Views on the scene's Cycles settings; nothing is stored here."""

    preset: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Lighting preset",
        items=_PRESET_ITEMS,
        get=_preset_get,
        set=_preset_set,
    )
    custom: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Custom",
        description="Use one of your own lighting presets",
        items=_custom_items,
        get=_custom_get,
        set=_custom_set,
    )
    shadow_quality: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Shadow quality",
        description=(
            "How finely bright spots in the environment are sampled. "
            "Higher gives cleaner shadows and uses more memory"
        ),
        min=core.SHADOW_QUALITY_MIN,
        max=core.SHADOW_QUALITY_MAX,
        get=_shadow_quality_get,
        set=_shadow_quality_set,
    )
    ground_illumination: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Ground illumination",
        description="Let light bounce from the Ground onto the product",
        get=_ground_illumination_get,
        set=_ground_illumination_set,
    )
    ray_bounces: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Ray bounces",
        description="How often light may bounce. Raise it when glass looks black",
        min=core.RAY_BOUNCES_MIN,
        max=1024,
        soft_max=core.RAY_BOUNCES_MAX,
        get=_ray_bounces_get,
        set=_ray_bounces_set,
    )
    global_illumination: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Global illumination",
        description="Let light bounce between parts",
        get=_global_illumination_get,
        set=_gi_set,
    )
    gi_bounces: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Bounces",
        description="How often light bounces between matte surfaces",
        min=1,
        max=1024,
        soft_max=core.GI_BOUNCES_MAX,
        get=_gi_bounces_get,
        set=_gi_bounces_set,
    )
    caustics: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Caustics",
        description="Light focused by glass and polished metal. Slower and noisier",
        get=_caustics_get,
        set=_caustics_set,
    )
    technique: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Rendering technique",
        items=core.TECHNIQUES,
        get=_technique_get,
        set=_technique_set,
    )


# ---------------------------------------------------------------------------
# Operators


class PLINTH_OT_light_preset_add(bpy.types.Operator):
    """Save the settings below as your own lighting preset."""

    bl_idname = "plinth.light_preset_add"
    bl_label = "Save Lighting Preset"
    bl_description = "Save the settings below as your own preset, for use in any project"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Name", default="My lighting")  # type: ignore[valid-type]

    def invoke(self, context: Any, _event: Any):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def execute(self, context: Any):
        name = self.name.strip()
        if not name:
            self.report({"ERROR"}, "Give the preset a name")
            return {"CANCELLED"}
        try:
            _store({**custom_presets(reload=True), name: read(context.scene)})
        except OSError as exc:
            self.report({"ERROR"}, f"Could not save the preset: {exc}")
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_OT_light_preset_remove(bpy.types.Operator):
    """Delete the selected preset from the Custom list."""

    bl_idname = "plinth.light_preset_remove"
    bl_label = "Delete Lighting Preset"
    bl_description = "Delete this preset of yours. The scene's settings stay as they are"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return context.scene.plinth_light_settings.custom != "NONE"

    def invoke(self, context: Any, event: Any):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context: Any):
        name = context.scene.plinth_light_settings.custom
        presets = dict(custom_presets(reload=True))
        presets.pop(name, None)
        try:
            _store(presets)
        except OSError as exc:
            self.report({"ERROR"}, f"Could not delete the preset: {exc}")
            return {"CANCELLED"}
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Panels


class _LightingPanel:
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "render"

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return _studio_poll()


def _settings_column(layout: Any) -> Any:
    layout.use_property_split = True
    layout.use_property_decorate = False
    return layout.column()


class PLINTH_PT_light_presets(_LightingPanel, bpy.types.Panel):
    """The five presets, then the user's own."""

    bl_idname = "PLINTH_PT_light_presets"
    bl_label = "Lighting presets"
    bl_order = 0

    def draw(self, context: Any) -> None:
        layout = self.layout
        settings = context.scene.plinth_light_settings
        col = layout.column(align=True)
        for preset in core.PRESETS:
            col.prop_enum(settings, "preset", preset.key)
        row = layout.row(align=True)
        row.prop_enum(settings, "preset", core.CUSTOM)
        row.prop(settings, "custom", text="")
        row.operator("plinth.light_preset_add", text="", icon=icons.ADD)
        row.operator("plinth.light_preset_remove", text="", icon=icons.DELETE)


class PLINTH_PT_light_environment(_LightingPanel, bpy.types.Panel):
    bl_idname = "PLINTH_PT_light_environment"
    bl_label = "Environment lighting"
    bl_order = 2

    def draw(self, context: Any) -> None:
        col = _settings_column(self.layout)
        settings = context.scene.plinth_light_settings
        col.prop(settings, "shadow_quality", slider=True)
        row = col.row()
        row.active = _ground(context.scene) is not None
        row.prop(settings, "ground_illumination")


class PLINTH_PT_light_general(_LightingPanel, bpy.types.Panel):
    bl_idname = "PLINTH_PT_light_general"
    bl_label = "General lighting"
    bl_order = 4

    def draw(self, context: Any) -> None:
        col = _settings_column(self.layout)
        settings = context.scene.plinth_light_settings
        col.prop(settings, "ray_bounces", slider=True)
        col.prop(settings, "global_illumination")
        row = col.row()
        row.active = settings.global_illumination
        row.prop(settings, "gi_bounces", slider=True)
        col.prop(settings, "caustics")


class PLINTH_PT_light_technique(_LightingPanel, bpy.types.Panel):
    bl_idname = "PLINTH_PT_light_technique"
    bl_label = "Rendering technique"
    bl_order = 6

    def draw(self, context: Any) -> None:
        settings = context.scene.plinth_light_settings
        self.layout.row(align=True).prop(settings, "technique", expand=True)
        if settings.technique == core.TECHNIQUE_INTERIOR and context.scene.cycles.device == "GPU":
            self.layout.label(text="Interior needs the CPU; the GPU ignores it", icon=icons.INFO)


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_light_settings,
    PLINTH_OT_light_preset_add,
    PLINTH_OT_light_preset_remove,
    PLINTH_PT_light_presets,
    PLINTH_PT_light_environment,
    PLINTH_PT_light_general,
    PLINTH_PT_light_technique,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_light_settings = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_light_settings
    )


def unregister() -> None:
    if hasattr(bpy.types.Scene, "plinth_light_settings"):
        del bpy.types.Scene.plinth_light_settings
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

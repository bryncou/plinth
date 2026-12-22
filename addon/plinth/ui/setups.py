# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Setups: the camera, lighting, image style, model sets and materials, saved together.

The setup that shows is the scene itself. Choosing another one writes what it keeps to ordinary
Blender data, so stock Blender always renders the setup that shows. A setup comes back exactly
as it was saved: saving one, or changing the scene, never changes another.

Everything a setup needs is reachable from the scene, and :func:`apply` works on the scene it
is given, so a background Blender can render a setup from a copy of the file.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import bpy

from ..core import camera as camera_core
from ..core import image_styles as styles_core
from . import (
    camera_builder,
    camera_tab,
    drop_adapter,
    icons,
    image_styles,
    lighting_builder,
    model_sets,
    multi_material,
    part_slots,
    plinth_props,
    setup_lighting,
)

NEW_SETUP_NAME = "Setup"
READ_ONLY_MESSAGE = "This file was saved by a newer Plinth, so its setups can't be changed"


def _studio_poll() -> bool:
    from . import studio_shell

    return bool(studio_shell.is_studio_mode())


def _new_uid() -> str:
    return uuid.uuid4().hex


# ---------------------------------------------------------------------------
# Camera


def _view_of(camera: Any, scene: Any) -> dict[str, Any]:
    return camera_builder.camera_state(camera, scene)


def _shows_another_view(scene: Any, item: Any, camera: Any) -> Any:
    """Another setup that uses ``camera`` with a different view, or ``None``."""
    view = _view_of(camera, scene)
    for other in saved(scene):
        if other.uid == item.uid or other.camera != camera:
            continue
        if not camera_core.snapshot_matches(view, styles_core.load_look(other.view)["state"]):
            return other
    return None


def _save_camera(scene: Any, item: Any) -> None:
    """Keep the view, with a camera of its own when the current one is needed elsewhere.

    The Free Camera is for looking around, and a camera another setup uses with a different
    view goes back to that view, so each camera in the list stays one picture.
    """
    camera = scene.camera
    if camera is None:
        item.camera = None
        item.view = ""
        return
    other = _shows_another_view(scene, item, camera)
    if camera_builder.is_free_camera(camera) or other is not None:
        with _kept_selection():
            own = camera_builder.add_camera(scene)
        if other is not None:
            view = styles_core.load_look(other.view)["state"]
            camera_builder.write_camera_state(camera, view)
        camera = own
    camera_builder.save_camera(camera, scene)
    item.camera = camera
    item.view = styles_core.dump_look({"name": camera.name, "state": _view_of(camera, scene)})


def _camera_differs(scene: Any, item: Any) -> bool:
    if scene.camera != item.camera:
        return True
    if scene.camera is None:
        return False
    view = styles_core.load_look(item.view)["state"]
    return not camera_core.snapshot_matches(_view_of(scene.camera, scene), view)


def _apply_camera(scene: Any, item: Any) -> None:
    if not item.view:
        return
    kept = styles_core.load_look(item.view)
    camera = item.camera
    if camera is None:
        camera = bpy.data.objects.new(kept["name"], bpy.data.cameras.new(kept["name"]))
        camera[camera_core.KEY_NAMED] = True
        item.camera = camera
    if scene.objects.get(camera.name) != camera:  # It was deleted from the scene.
        camera_builder.cameras_collection(scene).objects.link(camera)
    scene.camera = camera
    camera_builder.write_camera_state(camera, kept["state"])
    camera_builder.save_camera(camera, scene)


# ---------------------------------------------------------------------------
# Lighting


def _save_lighting(scene: Any, item: Any) -> None:
    item.lighting = styles_core.dump_look(setup_lighting.keep(scene, item))


def _lighting_differs(scene: Any, item: Any) -> bool:
    return setup_lighting.differs(scene, item, styles_core.load_look(item.lighting))


def _apply_lighting(scene: Any, item: Any) -> None:
    setup_lighting.apply(scene, item, styles_core.load_look(item.lighting))


# ---------------------------------------------------------------------------
# Image style


def _save_image(scene: Any, item: Any) -> None:
    style = image_styles.ensure_style(scene)
    style.uid = style.uid or _new_uid()
    look = image_styles.read_look(scene)
    item.image = styles_core.dump_look({"uid": style.uid, "name": style.name, "look": look})


def _image_differs(scene: Any, item: Any) -> bool:
    kept = styles_core.load_look(item.image)
    style = image_styles.active_style(scene)
    if style is None or style.uid != kept["uid"]:
        return True
    return not camera_core.snapshot_matches(image_styles.read_look(scene), kept["look"])


def _apply_image(scene: Any, item: Any) -> None:
    kept = styles_core.load_look(item.image)
    styles = scene.plinth_image_styles.styles
    uids = [style.uid for style in styles]
    if kept["uid"] not in uids:  # The style was deleted.
        style = styles.add()
        style.uid = kept["uid"]
        style.name = kept["name"]
        style.look = styles_core.dump_look(kept["look"])
        uids.append(kept["uid"])
    image_styles.select_style(scene, uids.index(kept["uid"]))
    if not camera_core.snapshot_matches(image_styles.read_look(scene), kept["look"]):
        image_styles.write_look(scene, kept["look"])


# ---------------------------------------------------------------------------
# Model sets


def _save_model_sets(scene: Any, item: Any) -> None:
    item.model_sets.clear()
    for collection in model_sets.model_sets(scene):
        entry = item.model_sets.add()
        entry.collection = collection
        entry.shown = model_sets.is_shown(collection)
    item.active_model_set = model_sets.active_set(scene)


def _wanted_model_sets(scene: Any, item: Any) -> dict[Any, bool]:
    """Whether each model set shows in this setup. One added since then doesn't."""
    kept = {entry.collection: entry.shown for entry in item.model_sets if entry.collection}
    if not any(kept.values()):  # Nothing left to show: leave the product as it is.
        return {}
    return {
        collection: kept.get(collection, collection.plinth_model_set.always_visible)
        for collection in model_sets.model_sets(scene)
    }


def _model_sets_differ(scene: Any, item: Any) -> bool:
    return any(
        model_sets.is_shown(collection) != shown
        for collection, shown in _wanted_model_sets(scene, item).items()
    )


def _apply_model_sets(scene: Any, item: Any) -> None:
    for collection, shown in _wanted_model_sets(scene, item).items():
        model_sets.set_shown(collection, shown)
    if item.active_model_set is not None:
        scene.plinth_model_sets.active = item.active_model_set


# ---------------------------------------------------------------------------
# Materials


def _chosen_alternatives(scene: Any) -> list[Any]:
    """The alternative in use of every multi-material, where it is only one."""
    used = {slot.material for obj in scene.objects for slot in obj.material_slots}
    chosen = []
    for group in scene.plinth_multi_materials:
        in_use = [entry.material for entry in group.items if entry.material in used]
        if len(in_use) == 1:
            chosen.append(in_use[0])
    return chosen


def _save_materials(scene: Any, item: Any) -> None:
    item.slots.clear()
    for part in lighting_builder.model_mesh_objects(scene):
        for index, material in enumerate(part_slots.slot_materials(part)):
            if material is None:
                continue
            entry = item.slots.add()
            entry.part = part
            entry.slot = index
            entry.material = material
    item.alternatives.clear()
    for material in _chosen_alternatives(scene):
        item.alternatives.add().material = material


def _slots_to_change(scene: Any, item: Any) -> list[tuple[Any, int, Any]]:
    """Part, slot and material for every slot that has another material now."""
    changes = []
    in_scene = set(scene.objects)
    for entry in item.slots:
        part, material = entry.part, entry.material
        if material is None or part not in in_scene:
            continue
        slots = part.material_slots
        if entry.slot < len(slots) and slots[entry.slot].material != material:
            changes.append((part, entry.slot, material))
    return changes


def _materials_differ(scene: Any, item: Any) -> bool:
    return bool(_slots_to_change(scene, item))


def _apply_materials(scene: Any, item: Any) -> None:
    # The alternatives first: they also reach parts that were added after saving.
    for entry in item.alternatives:
        group = multi_material.find_set(scene, entry.material)
        for other in group.items if group is not None else ():
            if other.material is not None and other.material != entry.material:
                multi_material.replace_in_scene(scene, other.material, entry.material)
    for part, index, material in _slots_to_change(scene, item):
        part_slots.assign(part, index, material)


# ---------------------------------------------------------------------------
# Setups


@dataclass(frozen=True)
class _Aspect:
    label: str
    save: Callable[[Any, Any], None]
    differs: Callable[[Any, Any], bool]
    apply: Callable[[Any, Any], None]


CAMERA = _Aspect("Camera", _save_camera, _camera_differs, _apply_camera)
# In the order they are applied: the image controls live in the light mix's node tree.
ASPECTS = (
    _Aspect("Model sets", _save_model_sets, _model_sets_differ, _apply_model_sets),
    _Aspect("Lighting", _save_lighting, _lighting_differs, _apply_lighting),
    _Aspect("Image style", _save_image, _image_differs, _apply_image),
    _Aspect("Materials", _save_materials, _materials_differ, _apply_materials),
    CAMERA,
)


@contextmanager
def _kept_selection() -> Iterator[None]:
    """Keep the picked parts: adding a camera picks the camera."""
    layer = bpy.context.view_layer
    active = layer.objects.active
    selected = [obj for obj in layer.objects if obj.select_get()]
    try:
        yield
    finally:
        for obj in layer.objects:
            obj.select_set(obj in selected)
        layer.objects.active = active


def saved(scene: Any) -> list[Any]:
    """The setups of ``scene``, in the order of the list."""
    return list(scene.plinth_setups.items)


def find(scene: Any, uid: str) -> Any:
    return next((item for item in saved(scene) if item.uid == uid), None)


def active(scene: Any) -> Any:
    """The setup that was chosen last, or ``None``."""
    return find(scene, scene.plinth_setups.active)


def changes(scene: Any, item: Any) -> list[str]:
    """What the scene shows differently from ``item``, as labels."""
    return [aspect.label for aspect in ASPECTS if aspect.differs(scene, item)]


def is_changed(scene: Any, item: Any) -> bool:
    return any(aspect.differs(scene, item) for aspect in ASPECTS)


def missing(item: Any) -> list[str]:
    """What ``item`` can't bring back because it was deleted from the file."""
    materials = sum(1 for entry in item.slots if entry.part is not None and not entry.material)
    sets = sum(1 for entry in item.model_sets if entry.shown and entry.collection is None)
    found = []
    if sets:
        found.append("1 model set" if sets == 1 else f"{sets} model sets")
    if materials:
        found.append("1 material" if materials == 1 else f"{materials} materials")
    return found


def save(scene: Any, item: Any) -> None:
    """Make ``item`` what the scene shows now."""
    for aspect in ASPECTS:
        aspect.save(scene, item)


def save_to_all(scene: Any) -> list[str]:
    """Put what changed since the active setup was saved in every setup, but not the camera."""
    item = active(scene)
    changed = [
        aspect for aspect in ASPECTS if aspect is not CAMERA and aspect.differs(scene, item)
    ]
    for aspect in changed:
        for target in saved(scene):
            aspect.save(scene, target)
    return [aspect.label for aspect in changed]


def add(scene: Any, name: str = "") -> Any:
    """Save what the scene shows as a new setup."""
    settings = scene.plinth_setups
    item = settings.items.add()
    item.uid = _new_uid()
    item.name = name or f"{NEW_SETUP_NAME} 1"
    save(scene, item)
    settings.active = item.uid
    return item


def delete(scene: Any, item: Any) -> None:
    """Delete a setup. The scene, its cameras and its materials stay as they are."""
    setup_lighting.forget(item)
    settings = scene.plinth_setups
    settings.items.remove(settings.items.find(item.name))


def apply(scene: Any, item: Any) -> list[str]:
    """Show ``item``; returns what is missing because it was deleted from the file."""
    for layer in scene.view_layers:
        layer.update()
    # The library's drop handler must not take the new materials and lights for a drop.
    previous = drop_adapter.begin_internal_drop()
    try:
        for aspect in ASPECTS:
            if aspect.differs(scene, item):
                aspect.apply(scene, item)
    finally:
        drop_adapter.end_internal_drop(previous=previous)
    scene.plinth_setups.active = item.uid
    return missing(item)


def show(scene: Any, item: Any) -> list[str]:
    """Show ``item`` in the Studio: apply it and look through its camera."""
    lost = apply(scene, item)
    space = camera_tab.studio_centre_space()
    if space is not None and scene.camera is not None:
        space.region_3d.view_perspective = "CAMERA"
    return lost


# ---------------------------------------------------------------------------
# Keeping the panel up to date

_REDRAW_DELAY = 0.2
_LAST_CHANGES: list[str] = []


def _redraw_when_changed() -> None:
    """Redraw the panel when what it says about changes is out of date.

    The Properties editor doesn't redraw for a camera or light that is moved in the view.
    """
    scene = bpy.context.scene
    item = active(scene)
    found = changes(scene, item) if item is not None else []
    if found == _LAST_CHANGES:
        return
    _LAST_CHANGES[:] = found
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "PROPERTIES":
                area.tag_redraw()


@bpy.app.handlers.persistent
def _on_depsgraph_update(scene: Any, *_args: Any) -> None:
    if bpy.app.background or not scene.plinth_setups.active:
        return
    # Comparing on every step of a drag would slow the view down.
    if not bpy.app.timers.is_registered(_redraw_when_changed):
        bpy.app.timers.register(_redraw_when_changed, first_interval=_REDRAW_DELAY)


# ---------------------------------------------------------------------------
# Properties


def _unique_name(self: Any, value: str, _current: str, _is_set: bool) -> str:
    taken = {
        item.name for item in saved(self.id_data) if item.as_pointer() != self.as_pointer()
    }
    return styles_core.unique_name(value, taken, NEW_SETUP_NAME)


def _index_get(self: Any) -> int:
    uids = [item.uid for item in self.items]
    return uids.index(self.active) if self.active in uids else -1


def _index_set(self: Any, value: int) -> None:
    # The click that starts a rename must not undo changes to the setup that shows.
    if 0 <= value < len(self.items) and self.items[value].uid != self.active:
        show(self.id_data, self.items[value])


class PLINTH_PG_setup_model_set(bpy.types.PropertyGroup):
    collection: bpy.props.PointerProperty(type=bpy.types.Collection)  # type: ignore[valid-type]
    shown: bpy.props.BoolProperty()  # type: ignore[valid-type]


class PLINTH_PG_setup_slot(bpy.types.PropertyGroup):
    part: bpy.props.PointerProperty(type=bpy.types.Object)  # type: ignore[valid-type]
    slot: bpy.props.IntProperty()  # type: ignore[valid-type]
    material: bpy.props.PointerProperty(type=bpy.types.Material)  # type: ignore[valid-type]


class PLINTH_PG_setup_alternative(bpy.types.PropertyGroup):
    material: bpy.props.PointerProperty(type=bpy.types.Material)  # type: ignore[valid-type]


class PLINTH_PG_setup(bpy.types.PropertyGroup):
    """One setup. The texts are JSON; the ``_copy`` data is hidden and belongs to the setup."""

    name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Name", set_transform=_unique_name
    )
    uid: bpy.props.StringProperty()  # type: ignore[valid-type]
    camera: bpy.props.PointerProperty(type=bpy.types.Object)  # type: ignore[valid-type]
    view: bpy.props.StringProperty()  # type: ignore[valid-type]
    environment: bpy.props.PointerProperty(type=bpy.types.World)  # type: ignore[valid-type]
    environment_copy: bpy.props.PointerProperty(type=bpy.types.World)  # type: ignore[valid-type]
    light_mix: bpy.props.PointerProperty(type=bpy.types.NodeTree)  # type: ignore[valid-type]
    lighting: bpy.props.StringProperty()  # type: ignore[valid-type]
    image: bpy.props.StringProperty()  # type: ignore[valid-type]
    model_sets: bpy.props.CollectionProperty(type=PLINTH_PG_setup_model_set)  # type: ignore[valid-type]
    active_model_set: bpy.props.PointerProperty(type=bpy.types.Collection)  # type: ignore[valid-type]
    slots: bpy.props.CollectionProperty(type=PLINTH_PG_setup_slot)  # type: ignore[valid-type]
    alternatives: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        type=PLINTH_PG_setup_alternative
    )


class PLINTH_PG_setups(bpy.types.PropertyGroup):
    items: bpy.props.CollectionProperty(type=PLINTH_PG_setup)  # type: ignore[valid-type]
    active: bpy.props.StringProperty()  # type: ignore[valid-type]
    index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Setup",
        description="Switch to this setup",
        get=_index_get,
        set=_index_set,
    )


# ---------------------------------------------------------------------------
# Operators


class _SetupOperator:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        if plinth_props.scene_is_read_only(context.scene):
            cls.poll_message_set(READ_ONLY_MESSAGE)  # type: ignore[attr-defined]
            return False
        return True


class _ActiveSetupOperator(_SetupOperator):
    @classmethod
    def poll(cls, context: Any) -> bool:
        if active(context.scene) is None:
            cls.poll_message_set("Choose a setup first")  # type: ignore[attr-defined]
            return False
        return super().poll(context)


class PLINTH_OT_setup_add(_SetupOperator, bpy.types.Operator):
    """Save the camera, lighting, image style, model sets and materials as a new setup"""

    bl_idname = "plinth.setup_add"
    bl_label = "Save Setup"

    def execute(self, context: Any):
        plinth_props.ensure_scene_metadata(context.scene)
        add(context.scene)
        return {"FINISHED"}


class PLINTH_OT_setup_delete(_ActiveSetupOperator, bpy.types.Operator):
    """Delete this setup. The picture, its cameras and its materials stay as they are"""

    bl_idname = "plinth.setup_delete"
    bl_label = "Delete Setup"

    def execute(self, context: Any):
        delete(context.scene, active(context.scene))
        return {"FINISHED"}


class PLINTH_OT_setup_save(_ActiveSetupOperator, bpy.types.Operator):
    """Save the changes in this setup. The other setups stay as they are"""

    bl_idname = "plinth.setup_save"
    bl_label = "Save"

    def execute(self, context: Any):
        save(context.scene, active(context.scene))
        return {"FINISHED"}


class PLINTH_OT_setup_save_all(_ActiveSetupOperator, bpy.types.Operator):
    """Save the changes in every setup. Each setup keeps its own camera"""

    bl_idname = "plinth.setup_save_all"
    bl_label = "Save to All"

    def execute(self, context: Any):
        labels = save_to_all(context.scene)
        if not labels:
            self.report({"INFO"}, "Only the camera changed, and each setup keeps its own")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Saved to all setups: {', '.join(labels)}")
        return {"FINISHED"}


class PLINTH_OT_setup_reset(_ActiveSetupOperator, bpy.types.Operator):
    """Go back to this setup as it was saved"""

    bl_idname = "plinth.setup_reset"
    bl_label = "Go Back"

    def execute(self, context: Any):
        show(context.scene, active(context.scene))
        return {"FINISHED"}


class PLINTH_OT_setup_move(_ActiveSetupOperator, bpy.types.Operator):
    """Move this setup in the list"""

    bl_idname = "plinth.setup_move"
    bl_label = "Move Setup"

    step: bpy.props.IntProperty(default=1)  # type: ignore[valid-type]

    def execute(self, context: Any):
        settings = context.scene.plinth_setups
        index = settings.index
        target = index + self.step
        if not 0 <= target < len(settings.items):
            return {"CANCELLED"}
        settings.items.move(index, target)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Panel


class PLINTH_UL_setups(bpy.types.UIList):
    bl_idname = "PLINTH_UL_setups"

    def draw_item(
        self,
        _context: Any,
        layout: Any,
        _data: Any,
        item: Any,
        _icon: int,
        _active_data: Any,
        _active_property: str,
        _index: int = 0,
        _flt_flag: int = 0,
    ) -> None:
        layout.prop(item, "name", text="", emboss=False, icon=icons.SETUP)


class _SetupsPanel:
    bl_label = "Setups"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_order = 0

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout  # type: ignore[attr-defined]
        scene = context.scene
        settings = scene.plinth_setups
        layout.enabled = not plinth_props.scene_is_read_only(scene)
        if not settings.items:
            layout.operator(PLINTH_OT_setup_add.bl_idname, icon=icons.ADD)
            return
        row = layout.row()
        row.template_list("PLINTH_UL_setups", "", settings, "items", settings, "index", rows=4)
        col = row.column(align=True)
        col.operator(PLINTH_OT_setup_add.bl_idname, text="", icon=icons.ADD)
        col.operator(PLINTH_OT_setup_delete.bl_idname, text="", icon=icons.DELETE)
        col.separator()
        col.operator(PLINTH_OT_setup_move.bl_idname, text="", icon=icons.MOVE_UP).step = -1
        col.operator(PLINTH_OT_setup_move.bl_idname, text="", icon=icons.MOVE_DOWN).step = 1
        item = active(scene)
        if item is None:
            return
        lost = missing(item)
        if lost:
            layout.label(text=f"Deleted since: {', '.join(lost)}", icon=icons.WARNING)
        changed = changes(scene, item)
        if not changed:
            return
        layout.label(text=f"Changed: {', '.join(changed)}", icon=icons.INFO)
        row = layout.row(align=True)
        row.operator(PLINTH_OT_setup_save.bl_idname, icon=icons.SAVE)
        if len(settings.items) > 1 and changed != [CAMERA.label]:
            row.operator(PLINTH_OT_setup_save_all.bl_idname, icon=icons.SAVE_ALL)
        row.operator(PLINTH_OT_setup_reset.bl_idname, icon=icons.RESET)


class PLINTH_PT_setups_object(_SetupsPanel, bpy.types.Panel):
    bl_idname = "PLINTH_PT_setups_object"
    bl_context = "object"


class PLINTH_PT_setups_scene(_SetupsPanel, bpy.types.Panel):
    """The same panel while nothing is selected."""

    bl_idname = "PLINTH_PT_setups_scene"
    bl_context = "scene"


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_setup_model_set,
    PLINTH_PG_setup_slot,
    PLINTH_PG_setup_alternative,
    PLINTH_PG_setup,
    PLINTH_PG_setups,
    PLINTH_OT_setup_add,
    PLINTH_OT_setup_delete,
    PLINTH_OT_setup_save,
    PLINTH_OT_setup_save_all,
    PLINTH_OT_setup_reset,
    PLINTH_OT_setup_move,
    PLINTH_UL_setups,
    PLINTH_PT_setups_object,
    PLINTH_PT_setups_scene,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_setups = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_setups
    )
    handlers = bpy.app.handlers.depsgraph_update_post
    if _on_depsgraph_update not in handlers:
        handlers.append(_on_depsgraph_update)


def unregister() -> None:
    handlers = bpy.app.handlers.depsgraph_update_post
    if _on_depsgraph_update in handlers:
        handlers.remove(_on_depsgraph_update)
    if bpy.app.timers.is_registered(_redraw_when_changed):
        bpy.app.timers.unregister(_redraw_when_changed)
    if hasattr(bpy.types.Scene, "plinth_setups"):
        del bpy.types.Scene.plinth_setups
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

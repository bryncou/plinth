# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Model sets: versions or layouts of the product, shown one at a time.

A model set is an ordinary top-level collection. Showing or hiding a set is the collection's
own viewport and render visibility, locking it is the collection's "Disable Selection", and
its thumbnail is the collection's own preview, so stock Blender shows and renders the same.
Copied parts share their mesh with the original but own their material slots.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import bpy

from . import icons, part_slots, scene_collections

THUMBNAIL_PX = 256
THUMBNAIL_SAMPLES = 32

CONTENT_COPY = "COPY"
CONTENT_SELECTED = "SELECTED"
CONTENT_EMPTY = "EMPTY"


def _studio_poll() -> bool:
    from . import studio_shell

    return bool(studio_shell.is_studio_mode())


# ---------------------------------------------------------------------------
# Reading


def is_model_set(collection: Any) -> bool:
    return bool(
        collection.plinth_model_set.is_set or collection.name == scene_collections.MODEL_NAME
    )


def model_sets(scene: Any) -> list[Any]:
    return [item for item in scene.collection.children if is_model_set(item)]


def active_set(scene: Any) -> Any:
    """The set that new parts go to: the chosen one, else the first."""
    sets = model_sets(scene)
    chosen = scene.plinth_model_sets.active
    if chosen in sets:
        return chosen
    return sets[0] if sets else None


def is_shown(collection: Any) -> bool:
    return not collection.hide_render


def set_shown(collection: Any, shown: bool) -> None:
    collection.hide_viewport = not shown
    collection.hide_render = not shown


def is_isolated(scene: Any, collection: Any) -> bool:
    """Whether ``collection`` is the only set showing, apart from the always visible ones."""
    return is_shown(collection) and not any(
        is_shown(item) and not item.plinth_model_set.always_visible
        for item in model_sets(scene)
        if item != collection
    )


def isolate(scene: Any, collection: Any) -> None:
    for item in model_sets(scene):
        set_shown(item, item == collection or item.plinth_model_set.always_visible)


# ---------------------------------------------------------------------------
# Adding and deleting


def copy_objects(objects: Iterable[Any], target: Any) -> list[Any]:
    """Copy ``objects`` into ``target``, keeping their place and the parenting among them."""
    originals = list(objects)
    copies = {obj: obj.copy() for obj in originals}
    for obj, copy in copies.items():
        target.objects.link(copy)
        if obj.parent in copies:
            inverse = obj.matrix_parent_inverse.copy()
            copy.parent = copies[obj.parent]
            copy.matrix_parent_inverse = inverse
    # The copies share their meshes, so a material dropped on one must stay on that one.
    part_slots.own_slots([*originals, *copies.values()])
    return list(copies.values())


def add_set(scene: Any, name: str, objects: Iterable[Any] = ()) -> Any:
    """Add a model set holding copies of ``objects``, and show it on its own."""
    collection = bpy.data.collections.new(name)
    collection.plinth_model_set.is_set = True
    scene.collection.children.link(collection)
    copy_objects(objects, collection)
    scene.plinth_model_sets.active = collection
    isolate(scene, collection)
    return collection


def delete_set(scene: Any, collection: Any) -> None:
    """Delete a set with the parts that are only in it, then show the next one."""
    for child in list(collection.children_recursive):
        for obj in list(child.objects):
            if all(user in {child, collection} for user in obj.users_collection):
                bpy.data.objects.remove(obj)
        if child.users <= 1:
            bpy.data.collections.remove(child)
    for obj in list(collection.objects):
        if len(obj.users_collection) == 1:
            bpy.data.objects.remove(obj)
    bpy.data.collections.remove(collection)
    remaining = active_set(scene)
    if remaining is not None and not any(is_shown(item) for item in model_sets(scene)):
        isolate(scene, remaining)


# ---------------------------------------------------------------------------
# Thumbnail


def render_thumbnail(scene: Any, collection: Any) -> None:
    """Render the set from the active camera into the collection's preview."""
    sets = model_sets(scene)
    shown = {item: (item.hide_viewport, item.hide_render) for item in sets}
    render = scene.render
    values: dict[str, Any] = {
        "resolution_x": THUMBNAIL_PX,
        "resolution_y": THUMBNAIL_PX,
        "resolution_percentage": 100,
        "use_border": False,
        "use_compositing": False,
        "use_sequencer": False,
        "use_multiview": False,
        "use_file_extension": True,
    }
    image_values: dict[str, Any] = {"file_format": "PNG", "color_mode": "RGBA"}
    kept: dict[str, Any] = {name: getattr(render, name) for name in (*values, "filepath")}
    image_settings = render.image_settings
    kept_image: dict[str, Any] = {name: getattr(image_settings, name) for name in image_values}
    kept_samples = scene.cycles.samples
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "thumbnail.png"
        try:
            for item in sets:
                set_shown(item, item == collection)
            for name, value in values.items():
                setattr(render, name, value)
            for name, value in image_values.items():
                setattr(image_settings, name, value)
            scene.cycles.samples = min(kept_samples, THUMBNAIL_SAMPLES)
            render.filepath = str(path)
            bpy.ops.render.render(write_still=True, scene=scene.name)
        finally:
            for item, (hide_viewport, hide_render) in shown.items():
                item.hide_viewport = hide_viewport
                item.hide_render = hide_render
            for name, value in kept.items():
                setattr(render, name, value)
            for name, value in kept_image.items():
                setattr(image_settings, name, value)
            scene.cycles.samples = kept_samples
        image = bpy.data.images.load(str(path))
        try:
            preview = collection.preview_ensure()
            preview.image_size = image.size
            preview.image_pixels_float = image.pixels[:]
        finally:
            bpy.data.images.remove(image)


# ---------------------------------------------------------------------------
# Properties


def _shown_get(self: Any) -> bool:
    return is_shown(self.id_data)


def _shown_set(self: Any, value: bool) -> None:
    set_shown(self.id_data, value)


def _title_get(self: Any) -> str:
    return str(self.id_data.name)


def _title_set(self: Any, value: str) -> None:
    # The first set is known by its name until it is renamed.
    self.is_set = True
    if value.strip():
        self.id_data.name = value.strip()


def _index_get(self: Any) -> int:
    scene = self.id_data
    active = active_set(scene)
    return scene.collection.children.find(active.name) if active is not None else -1


def _index_set(self: Any, value: int) -> None:
    children = self.id_data.collection.children
    if 0 <= value < len(children) and is_model_set(children[value]):
        self.active = children[value]


class PLINTH_PG_model_set(bpy.types.PropertyGroup):
    """On every collection; only the model sets use it."""

    is_set: bpy.props.BoolProperty()  # type: ignore[valid-type]
    title: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Name", get=_title_get, set=_title_set
    )
    shown: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Show model set",
        description="Show this model set in the view and in renders",
        get=_shown_get,
        set=_shown_set,
    )
    always_visible: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Always visible", description="Keep this set showing while another one is isolated"
    )


class PLINTH_PG_model_sets(bpy.types.PropertyGroup):
    active: bpy.props.PointerProperty(type=bpy.types.Collection)  # type: ignore[valid-type]
    index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Model set",
        description="The set that imported parts are added to",
        get=_index_get,
        set=_index_set,
    )


# ---------------------------------------------------------------------------
# Operators


class _ModelSetOperator:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return context.scene is not None and active_set(context.scene) is not None


class PLINTH_OT_model_set_add(bpy.types.Operator):
    """Add a model set and show it on its own"""

    bl_idname = "plinth.model_set_add"
    bl_label = "Add Model Set"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Name", default="Model Set")  # type: ignore[valid-type]
    content: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Parts",
        items=(
            (CONTENT_COPY, "Copy of the active set", "Every part of the active model set"),
            (CONTENT_SELECTED, "Copy of the selected parts", "Only the parts selected now"),
            (CONTENT_EMPTY, "None", "An empty set, for a new import"),
        ),
    )

    def invoke(self, context: Any, _event: Any):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context: Any):
        scene = context.scene
        source = active_set(scene)
        objects: list[Any] = []
        if self.content == CONTENT_SELECTED:
            members = {obj for item in model_sets(scene) for obj in item.all_objects}
            objects = [obj for obj in context.selected_objects if obj in members]
            if not objects:
                self.report({"WARNING"}, "Select one or more parts first")
                return {"CANCELLED"}
        elif self.content == CONTENT_COPY and source is not None:
            objects = list(source.all_objects)
        add_set(scene, self.name.strip() or "Model Set", objects)
        return {"FINISHED"}


class PLINTH_OT_model_set_delete(_ModelSetOperator, bpy.types.Operator):
    """Delete this model set and its parts"""

    bl_idname = "plinth.model_set_delete"
    bl_label = "Delete Model Set"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return (
            super().poll(context)
            and len(model_sets(context.scene)) > 1
            and not active_set(context.scene).hide_select
        )

    def execute(self, context: Any):
        delete_set(context.scene, active_set(context.scene))
        return {"FINISHED"}


class PLINTH_OT_model_set_isolate(_ModelSetOperator, bpy.types.Operator):
    """Show only this model set, and the always visible ones. Again shows them all"""

    bl_idname = "plinth.model_set_isolate"
    bl_label = "Isolate Model Set"

    def execute(self, context: Any):
        scene = context.scene
        active = active_set(scene)
        if is_isolated(scene, active):
            for item in model_sets(scene):
                set_shown(item, True)
        else:
            isolate(scene, active)
        return {"FINISHED"}


class PLINTH_OT_model_set_thumbnail(_ModelSetOperator, bpy.types.Operator):
    """Render a small picture of this model set from the active camera"""

    bl_idname = "plinth.model_set_thumbnail"
    bl_label = "Render Thumbnail"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return super().poll(context) and context.scene.camera is not None

    def execute(self, context: Any):
        window = context.window
        if window is not None:
            window.cursor_modal_set("WAIT")
        try:
            render_thumbnail(context.scene, active_set(context.scene))
        except RuntimeError as exc:
            self.report({"ERROR"}, f"Could not render the thumbnail: {exc}")
            return {"CANCELLED"}
        finally:
            if window is not None:
                window.cursor_modal_restore()
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Panel


class PLINTH_UL_model_sets(bpy.types.UIList):
    bl_idname = "PLINTH_UL_model_sets"

    def filter_items(self, _context: Any, data: Any, propname: str) -> tuple[list[int], list[int]]:
        items = getattr(data, propname)
        return [self.bitflag_filter_item if is_model_set(item) else 0 for item in items], []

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
        settings = item.plinth_model_set
        row = layout.row(align=True)
        name = row.row(align=True)
        name.active = settings.shown
        name.prop(settings, "title", text="", emboss=False, icon=icons.MODEL_SET)
        pin = icons.PINNED if settings.always_visible else icons.UNPINNED
        row.prop(settings, "always_visible", text="", emboss=False, icon=pin)
        lock = icons.LOCK if item.hide_select else icons.UNLOCKED
        row.prop(item, "hide_select", text="", emboss=False, icon=lock)
        eye = icons.SHOWN if settings.shown else icons.HIDDEN
        row.prop(settings, "shown", text="", emboss=False, icon=eye)


class _ModelSetsPanel:
    bl_label = "Model sets"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 30

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout  # type: ignore[attr-defined]
        scene = context.scene
        active = active_set(scene)
        row = layout.row()
        row.template_list(
            "PLINTH_UL_model_sets",
            "",
            scene.collection,
            "children",
            scene.plinth_model_sets,
            "index",
            rows=3,
        )
        col = row.column(align=True)
        col.operator(PLINTH_OT_model_set_add.bl_idname, text="", icon=icons.ADD)
        col.operator(PLINTH_OT_model_set_delete.bl_idname, text="", icon=icons.DELETE)
        col.operator(
            PLINTH_OT_model_set_isolate.bl_idname,
            text="",
            icon=icons.ISOLATE,
            depress=active is not None
            and len(model_sets(scene)) > 1
            and is_isolated(scene, active),
        )
        if active is None:
            return
        preview = active.preview
        if preview is not None and preview.is_image_custom:
            layout.template_icon(icon_value=preview.icon_id, scale=6.0)
        layout.operator(PLINTH_OT_model_set_thumbnail.bl_idname, icon=icons.RENDER)


class PLINTH_PT_model_sets_object(_ModelSetsPanel, bpy.types.Panel):
    bl_idname = "PLINTH_PT_model_sets_object"
    bl_context = "object"


class PLINTH_PT_model_sets_scene(_ModelSetsPanel, bpy.types.Panel):
    """The same panel while nothing is selected, open."""

    bl_idname = "PLINTH_PT_model_sets_scene"
    bl_context = "scene"
    bl_options = set()


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_model_set,
    PLINTH_PG_model_sets,
    PLINTH_OT_model_set_add,
    PLINTH_OT_model_set_delete,
    PLINTH_OT_model_set_isolate,
    PLINTH_OT_model_set_thumbnail,
    PLINTH_UL_model_sets,
    PLINTH_PT_model_sets_object,
    PLINTH_PT_model_sets_scene,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Collection.plinth_model_set = (  # type: ignore[attr-defined]
        bpy.props.PointerProperty(type=PLINTH_PG_model_set)
    )
    bpy.types.Scene.plinth_model_sets = (  # type: ignore[attr-defined]
        bpy.props.PointerProperty(type=PLINTH_PG_model_sets)
    )


def unregister() -> None:
    for owner, name in (
        (bpy.types.Scene, "plinth_model_sets"),
        (bpy.types.Collection, "plinth_model_set"),
    ):
        if hasattr(owner, name):
            delattr(owner, name)
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)

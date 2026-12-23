# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Native asset drop adapter for the Asset Browser (Stage 01b Step B, layout-spec §2.1).

Blender's own Asset Browser drop is the first half of a finish drop: Blender appends the
material asset (or the preset collection) and assigns it to the slot under the cursor / links
it into the scene. Plinth's assets carry their identity in custom properties
(``plinth_finish_id`` on the 66 finishes, ``plinth_asset_kind = 'lighting_preset'`` and
``plinth_preset_id`` on the six preset collections), so the adapter recognises the drop and
finishes it:

* the **Drop applies to** setting of the Library header (``wm.plinth_ui.drop_mode``):
  ``replace`` (the part/slot that was dropped on), ``linked`` (every slot of every part that
  used the finish the target slot had *before* the drop) and ``unique`` (a private copy of
  the material for that slot). Stage 04's rules stay in :mod:`plinth.core.drops`
  (:func:`plan_drop`); :func:`plinth.ui.drops.perform_drop` applies the plan.
* a dropped **Lighting** preset collection is replaced by ``apply_studio_preset`` so the rig
  is auto-scaled, replaces the previous rig and sets the backdrop, light groups and tone;
* every part a drop touched gets ``plinth_finish_locked`` so Finish Rules leave it alone.
* dropped **Colours**, **Environments**, **Backplates** and **Models** carry their own
  ``plinth_asset_kind``; :mod:`plinth.ui.library_drops` says what the Studio does with them.

Two entry points share that code:

* :func:`native_drop_material` -- what Blender's native material drop does (append the asset
  once, assign it to the slot) followed by the adapter's finish step. Scripted drops (the
  Step B capture tool, the Stage 04 probe, ``plinth.drop_finish`` and ``plinth.asset_drag``)
  go through it.
* :func:`adopt_native_drops` -- the ``depsgraph_update_post`` handler's work (installed by
  :func:`register`), active only while Studio runs. It keeps a snapshot of every part's
  material-slot identities; when a slot changes to a Plinth library material the adapter
  applies the drop mode using the pre-drop identity from the snapshot, and a newly dropped
  Lighting preset collection becomes ``apply_studio_preset``. Headless probes call it with
  ``force=True``.

Undo: a native drop is Blender's own undo step and the adapter's finish step is a second one
(one Ctrl-Z undoes the adapter, a second undoes the drop). For a colour, environment, backplate
or model the state in between is no use to anyone, so undo and redo go straight past it
(:func:`_skip_half_a_drop`). A scripted drop never runs
Blender's drop operator, so :func:`perform_drop` pushes a single step for the whole thing.
A Lighting preset is different: Blender's steps hold the old lights and the dropped ones
together, so an undo or redo that lands on one of them carries on to the far side of the drop.
Undo and redo updates never count as a native drop: the ``undo_pre``/``undo_post`` (and redo)
handlers make the adapter re-read its snapshot instead of finishing the restored material.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import bpy

from ..core import drops as drops_core
from ..core import finishes as finishes_core
from . import drops as drops_ui
from . import library, part_slots

# Collection metadata the Lighting preset assets carry (tools/build_lighting.py).
KEY_ASSET_KIND = "plinth_asset_kind"
KEY_PRESET_ID = "plinth_preset_id"
KIND_LIGHTING_PRESET = "lighting_preset"

# Material-slot snapshot for the depsgraph handler: object name -> (pointer ids, identities).
_SNAPSHOT: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] = {}
_PRESET_COLLECTIONS: set[str] = set()
# The active and selected parts at the last snapshot: Blender's collection drop deselects them.
_PICKED: tuple[str, list[str]] = ("", [])
# Session ids of the dropped preset collections that became an applied rig. Only the undo steps
# Blender made for those drops still hold them.
_ADOPTED_DROPS: set[int] = set()
# The material on every slot and the scene's world before a drop, by ``session_uid``: a dropped
# colour or environment changes these instead of replacing them.
_SLOT_MATERIALS: dict[str, tuple[int, ...]] = {}
_WORLDS: dict[str, int] = {}
_BUSY = False
_IN_UNDO = False
_UNFINISHED_BEFORE: set[tuple[str, str]] = set()


def drop_mode(context=None) -> str:
    """Return the Library header's "Drop applies to" mode (``replace``/``linked``/``unique``)."""
    ctx = context if context is not None else bpy.context
    try:
        wm = getattr(ctx, "window_manager", None) or bpy.context.window_manager
        mode = str(wm.plinth_ui.drop_mode)
    except Exception:  # noqa: BLE001 - no WindowManager (headless script) -> plain replace
        return drops_core.MODE_REPLACE
    return mode if mode in drops_core.MODES else drops_core.MODE_REPLACE


def is_plinth_material(material) -> bool:
    """Whether ``material`` is one of the Plinth library materials (finish or asset)."""
    if material is None:
        return False
    try:
        if str(material.get(finishes_core.KEY_FINISH_ID, "") or ""):
            return True
        return bool(
            str(material.get(library.KEY_ASSET_LIBRARY, "") or "")
            and str(material.get(library.KEY_ASSET_NAME, "") or "")
        )
    except Exception:  # noqa: BLE001 - not an ID with custom properties
        return False


def _library_name_for_path(library_path: str) -> str:
    """Return the registered asset-library name whose folder is ``library_path``."""
    wanted = os.path.realpath(str(library_path or ""))
    try:
        for entry in bpy.context.preferences.filepaths.asset_libraries:
            if os.path.realpath(str(entry.path or "")) == wanted:
                return str(entry.name)
    except Exception:  # noqa: BLE001
        pass
    # Fall back to the Plinth library name (the bundled finishes.blend lives there).
    if os.path.basename(wanted) == "assets":
        try:
            return str(library.PLINTH_LIBRARY_NAME)
        except Exception:  # noqa: BLE001
            pass
    return ""


def material_from_library(library_path: str, material_name: str):
    """Append (or reuse) the material asset ``material_name`` from ``library_path``.

    This is the material half of Blender's native material drop: the library's
    ``import_method`` is APPEND, so the material is appended once and reused after that.
    """
    name = str(material_name or "")
    if not name:
        raise library.LibraryError("no material name given")
    library_name = _library_name_for_path(library_path)
    if library_name:
        try:
            return library.ensure_asset_material(library_name, name)
        except library.LibraryError:
            pass
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    material = library._append_material(Path(library_path), name)  # noqa: SLF001 - shared append
    if material is None:
        raise library.LibraryError(f"Material {name!r} is not in {library_path}")
    if library_name:
        material[library.KEY_ASSET_LIBRARY] = library_name
        material[library.KEY_ASSET_NAME] = name
    return material


def finish_material_drop(
    context,
    *,
    object_name: str,
    slot: int,
    before_key: str | None = None,
    material=None,
    source: drops_core.DropSource | None = None,
    mode: str | None = None,
    action: str = "Dropped",
) -> dict[str, Any]:
    """Finish a material drop that already put ``material`` on the slot.

    ``before_key`` is the finish identity the target slot had before the drop (``None`` =
    read it from the scene again). The mode comes from ``wm.plinth_ui.drop_mode`` unless
    ``mode`` is given. Returns the :func:`plinth.ui.drops.perform_drop` summary.
    """
    if source is None:
        if material is None:
            raise drops_core.DropError("a finished drop needs the dropped material")
        source = library.source_from_material(material)
    return drops_ui.perform_drop(
        context,
        source,
        str(mode or drop_mode(context)),
        object_name=str(object_name),
        slot=int(slot),
        replaced_key=before_key,
        action=str(action),
    )


def drop_material_source(
    context,
    source: drops_core.DropSource,
    mode: str | None = None,
    *,
    object_name: str = "",
    face_index: int = -1,
    use_hit_location: bool = False,
    hit_location=(0.0, 0.0, 0.0),
    slot: int = -1,
    action: str = "Dropped",
) -> dict[str, Any]:
    """Drop a finish/material ``source`` with the Library's "Drop applies to" mode.

    Used by ``plinth.drop_finish``, ``plinth.asset_drag`` and the Shift-click eyedropper: the
    mode comes from ``wm.plinth_ui.drop_mode`` (Stage 04's Shift-drop / Alt-drop are gone).
    """
    return drops_ui.perform_drop(
        context,
        source,
        str(mode or drop_mode(context)),
        object_name=str(object_name),
        face_index=int(face_index),
        use_hit_location=bool(use_hit_location),
        hit_location=tuple(hit_location),
        slot=int(slot),
        action=str(action),
    )


def native_drop_material(
    context,
    *,
    library_path: str,
    material_name: str,
    object_name: str,
    slot: int = 0,
    mode: str | None = None,
    action: str = "Dropped",
) -> dict[str, Any]:
    """Do what Blender's native material drop does, then finish it with the adapter.

    Appends (or reuses) the material asset from the library ``.blend``, assigns it to
    ``object_name``'s ``slot`` (the end state of Blender's own drop) and then applies the
    "Drop applies to" mode (``replace`` / ``linked`` / ``unique``) and the finish lock.
    The returned summary is the :func:`plinth.ui.drops.perform_drop` summary plus
    ``native`` (``True``) and ``drop_mode``.
    """
    obj = bpy.data.objects.get(str(object_name))
    if obj is None:
        raise drops_core.DropError(f"no object named {object_name!r}")
    if getattr(obj, "type", "") != "MESH" or obj.data is None:
        raise drops_core.DropError(f"{obj.name!r} is not a mesh part")
    material = material_from_library(str(library_path), str(material_name))
    if part_slots.ensure_slot(obj):
        slot = 0
    slot = int(slot)
    if slot < 0 or slot >= len(obj.material_slots):
        raise drops_core.DropError(f"part {obj.name!r} has no material slot {slot}")
    before_key = library.material_identity(obj.material_slots[slot].material)
    previous = begin_internal_drop()
    try:
        # The native drop's end state: the dropped material sits on the slot.
        part_slots.assign(obj, slot, material)
        try:
            obj.data.update_tag()
            obj.update_tag()
        except Exception:  # noqa: BLE001 - tagging is best-effort
            pass
        summary = finish_material_drop(
            context,
            object_name=str(obj.name),
            slot=slot,
            before_key=before_key,
            material=material,
            mode=mode,
            action=action,
        )
    finally:
        end_internal_drop(context, previous)
    summary["native"] = True
    summary["drop_mode"] = str(mode or drop_mode(context))
    return summary


# ---------------------------------------------------------------------------
# Native-drop detection (the depsgraph handler)


def slot_snapshot(scene) -> dict[str, tuple[tuple[int, ...], tuple[str, ...]]]:
    """Return every mesh part's material-slot pointers and finish identities."""
    result: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] = {}
    try:
        objects = list(scene.objects)
    except Exception:  # noqa: BLE001
        return result
    for obj in objects:
        if getattr(obj, "type", "") != "MESH" or getattr(obj, "data", None) is None:
            continue
        materials = part_slots.slot_materials(obj)
        result[str(obj.name)] = (
            tuple(id(material) if material is not None else 0 for material in materials),
            tuple(library.material_identity(material) for material in materials),
        )
    return result


def changed_slots(
    before: dict[str, tuple[tuple[int, ...], tuple[str, ...]]],
    after: dict[str, tuple[tuple[int, ...], tuple[str, ...]]],
) -> list[tuple[str, int, str]]:
    """Return ``(part, slot, before_key)`` for every slot whose material appeared or changed."""
    changes: list[tuple[str, int, str]] = []
    for part, (_pointers, keys) in after.items():
        old_pointers, old_keys = before.get(part, ((), ()))
        for index, key in enumerate(keys):
            old_pointer = old_pointers[index] if index < len(old_pointers) else 0
            if _pointers[index] == old_pointer:
                continue
            old_key = old_keys[index] if index < len(old_keys) else ""
            if old_key == key:
                continue
            changes.append((part, index, old_key))
    return changes


def dropped_preset_collections(scene, known: set[str]) -> list[tuple[Any, str]]:
    """Return ``(collection, preset_id)`` for Lighting preset collections not yet in ``known``."""
    found: list[tuple[Any, str]] = []
    try:
        collections = list(bpy.data.collections)
    except Exception:  # noqa: BLE001
        return found
    for collection in collections:
        if str(collection.name) in known:
            continue
        try:
            kind = str(collection.get(KEY_ASSET_KIND, "") or "")
            preset_id = str(collection.get(KEY_PRESET_ID, "") or "")
        except Exception:  # noqa: BLE001
            continue
        if kind == KIND_LIGHTING_PRESET and preset_id:
            found.append((collection, preset_id))
    return found


def adopt_lighting_preset(
    context, collection, preset_id: str, picked: tuple[str, list[str]] = ("", [])
) -> dict[str, Any] | None:
    """Turn a native-dropped Lighting preset collection into ``apply_studio_preset``.

    ``picked`` names the active and selected parts from before the drop; they are picked again.
    """
    from . import lighting_builder

    _ADOPTED_DROPS.add(int(collection.session_uid))
    try:
        for child in list(collection.objects):
            bpy.data.objects.remove(child, do_unlink=True)
        bpy.data.collections.remove(collection)
    except Exception:  # noqa: BLE001 - the preset apply replaces the rig anyway
        pass
    try:
        lighting_builder.restore_picked_parts(context, *picked)
        summary = lighting_builder.apply_studio_preset(context, str(preset_id))
    except Exception:  # noqa: BLE001 - never break the drop on a missing preset
        return None
    # Without a step of its own, undoing the next edit would bring the dropped lights back.
    drops_ui.push_undo(context, "Apply Lighting Preset")
    return summary


def _studio_active() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def _uid(block: Any) -> int:
    return int(block.session_uid) if block is not None else 0


def _by_uid(blocks: Any, uid: int) -> Any:
    return next((block for block in blocks if uid and block.session_uid == uid), None)


def _sync_snapshot(scene) -> None:
    global _PICKED
    from . import lighting_builder

    _PICKED = lighting_builder.picked_parts(bpy.context)
    _SNAPSHOT.clear()
    _SNAPSHOT.update(slot_snapshot(scene))
    _SLOT_MATERIALS.clear()
    for obj in scene.objects:
        if obj.type == "MESH":
            _SLOT_MATERIALS[obj.name] = tuple(_uid(item) for item in part_slots.slot_materials(obj))
    _WORLDS.clear()
    _WORLDS[scene.name] = _uid(scene.world)
    _PRESET_COLLECTIONS.clear()
    _PRESET_COLLECTIONS.update(str(item.name) for item in bpy.data.collections)


def sync_snapshot(context=None) -> None:
    """Re-read the slot snapshot after a drop the adapter did not see itself."""
    ctx = context if context is not None else bpy.context
    scene = getattr(ctx, "scene", None)
    if scene is not None:
        _sync_snapshot(scene)


def begin_internal_drop() -> bool:
    """Mark a scripted drop as the adapter's own work; returns the previous state.

    While a scripted drop runs, the depsgraph handler must not mistake its material changes
    for a native drop (that would apply the drop a second time and push a second undo step).
    """
    global _BUSY
    previous = _BUSY
    _BUSY = True
    return previous


def end_internal_drop(context=None, previous: bool = False) -> None:
    """End :func:`begin_internal_drop` and bring the snapshot up to date."""
    global _BUSY
    try:
        sync_snapshot(context)
    finally:
        _BUSY = bool(previous)


def adopt_native_drops(context=None, *, force: bool = False) -> dict[str, Any]:
    """Finish the native drops made since the last snapshot (the depsgraph handler's work).

    Returns ``{"materials": [summary, ...], "presets": [{"preset_id": ..., "applied": bool}],
    "colours": [summary, ...], "worlds": [kind, ...], "models": [name, ...]}``.
    ``force=True`` skips the background / Studio checks so a headless probe can drive it.
    """
    global _BUSY
    summary: dict[str, Any] = {
        "materials": [],
        "presets": [],
        "colours": [],
        "worlds": [],
        "models": [],
    }
    ctx = context if context is not None else bpy.context
    scene = getattr(ctx, "scene", None)
    if _BUSY or scene is None:
        return summary
    if not force and (bpy.app.background or not _studio_active()):
        # The handler is a no-op outside Studio, but keeps the snapshot in step so a later
        # drop is compared with the slots as they are.
        _sync_snapshot(scene)
        return summary
    current = slot_snapshot(scene)
    if scene.name not in _WORLDS:
        _sync_snapshot(scene)
        return summary
    from . import library_drops

    before = dict(_SNAPSHOT)
    picked = _PICKED
    materials_before = dict(_SLOT_MATERIALS)
    world_before = _WORLDS.get(scene.name)
    preset_known = set(_PRESET_COLLECTIONS)
    _sync_snapshot(scene)
    _BUSY = True
    try:
        for part, slot, before_key in changed_slots(before, current):
            obj = bpy.data.objects.get(part)
            if obj is None or obj.data is None or slot >= len(obj.material_slots):
                continue
            if part not in before:
                continue  # a new part brought its materials along
            material = obj.material_slots[slot].material
            if library_drops.is_swatch(material):
                uids = materials_before.get(part, ())
                previous = _by_uid(bpy.data.materials, uids[slot] if slot < len(uids) else 0)
                summary["colours"].append(
                    library_drops.recolour(ctx, obj, slot, material, previous, drop_mode(ctx))
                )
                break
            if not is_plinth_material(material):
                continue
            try:
                result = finish_material_drop(
                    ctx,
                    object_name=part,
                    slot=slot,
                    before_key=before_key,
                    material=material,
                )
            except (drops_core.DropError, library.LibraryError):
                continue
            result["native"] = True
            result["drop_mode"] = drop_mode(ctx)
            summary["materials"].append(result)
            break
        for collection, preset_id in dropped_preset_collections(scene, preset_known):
            applied = adopt_lighting_preset(ctx, collection, preset_id, picked)
            summary["presets"].append({"preset_id": preset_id, "applied": applied is not None})
        world = scene.world
        if world_before is not None and _uid(world) != world_before:
            if library_drops.asset_kind(world):
                previous_world = _by_uid(bpy.data.worlds, world_before)
                summary["worlds"].append(library_drops.adopt_world(scene, world, previous_world))
        models = [
            obj.name
            for obj in scene.objects
            if obj.name not in before and library_drops.is_model(obj)
        ]
        summary["models"] = models
        if models and bpy.app.background:
            adopt_models(models)
        elif models:
            # Blender adds the object first and moves it under the mouse after this handler.
            _soon(lambda: adopt_models(models))
        if summary["colours"] or summary["worlds"]:
            drops_ui.push_undo(ctx, "Drop from Library")
        _sync_snapshot(scene)
    finally:
        _BUSY = False
    return summary


def adopt_models(names: list[str]) -> None:
    """Finish the drop of the models called ``names``, now that they are in their place."""
    from . import library_drops

    context = bpy.context
    previous = begin_internal_drop()
    try:
        for name in names:
            obj = context.scene.objects.get(name)
            if library_drops.is_model(obj):
                library_drops.adopt_model(context, obj)
        drops_ui.push_undo(context, "Drop from Library")
    finally:
        end_internal_drop(context, previous)


def _soon(work: Any) -> None:
    """Run ``work`` once Blender has finished what it is doing now."""

    def run() -> None:
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
            work()

    bpy.app.timers.register(run, first_interval=0.0)


@bpy.app.handlers.persistent
def _on_depsgraph_update(scene, *_args) -> None:
    """``depsgraph_update_post``: finish a native drop while Studio is active.

    An undo or redo restores materials itself (e.g. back to the shared library material of a
    unique-copy drop), so those updates only re-read the snapshot.
    """
    if bpy.app.background or scene is None:
        return
    if _IN_UNDO:
        sync_snapshot(bpy.context)
        return
    adopt_native_drops(bpy.context)


def _on_drop_step() -> bool:
    """Whether the file is as Blender's preset drop left it, before Plinth finished the drop."""
    return any(int(item.session_uid) in _ADOPTED_DROPS for item in bpy.data.collections)


def _pass_drop_steps(step) -> None:
    """Repeat ``step`` (undo or redo) until it is past the steps of a preset drop."""
    window = next(iter(bpy.context.window_manager.windows), None)
    if window is None:
        return
    with bpy.context.temp_override(window=window):
        while _on_drop_step() and step.poll():
            if "FINISHED" not in step():
                break


def _undo_past_drop() -> None:
    _pass_drop_steps(bpy.ops.ed.undo)


def _redo_past_drop() -> None:
    _pass_drop_steps(bpy.ops.ed.redo)


def _leave_drop_step(carry_on) -> None:
    """Carry on once the running undo or redo is over; it cannot start another one itself."""
    if _on_drop_step() and not bpy.app.timers.is_registered(carry_on):
        bpy.app.timers.register(carry_on)


def _unfinished(scene: Any) -> set[tuple[str, str]]:
    from . import library_drops

    return library_drops.unfinished(scene) if scene is not None else set()


def _skip_half_a_drop(step: str) -> None:
    """Undo or redo once more when this one stopped between Blender's drop and Plinth's part."""
    if bpy.app.background or not _studio_active():
        return
    if _unfinished(bpy.context.scene) - _UNFINISHED_BEFORE:
        _soon(lambda: getattr(bpy.ops.ed, step)())


def _begin_undo() -> None:
    global _IN_UNDO, _UNFINISHED_BEFORE
    _IN_UNDO = True
    _UNFINISHED_BEFORE = _unfinished(bpy.context.scene)


def _end_undo(step: str) -> None:
    global _IN_UNDO
    try:
        sync_snapshot(bpy.context)
        _skip_half_a_drop(step)
    finally:
        _IN_UNDO = False


@bpy.app.handlers.persistent
def _on_undo_pre(*_args) -> None:
    _begin_undo()


@bpy.app.handlers.persistent
def _on_undo_post(*_args) -> None:
    _end_undo("undo")
    _leave_drop_step(_undo_past_drop)


@bpy.app.handlers.persistent
def _on_redo_pre(*_args) -> None:
    _begin_undo()


@bpy.app.handlers.persistent
def _on_redo_post(*_args) -> None:
    _end_undo("redo")
    _leave_drop_step(_redo_past_drop)


def _forget_snapshot() -> None:
    for store in (_SNAPSHOT, _PRESET_COLLECTIONS, _SLOT_MATERIALS, _WORLDS, _ADOPTED_DROPS):
        store.clear()


@bpy.app.handlers.persistent
def _on_load_post(*_args) -> None:
    """Another file's parts are not drops."""
    _forget_snapshot()


# Every handler is ``@bpy.app.handlers.persistent``: loading the Studio template (or any other
# file) clears non-persistent Python handlers, and the adapter must keep working after that.
_HANDLERS: tuple[tuple[str, Any], ...] = (
    ("depsgraph_update_post", _on_depsgraph_update),
    ("load_post", _on_load_post),
    ("undo_pre", _on_undo_pre),
    ("undo_post", _on_undo_post),
    ("redo_pre", _on_redo_pre),
    ("redo_post", _on_redo_post),
)


def register() -> None:
    """Install the native-drop and undo handlers (idempotent)."""
    global _IN_UNDO
    for name, function in _HANDLERS:
        handlers = getattr(bpy.app.handlers, name)
        if function not in handlers:
            handlers.append(function)
    _IN_UNDO = False
    _forget_snapshot()


def unregister() -> None:
    """Remove the native-drop and undo handlers (idempotent)."""
    global _IN_UNDO
    for name, function in _HANDLERS:
        handlers = getattr(bpy.app.handlers, name)
        if function in handlers:
            try:
                handlers.remove(function)
            except Exception:  # noqa: BLE001
                pass
    _IN_UNDO = False
    _forget_snapshot()


drop_adapter_functions: tuple[Any, ...] = (
    drop_mode,
    is_plinth_material,
    material_from_library,
    finish_material_drop,
    drop_material_source,
    native_drop_material,
    sync_snapshot,
    adopt_native_drops,
)

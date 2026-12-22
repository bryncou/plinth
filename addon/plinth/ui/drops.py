# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Finish drop application, Shift-click eyedropper and viewport hit testing.

Stage 01b Step B moves the drop entry points to Blender's own Asset Browser: a native material
asset drop lands on the slot under the cursor and :mod:`plinth.ui.drop_adapter` finishes the
job with the Library header's **Drop applies to** setting (``wm.plinth_ui.drop_mode``).
:func:`perform_drop` is the Stage 04 drop logic that both paths share -- ``plinth.drop_finish``,
``plinth.asset_drag`` and the eyedropper go through
:func:`plinth.ui.drop_adapter.drop_material_source` with the same mode:

* ``replace``: the finish on the part, or on the slot under the cursor for multi-slot parts;
* ``linked``: replace that finish on every part using it;
* ``unique``: make a unique copy of the material for that part only.

Materials are reused (``plinth_finish_id`` for Plinth finishes, asset library + asset name for
other material assets), so dropping the same finish again never adds ``.001`` copies. Manual
drops set ``plinth_finish_locked = True`` on the parts they touch so Finish Rules leave them
alone. Everything happens inside one scripted drop so a drop is a single undo step.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import bpy

from ..core import drops as drops_core
from . import finish_rules, library

CLIPBOARD_KEY = "plinth_finish_clipboard"


def _adapter():
    """Return the native drop adapter (imported lazily: it imports this module)."""
    from . import drop_adapter

    return drop_adapter


def _tag_redraw(context) -> None:
    """Ask every viewport to redraw after a drop changed scene data."""
    try:
        window = getattr(context, "window", None) or bpy.context.window
        if window is not None and window.screen is not None:
            for area in window.screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001 - a missing window must never fail a drop
        pass


def _keymap_config():
    """Return the add-on key configuration (so ``Shift``+click wins over stock selection)."""
    wm = bpy.context.window_manager
    keyconfigs = getattr(wm, "keyconfigs", None) if wm is not None else None
    return getattr(keyconfigs, "addon", None) if keyconfigs is not None else None


# ---------------------------------------------------------------------------
# Hit testing


def _depsgraph(context):
    try:
        return context.evaluated_depsgraph_get()
    except Exception:  # noqa: BLE001
        return bpy.context.evaluated_depsgraph_get()


def raycast_scene(context, origin, direction) -> dict[str, Any] | None:
    """Cast a ray into the scene; returns the hit object and face, or ``None``."""
    try:
        scene = context.scene
        hit, location, normal, face_index, obj, _matrix = scene.ray_cast(
            _depsgraph(context),
            tuple(float(v) for v in origin),
            tuple(float(v) for v in direction),
        )
    except Exception:  # noqa: BLE001
        return None
    if not hit or obj is None:
        return None
    return {
        "object": obj,
        "face_index": int(face_index),
        "location": tuple(float(v) for v in location),
        "normal": tuple(float(v) for v in normal),
    }


def closest_part(context, point) -> dict[str, Any] | None:
    """Return the mesh object whose surface is nearest to a world-space ``point``."""
    try:
        from mathutils import Vector

        target = Vector((float(point[0]), float(point[1]), float(point[2])))
    except Exception:  # noqa: BLE001
        return None
    best: dict[str, Any] | None = None
    best_distance = float("inf")
    try:
        candidates = list(context.scene.objects)
    except Exception:  # noqa: BLE001
        candidates = []
    for obj in candidates:
        if getattr(obj, "type", "") != "MESH" or obj.data is None:
            continue
        if getattr(obj, "hide_get", lambda: False)():
            continue
        try:
            local = obj.matrix_world.inverted() @ target
            ok, location, _normal, face_index = obj.closest_point_on_mesh(local)
        except Exception:  # noqa: BLE001
            continue
        if not ok:
            continue
        world = obj.matrix_world @ location
        distance = (world - target).length
        if distance < best_distance - 1e-9:
            best_distance = distance
            best = {
                "object": obj,
                "face_index": int(face_index),
                "location": (float(world.x), float(world.y), float(world.z)),
                "distance": float(distance),
            }
    return best


def slot_from_face(obj, face_index: int) -> int:
    """Material slot of the polygon hit at ``face_index`` (clamped to the slot count)."""
    try:
        polygons = obj.data.polygons
        count = len(getattr(obj.data, "materials", []) or [])
        if count <= 0:
            return 0
        if 0 <= int(face_index) < len(polygons):
            return drops_core.slot_under_cursor(
                int(polygons[int(face_index)].material_index), count
            )
        return 0
    except Exception:  # noqa: BLE001
        return 0


def _slot_for_object_hit(obj, face_index: int = -1, hit_location=None) -> int:
    if face_index is not None and int(face_index) >= 0:
        return slot_from_face(obj, int(face_index))
    if hit_location is not None and getattr(obj, "type", "") == "MESH" and obj.data is not None:
        try:
            from mathutils import Vector

            target = Vector(tuple(float(v) for v in hit_location))
            local = obj.matrix_world.inverted() @ target
            ok, _location, _normal, face_index = obj.closest_point_on_mesh(local)
            if ok:
                return slot_from_face(obj, int(face_index))
        except Exception:  # noqa: BLE001
            pass
    return 0


def scene_part_states(scene) -> list[drops_core.PartState]:
    """Material-slot state of every mesh object in ``scene`` (for linked drops)."""
    states: list[drops_core.PartState] = []
    try:
        objects = list(scene.objects)
    except Exception:  # noqa: BLE001
        objects = []
    for obj in objects:
        if getattr(obj, "type", "") != "MESH" or getattr(obj, "data", None) is None:
            continue
        materials = list(obj.data.materials)
        keys = [
            library.material_identity(material) if material is not None else ""
            for material in materials
        ]
        # Parts without material slots are still drop targets (the slot is created on drop).
        states.append(drops_core.part_state(str(obj.name), keys))
    return states


def resolve_drop_target(
    context,
    *,
    object_name: str = "",
    face_index: int = -1,
    use_hit_location: bool = False,
    hit_location: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> tuple[Any, int, tuple[float, float, float]]:
    """Resolve the part object, material slot and hit point for a drop or pick."""
    if object_name:
        obj = bpy.data.objects.get(str(object_name))
        if obj is None:
            raise drops_core.DropError(f"no object named {object_name!r}")
        slot = _slot_for_object_hit(
            obj, int(face_index), hit_location if use_hit_location else None
        )
        return obj, slot, (
            float(hit_location[0]),
            float(hit_location[1]),
            float(hit_location[2]),
        )
    if use_hit_location:
        hit = closest_part(context, hit_location)
        if hit is None:
            raise drops_core.DropError("no part under the hit location")
        obj = hit["object"]
        slot = slot_from_face(obj, int(hit["face_index"]))
        return obj, slot, tuple(hit["location"])
    raise drops_core.DropError("a drop needs an object name or a hit location")


# ---------------------------------------------------------------------------
# One drop


def _unique_copy(material):
    """Make a private copy of ``material`` for an Alt-drop (inside the same undo step)."""
    copy = material.copy()
    copy[library.KEY_UNIQUE_COPY] = True
    base = library.material_finish_name(material) or str(material.name)
    try:
        copy.name = f"{base} (unique)"
    except Exception:  # noqa: BLE001
        pass
    return copy


def push_undo(context, message: str = "Drop finish") -> bool:
    """Push exactly one undo step for a completed drop.

    Blender only auto-pushes an undo step for operators run from Blender's own UI. The
    Library panel drag and the Asset Shelf drag operator both perform the drop from Python /
    modal code, so the step is pushed here explicitly and the drop operators do not declare
    ``UNDO`` (that would push a second step when they are run from the UI).
    """
    if bpy.app.background:
        return False
    try:
        override: dict[str, Any] = {}
        window = getattr(context, "window", None) or bpy.context.window
        if window is not None:
            override["window"] = window
        with bpy.context.temp_override(**override):
            result = bpy.ops.ed.undo_push(
                "EXEC_DEFAULT", message=str(message or "Drop finish")
            )
        return bool(result)
    except Exception:  # noqa: BLE001 - undo can be unavailable (headless, mid-load); never fail a drop
        return False


def perform_drop(
    context,
    source: drops_core.DropSource,
    mode: str = drops_core.MODE_REPLACE,
    *,
    object_name: str = "",
    face_index: int = -1,
    use_hit_location: bool = False,
    hit_location=(0.0, 0.0, 0.0),
    slot: int = -1,
    action: str = "Dropped",
    replaced_key: str | None = None,
) -> dict[str, Any]:
    """Plan and apply one finish drop; returns a summary dict (also shown as HUD toast).

    ``replaced_key`` is the finish identity the target slot had before the drop when the
    caller already assigned the dropped material (the native drop adapter): ``linked`` then
    replaces every slot that used that finish instead of the one that was just dropped on.
    """
    scene = getattr(context, "scene", None) or bpy.context.scene
    obj, resolved_slot, point = resolve_drop_target(
        context,
        object_name=object_name,
        face_index=face_index,
        use_hit_location=use_hit_location,
        hit_location=hit_location,
    )
    slot = int(slot) if int(slot) >= 0 else int(resolved_slot)
    if getattr(obj, "type", "") != "MESH" or obj.data is None:
        raise drops_core.DropError(f"{obj.name!r} is not a mesh part")
    if len(obj.data.materials) == 0:
        # A part with no material slots yet: create slot 0 so the drop has somewhere to go.
        obj.data.materials.append(None)
        slot = 0
    parts = scene_part_states(scene)
    if replaced_key is not None:
        # The adapter already put the dropped material on the slot: plan against the finish
        # the slot had before the native drop.
        parts = [
            drops_core.part_state(
                part.name,
                [
                    str(replaced_key)
                    if part.name == str(obj.name) and state.index == int(slot)
                    else state.material_key
                    for state in part.slots
                ],
            )
            for part in parts
        ]
    plan = drops_core.plan_drop(
        parts, target_part=str(obj.name), target_slot=int(slot), source=source, mode=mode
    )
    material = library.ensure_source_material(source)
    label = source.label or library.material_finish_name(material)
    changed: list[dict[str, Any]] = []
    locked: list[str] = []
    # The native-drop handler must not treat this scripted drop's material change as a fresh
    # native drop (it would apply the drop twice and push a second undo step).
    adapter = _adapter()
    previous_guard = adapter.begin_internal_drop()
    try:
        for change in plan.changes:
            part = bpy.data.objects.get(change.part)
            if part is None or getattr(part, "type", "") != "MESH" or part.data is None:
                continue
            if change.slot < 0 or change.slot >= len(part.data.materials):
                continue
            assigned = _unique_copy(material) if change.unique else material
            part.data.materials[change.slot] = assigned
            finish_rules.set_part_locked(part, True)
            # Tag the mesh, the object and the material so the evaluated depsgraph (and with
            # it the Cycles rendered viewport) picks up the new finish immediately.
            try:
                part.data.update_tag()
                part.update_tag()
                assigned.update_tag()
            except Exception:  # noqa: BLE001 - tagging is best-effort and never fails a drop
                pass
            changed.append(
                {
                    "part": str(part.name),
                    "slot": int(change.slot),
                    "material": str(assigned.name),
                    "unique": bool(change.unique),
                }
            )
            if str(part.name) not in locked:
                locked.append(str(part.name))
        try:
            view_layer = getattr(context, "view_layer", None)
            if view_layer is not None:
                view_layer.update()
        except Exception:  # noqa: BLE001 - headless or mid-load contexts may not have one
            pass
    finally:
        adapter.end_internal_drop(context, previous_guard)
    _tag_redraw(context)
    if mode == drops_core.MODE_LINKED:
        count = len(changed)
        verb = f"{action} on {count} part" + ("" if count == 1 else "s")
    elif mode == drops_core.MODE_UNIQUE:
        verb = f"{action} (unique copy)"
    else:
        verb = action
    toast = drops_core.toast_text(verb, label)
    library.show_toast(toast, seconds=2.5)
    # One undo step for the whole drop: every slot change above is inside this one push.
    push_undo(context, f"{action}: {label}")
    return {
        "mode": plan.mode,
        "source": source.reference(),
        "material": str(material.name),
        "label": label,
        "target_part": str(obj.name),
        "target_slot": int(slot),
        "hit_location": [float(v) for v in point],
        "replaced_key": plan.replaced_key,
        "changed": changed,
        "locked": locked,
        "toast": toast,
    }


def source_from_reference(reference: str) -> drops_core.DropSource | None:
    """Build a drop source from ``finish_id``, ``asset:<library>/<name>`` or ``material:<name>``."""
    text = str(reference or "").strip()
    if not text:
        return None
    if text.startswith("material:"):
        name = text.split(":", 1)[1]
        return drops_core.DropSource(material_name=name, label=name)
    try:
        target = finish_rules.rules_core.parse_target(text)
    except rules_error_types():
        return None
    if target.kind == finish_rules.rules_core.KIND_ASSET:
        label = str(target.asset_name or "")
        return drops_core.DropSource(
            asset_library=target.library, asset_name=target.asset_name, label=label
        )
    return drops_core.DropSource(finish_id=target.finish_id, label=str(target.finish_id or ""))


def rules_error_types() -> tuple[type[BaseException], ...]:
    return (finish_rules.rules_core.RuleError, ValueError)


def source_from_asset(asset: library.library_core.LibraryAsset) -> drops_core.DropSource:
    if asset.finish_id:
        return drops_core.DropSource(finish_id=asset.finish_id, label=asset.name)
    return drops_core.DropSource(
        asset_library=asset.library, asset_name=asset.name, label=asset.name
    )


def _parse_relative_asset_identifier(text: str) -> tuple[str, str]:
    """Split an asset drag's ``relative_asset_identifier`` into ``(id_type, name)``."""
    parts = [part for part in str(text or "").replace("\\", "/").split("/") if part]
    for marker in ("Material", "ShaderNodeTree", "Object", "World"):
        if marker in parts:
            index = parts.index(marker)
            return marker, "/".join(parts[index + 1 :])
    if len(parts) >= 2:
        return parts[-2], parts[-1]
    return "", parts[-1] if parts else ""


def resolve_asset_reference(
    library_type: str = "", library_identifier: str = "", relative_identifier: str = ""
) -> tuple[library.library_core.LibraryAsset | None, drops_core.DropSource | None]:
    """Resolve the asset-reference properties an Asset Shelf drag passes to an operator."""
    id_type, name = _parse_relative_asset_identifier(relative_identifier)
    if id_type and id_type not in ("Material", ""):
        return None, None
    if not name:
        return None, None
    identifier = str(library_identifier or "").strip()
    index = library.get_index()
    matches = [asset for asset in index.assets if asset.name == name]
    if identifier and identifier not in ("ALL", "LOCAL"):
        preferred = [asset for asset in matches if asset.library == identifier]
        if preferred:
            matches = preferred
    if not matches:
        return None, None
    matches.sort(
        key=lambda item: (library.library_core.library_rank(item.library), item.name.lower())
    )
    asset = matches[0]
    return asset, source_from_asset(asset)


# ---------------------------------------------------------------------------
# Clipboard (Shift-click eyedropper)


def read_clipboard(scene) -> drops_core.ClipboardEntry | None:
    if scene is None:
        return None
    try:
        raw = str(scene.get(CLIPBOARD_KEY, "") or "")
    except Exception:  # noqa: BLE001
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    entry = drops_core.ClipboardEntry.from_dict({str(k): str(v) for k, v in data.items()})
    return None if entry.source().is_empty else entry


def write_clipboard(scene, entry: drops_core.ClipboardEntry) -> None:
    if scene is None:
        return
    scene[CLIPBOARD_KEY] = json.dumps(entry.to_dict(), sort_keys=True)


def clear_clipboard(scene) -> None:
    if scene is not None and CLIPBOARD_KEY in scene:
        try:
            del scene[CLIPBOARD_KEY]
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# Operators


def _hit_under_mouse(context, event) -> dict[str, Any] | None:
    """Raycast the 3D viewport under the mouse; returns the hit or ``None``."""
    try:
        from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
    except Exception:  # noqa: BLE001
        return None
    window = getattr(context, "window", None) or bpy.context.window
    if window is None:
        return None
    for area in window.screen.areas:
        if area.type != "VIEW_3D":
            continue
        if not (
            area.x <= event.mouse_x < area.x + area.width
            and area.y <= event.mouse_y < area.y + area.height
        ):
            continue
        region = next((item for item in area.regions if item.type == "WINDOW"), None)
        rv3d = next((space.region_3d for space in area.spaces if space.type == "VIEW_3D"), None)
        if region is None or rv3d is None or region.width <= 1 or region.height <= 1:
            continue
        # Region.x / Region.y are window coordinates; the raycast wants region-local pixels.
        local = (
            float(event.mouse_x - region.x),
            float(event.mouse_y - region.y),
        )
        origin = region_2d_to_origin_3d(region, rv3d, local)
        direction = region_2d_to_vector_3d(region, rv3d, local)
        hit = raycast_scene(context, origin, direction)
        if hit is None:
            return None
        hit["area"] = area
        return hit
    return None


class PLINTH_OT_drop_finish(bpy.types.Operator):
    """Drop a finish (or any Blender material asset) onto the part under the cursor."""

    bl_idname = "plinth.drop_finish"
    bl_label = "Drop Finish"
    bl_description = (
        "Apply a finish to the part under the cursor with the Library's Drop applies to "
        "setting (This part, All parts with the same finish, A new copy)"
    )
    # No UNDO flag: perform_drop pushes exactly one undo step (also for Python-invoked drops).
    bl_options = {"REGISTER"}

    finish_id: bpy.props.StringProperty(name="Finish Id", default="")  # type: ignore[valid-type]
    asset_library: bpy.props.StringProperty(name="Asset Library", default="")  # type: ignore[valid-type]
    asset_name: bpy.props.StringProperty(name="Asset Name", default="")  # type: ignore[valid-type]
    material_name: bpy.props.StringProperty(name="Material Name", default="")  # type: ignore[valid-type]
    label: bpy.props.StringProperty(name="Label", default="")  # type: ignore[valid-type]
    asset: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Asset Reference",
        description="finish id, asset:<library>/<material name> or material:<name>",
        default="",
    )
    object_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Part",
        description="Target part object name (empty = find the part nearest the hit location)",
        default="",
    )
    face_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Face Index",
        description="Polygon hit by the drop raycast (chooses the material slot under the cursor)",
        default=-1,
        min=-1,
    )
    use_hit_location: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Use Hit Location",
        description="Find the target part and face from the world-space hit location",
        default=False,
    )
    hit_location: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Hit Location",
        description="World-space point of the drop on the part",
        size=3,
        default=(0.0, 0.0, 0.0),
    )

    def _source(self) -> drops_core.DropSource:
        if str(self.asset or "").strip():
            source = source_from_reference(str(self.asset))
            if source is not None:
                # Keep the caller's label only; otherwise perform_drop names the material.
                return drops_core.DropSource(
                    finish_id=source.finish_id,
                    asset_library=source.asset_library,
                    asset_name=source.asset_name,
                    material_name=source.material_name,
                    label=str(self.label or ""),
                )
        return drops_core.DropSource(
            finish_id=str(self.finish_id or ""),
            asset_library=str(self.asset_library or ""),
            asset_name=str(self.asset_name or ""),
            material_name=str(self.material_name or ""),
            label=str(self.label or ""),
        )

    def execute(self, context):
        source = self._source()
        try:
            summary = _adapter().drop_material_source(
                context,
                source,
                object_name=str(self.object_name or ""),
                face_index=int(self.face_index),
                use_hit_location=bool(self.use_hit_location),
                hit_location=tuple(self.hit_location),
            )
        except drops_core.DropError as exc:
            self.report({"ERROR"}, f"Drop failed: {exc}")
            return {"CANCELLED"}
        except library.LibraryError as exc:
            self.report({"ERROR"}, f"Drop failed: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, summary.get("toast") or "Finish dropped")
        return {"FINISHED"}


class PLINTH_OT_pick_finish(bpy.types.Operator):
    """Shift-click eyedropper: pick up a part's finish, then paste it on another part."""

    bl_idname = "plinth.pick_finish"
    bl_label = "Pick / Paste Finish"
    bl_description = (
        "Shift-click a part to pick up its finish; Shift-click another part to paste it"
    )
    # No UNDO flag: the paste goes through perform_drop, which pushes one undo step.
    bl_options = {"REGISTER"}

    object_name: bpy.props.StringProperty(name="Part", default="")  # type: ignore[valid-type]
    face_index: bpy.props.IntProperty(name="Face Index", default=-1, min=-1)  # type: ignore[valid-type]
    use_hit_location: bpy.props.BoolProperty(name="Use Hit Location", default=False)  # type: ignore[valid-type]
    hit_location: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Hit Location", size=3, default=(0.0, 0.0, 0.0)
    )

    def invoke(self, context, event):
        hit = _hit_under_mouse(context, event)
        if hit is None or getattr(hit["object"], "type", "") != "MESH":
            return {"PASS_THROUGH"}
        self.object_name = str(hit["object"].name)
        self.face_index = int(hit["face_index"])
        self.use_hit_location = True
        self.hit_location = tuple(hit["location"])
        return self.execute(context)

    def execute(self, context):
        scene = getattr(context, "scene", None) or bpy.context.scene
        try:
            obj, slot, point = resolve_drop_target(
                context,
                object_name=str(self.object_name or ""),
                face_index=int(self.face_index),
                use_hit_location=bool(self.use_hit_location),
                hit_location=tuple(self.hit_location),
            )
        except drops_core.DropError as exc:
            self.report({"ERROR"}, f"Pick/Paste failed: {exc}")
            return {"CANCELLED"}
        materials = list(getattr(obj.data, "materials", []) or [])
        material = materials[slot] if 0 <= slot < len(materials) else None
        clipboard = read_clipboard(scene)
        if clipboard is None:
            if material is None:
                self.report({"WARNING"}, f"{obj.name} has no finish to pick up")
                return {"CANCELLED"}
            source = library.source_from_material(material)
            entry = drops_core.ClipboardEntry(
                finish_id=source.finish_id,
                asset_library=source.asset_library,
                asset_name=source.asset_name,
                material_name=source.material_name,
                label=source.label or library.material_finish_name(material),
            )
            write_clipboard(scene, entry)
            toast = drops_core.toast_text("Picked", entry.label)
            library.show_toast(toast, seconds=2.5)
            self.report({"INFO"}, toast)
            return {"FINISHED"}
        try:
            summary = _adapter().drop_material_source(
                context,
                clipboard.source(),
                drops_core.MODE_REPLACE,
                object_name=str(obj.name),
                face_index=int(self.face_index),
                use_hit_location=bool(self.use_hit_location),
                hit_location=point,
                slot=int(slot),
                action="Pasted",
            )
        except (drops_core.DropError, library.LibraryError) as exc:
            self.report({"ERROR"}, f"Paste failed: {exc}")
            return {"CANCELLED"}
        clear_clipboard(scene)
        self.report({"INFO"}, summary.get("toast") or "Finish pasted")
        return {"FINISHED"}


class PLINTH_OT_asset_drag(bpy.types.Operator):
    """Scripted finish drop by asset reference (the Stage 04 test and capture path)."""

    bl_idname = "plinth.asset_drag"
    bl_label = "Drag Finish from Shelf"
    bl_description = "Drag this asset into the viewport to drop it on a part"
    bl_options = {"REGISTER"}

    asset_library_type: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Library Type",
        items=(
            ("ALL", "All Libraries", ""),
            ("LOCAL", "Current File", ""),
            ("ESSENTIALS", "Essentials", ""),
            ("CUSTOM", "Custom Library", ""),
        ),
        default="CUSTOM",
    )
    asset_library_identifier: bpy.props.StringProperty(name="Library", default="")  # type: ignore[valid-type]
    relative_asset_identifier: bpy.props.StringProperty(name="Asset", default="")  # type: ignore[valid-type]
    asset: bpy.props.StringProperty(name="Asset Reference", default="")  # type: ignore[valid-type]
    object_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Part",
        description=(
            "Target part object name for a headless/scripted drop "
            "(empty = the active mesh, or the part under the cursor in the GUI)"
        ),
        default="",
    )
    face_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Face Index",
        description="Polygon hit by the drop raycast (chooses the material slot under the cursor)",
        default=-1,
        min=-1,
    )
    use_hit_location: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Use Hit Location",
        description="Find the target part and face from the world-space hit location",
        default=False,
    )
    hit_location: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Hit Location",
        description="World-space point of the drop on the part",
        size=3,
        default=(0.0, 0.0, 0.0),
    )

    def _source(self) -> drops_core.DropSource | None:
        if str(self.asset or "").strip():
            return source_from_reference(str(self.asset))
        _asset, source = resolve_asset_reference(
            str(self.asset_library_type),
            str(self.asset_library_identifier),
            str(self.relative_asset_identifier),
        )
        return source

    def execute(self, context):
        """Scripted/headless drop path: resolves the shelf asset and calls perform_drop."""
        source = self._source()
        if source is None:
            self.report({"WARNING"}, "This asset is not a material finish that can be dropped")
            return {"CANCELLED"}
        object_name = str(self.object_name or "")
        use_hit_location = bool(self.use_hit_location)
        if not object_name and not use_hit_location:
            active = getattr(context, "active_object", None)
            if active is not None and getattr(active, "type", "") == "MESH":
                object_name = str(active.name)
        if not object_name and not use_hit_location:
            self.report({"WARNING"}, "Drop a finish onto a mesh part")
            return {"CANCELLED"}
        try:
            summary = _adapter().drop_material_source(
                context,
                source,
                object_name=object_name,
                face_index=int(self.face_index),
                use_hit_location=use_hit_location,
                hit_location=tuple(self.hit_location),
            )
        except (drops_core.DropError, library.LibraryError) as exc:
            self.report({"ERROR"}, f"Drop failed: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, summary.get("toast") or "Finish dropped")
        return {"FINISHED"}

    def invoke(self, context, event):
        self._source_value = self._source()
        if self._source_value is None:
            self.report({"WARNING"}, "This asset is not a material finish that can be dropped")
            return {"CANCELLED"}
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type in {"ESC", "RIGHTMOUSE"}:
            return {"CANCELLED"}
        if event.type == "WINDOW_DEACTIVATE":
            return {"CANCELLED"}
        if event.type != "LEFTMOUSE" or event.value != "RELEASE":
            return {"RUNNING_MODAL"}
        hit = _hit_under_mouse(context, event)
        if hit is None or getattr(hit["object"], "type", "") != "MESH":
            self.report({"WARNING"}, "Drop a finish onto a mesh part")
            return {"CANCELLED"}
        # Stage 01b Step B: the mode comes from the Library header's Drop applies to setting
        # (Blender's native asset drop does not pass modifier keys to Python).
        source = self._source_value
        if source is None:
            return {"CANCELLED"}
        try:
            summary = _adapter().drop_material_source(
                context,
                source,
                object_name=str(hit["object"].name),
                face_index=int(hit["face_index"]),
                use_hit_location=True,
                hit_location=tuple(hit["location"]),
            )
        except (drops_core.DropError, library.LibraryError) as exc:
            self.report({"ERROR"}, f"Drop failed: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, summary.get("toast") or "Finish dropped")
        return {"FINISHED"}


class PLINTH_OT_library_refresh(bpy.types.Operator):
    """Rescan Blender asset libraries for the Library panel."""

    bl_idname = "plinth.library_refresh"
    bl_label = "Refresh Library"
    bl_description = "Rescan the asset libraries and rebuild the Library thumbnails"

    def execute(self, context):
        try:
            index = library.refresh_library()
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, f"Library refresh failed: {exc}")
            return {"CANCELLED"}
        message = f"Library: {len(index.assets)} assets in {index.elapsed_ms:.0f} ms"
        if index.warnings:
            message += f", {len(index.warnings)} warnings"
        library.show_toast(message, seconds=2.5)
        self.report({"INFO"}, message)
        return {"FINISHED"}


class PLINTH_OT_library_save_finish(bpy.types.Operator):
    """Save the selected part's material to My Finishes as a Blender material asset."""

    bl_idname = "plinth.library_save_finish"
    bl_label = "Save to My Finishes"
    bl_description = (
        "Mark this material as an asset (preview + catalog) and save it into the My Finishes "
        "folder, a plain folder of .blend files Blender's Asset Browser can use"
    )
    bl_options = {"REGISTER"}

    material_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Material",
        description="Material to save (empty = the active object's active material)",
        default="",
    )
    name: bpy.props.StringProperty(name="Asset Name", default="")  # type: ignore[valid-type]

    def _material(self, context):
        if str(self.material_name or ""):
            return bpy.data.materials.get(str(self.material_name))
        from . import finish_inspector

        return finish_inspector.active_material(context)

    def execute(self, context):
        material = self._material(context)
        if material is None:
            self.report({"WARNING"}, "Select a part with a material first")
            return {"CANCELLED"}
        try:
            saved = library.save_material_to_my_finishes(material, str(self.name or ""))
        except library.LibraryError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        library.refresh_library()
        message = f"Saved to My Finishes: {saved['name']}"
        library.show_toast(message, seconds=3.0)
        self.report({"INFO"}, f"{message} ({Path(saved['path']).name})")
        return {"FINISHED"}


class PLINTH_OT_library_toggle_favourite(bpy.types.Operator):
    """Toggle the Favourites star for a Library asset."""

    bl_idname = "plinth.library_toggle_favourite"
    bl_label = "Toggle Favourite"
    bl_description = "Add or remove this asset from Favourites"

    asset_key: bpy.props.StringProperty(name="Asset Key", default="")  # type: ignore[valid-type]

    def execute(self, context):
        if not str(self.asset_key or ""):
            self.report({"WARNING"}, "No asset selected")
            return {"CANCELLED"}
        favourites = library.toggle_favourite(str(self.asset_key))
        state = "added to" if str(self.asset_key) in favourites else "removed from"
        self.report({"INFO"}, f"{self.asset_key} {state} Favourites")
        return {"FINISHED"}


class PLINTH_OT_library_open_folder(bpy.types.Operator):
    """Open the My Finishes folder (or presets folder) in the file browser."""

    bl_idname = "plinth.library_open_folder"
    bl_label = "Open Finishes Folder"
    bl_description = (
        "Open the My Finishes folder so it can be added in plain Blender's Asset Browser"
    )

    which: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Folder",
        items=(
            (
                "MY_FINISHES",
                "My Finishes",
                "Plain folder of .blend files with saved material assets",
            ),
            ("RULES", "Finish Rules Presets", "User config folder with Finish Rule JSON presets"),
        ),
        default="MY_FINISHES",
    )

    def execute(self, context):
        folder = (
            library.my_finishes_dir() if self.which == "MY_FINISHES" else library.rules_config_dir()
        )
        try:
            bpy.ops.wm.path_open(filepath=str(folder))
        except Exception as exc:  # noqa: BLE001
            self.report({"INFO"}, f"Folder: {folder} ({exc})")
            return {"FINISHED"}
        return {"FINISHED"}


def _row_objects(scene, name: str) -> list[Any]:
    """Objects a Scene tree row selects: the mesh itself, or the meshes under an assembly."""
    from ..core import scene_tree

    objects = list(scene.objects)
    tree_objects = [
        scene_tree.TreeObject(
            name=str(obj.name),
            kind=scene_tree.kind_for_type(getattr(obj, "type", "")),
            parent=str(obj.parent.name) if getattr(obj, "parent", None) is not None else "",
            hidden=bool(getattr(obj, "hide_viewport", False) or obj.hide_get()),
        )
        for obj in objects
    ]
    rows = scene_tree.build_rows(tree_objects)
    row = next((item for item in rows if item.name == name), None)
    if row is None:
        return []
    names = row.select or (name,)
    return [obj for obj in objects if str(obj.name) in names]


class PLINTH_OT_scene_tree_select(bpy.types.Operator):
    """Select the part(s) of a Scene tree row."""

    bl_idname = "plinth.scene_tree_select"
    bl_label = "Select Scene Tree Row"
    bl_description = "Select the part, or every part under the assembly, of this Scene tree row"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Name", default="")  # type: ignore[valid-type]
    additive: bpy.props.BoolProperty(name="Additive", default=False)  # type: ignore[valid-type]

    def execute(self, context):
        scene = context.scene
        targets = _row_objects(scene, str(self.name or ""))
        if not targets:
            self.report({"WARNING"}, f"No part named {self.name!r}")
            return {"CANCELLED"}
        if not self.additive:
            for obj in list(context.view_layer.objects):
                try:
                    obj.select_set(False)
                except Exception:  # noqa: BLE001
                    pass
        for obj in targets:
            try:
                obj.select_set(True)
            except Exception:  # noqa: BLE001
                pass
        try:
            context.view_layer.objects.active = targets[0]
        except Exception:  # noqa: BLE001
            pass
        return {"FINISHED"}


class PLINTH_OT_scene_tree_hide(bpy.types.Operator):
    """Hide or show a part (or assembly) from the Scene tree."""

    bl_idname = "plinth.scene_tree_hide"
    bl_label = "Toggle Scene Tree Visibility"
    bl_description = "Hide or show this part in the viewport"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Name", default="")  # type: ignore[valid-type]
    visible: bpy.props.BoolProperty(name="Visible", default=True)  # type: ignore[valid-type]

    def execute(self, context):
        obj = bpy.data.objects.get(str(self.name or ""))
        if obj is None:
            self.report({"WARNING"}, f"No object named {self.name!r}")
            return {"CANCELLED"}
        try:
            obj.hide_viewport = not bool(self.visible)
            obj.hide_set(not bool(self.visible))
        except Exception:  # noqa: BLE001
            pass
        return {"FINISHED"}


class PLINTH_OT_scene_tree_isolate(bpy.types.Operator):
    """Isolate a part (or assembly): hide everything else; run again on it to clear."""

    bl_idname = "plinth.scene_tree_isolate"
    bl_label = "Isolate Scene Tree Row"
    bl_description = "Show only this part (and its children); empty name clears the isolation"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Name", default="")  # type: ignore[valid-type]

    def execute(self, context):
        scene = context.scene
        state = library.state()
        target = str(self.name or "")
        if target and state.tree_isolated == target:
            target = ""
        keep: set[str] | None = None
        if target:
            from ..core import scene_tree

            objects = list(scene.objects)
            tree_objects = [
                scene_tree.TreeObject(
                    name=str(obj.name),
                    kind=scene_tree.kind_for_type(getattr(obj, "type", "")),
                    parent=str(obj.parent.name) if getattr(obj, "parent", None) is not None else "",
                    hidden=bool(getattr(obj, "hide_viewport", False) or obj.hide_get()),
                )
                for obj in objects
            ]
            keep = scene_tree.isolate_targets(tree_objects, target)
        for obj in scene.objects:
            try:
                if keep is None:
                    visible = str(obj.name) not in state.tree_hidden
                else:
                    visible = str(obj.name) in keep and str(obj.name) not in state.tree_hidden
                obj.hide_set(not visible)
            except Exception:  # noqa: BLE001
                continue
        state.tree_isolated = target
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Keymaps (Shift-click eyedropper in the 3D Viewport)


# Signatures added to the add-on "3D View" keymap. We store plain tuples, never RNA
# pointers: opening the Studio template can rebuild keyconfigs, which would leave stored
# KeyMapItem references dangling and crash on unregister.
_KEYMAP_SIGNATURES: set[tuple] = set()


def _camera_view_bindings() -> list[tuple[str, dict[str, Any]]]:
    bindings: list[tuple[str, dict[str, Any]]] = []
    for key in ("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN"):
        for mod in ("ctrl", "oskey"):
            bindings.append(
                ("plinth.cam_view", {"type": key, "value": "PRESS", mod: True, "alt": True})
            )
    for number in range(1, 8):
        for mod in ("ctrl", "oskey"):
            bindings.append(
                (
                    "plinth.cam_view",
                    {"type": f"NUMPAD_{number}", "value": "PRESS", mod: True, "alt": True},
                )
            )
    return bindings


def camera_keymap_bindings() -> list[tuple[str, dict[str, Any]]]:
    """All Studio camera bindings except the Navigate tool's LMB drag/click (Stage 05c)."""
    bindings: list[tuple[str, dict[str, Any]]] = [
        # Pan: MMB drag, Ctrl/Cmd+Shift+LMB drag.
        ("plinth.cam_pan", {"type": "MIDDLEMOUSE", "value": "PRESS"}),
        ("plinth.cam_pan", {"type": "LEFTMOUSE", "value": "PRESS", "shift": True, "ctrl": True}),
        ("plinth.cam_pan", {"type": "LEFTMOUSE", "value": "PRESS", "shift": True, "oskey": True}),
        # Dolly: wheel, Alt+RMB drag, Alt+Shift+LMB drag, trackpad two-finger swipe.
        ("plinth.cam_dolly", {"type": "WHEELUPMOUSE", "value": "PRESS"}),
        ("plinth.cam_dolly", {"type": "WHEELDOWNMOUSE", "value": "PRESS"}),
        ("plinth.cam_dolly", {"type": "RIGHTMOUSE", "value": "PRESS", "alt": True}),
        (
            "plinth.cam_dolly",
            {"type": "LEFTMOUSE", "value": "PRESS", "alt": True, "shift": True},
        ),
        ("plinth.cam_dolly", {"type": "TRACKPADPAN", "value": "ANY", "any": True}),
        # Field of view: Alt+wheel, trackpad pinch.
        ("plinth.cam_fov", {"type": "WHEELUPMOUSE", "value": "PRESS", "alt": True}),
        ("plinth.cam_fov", {"type": "WHEELDOWNMOUSE", "value": "PRESS", "alt": True}),
        ("plinth.cam_fov", {"type": "TRACKPADZOOM", "value": "ANY", "any": True}),
        # Twist: Ctrl/Cmd+Alt+wheel.
        (
            "plinth.cam_twist",
            {"type": "WHEELUPMOUSE", "value": "PRESS", "ctrl": True, "alt": True},
        ),
        (
            "plinth.cam_twist",
            {"type": "WHEELDOWNMOUSE", "value": "PRESS", "ctrl": True, "alt": True},
        ),
        (
            "plinth.cam_twist",
            {"type": "WHEELUPMOUSE", "value": "PRESS", "oskey": True, "alt": True},
        ),
        (
            "plinth.cam_twist",
            {"type": "WHEELDOWNMOUSE", "value": "PRESS", "oskey": True, "alt": True},
        ),
        # Set target (Point) and cameras.
        (
            "plinth.cam_set_target",
            {"type": "RIGHTMOUSE", "value": "PRESS", "ctrl": True, "alt": True},
        ),
        (
            "plinth.cam_set_target",
            {"type": "RIGHTMOUSE", "value": "PRESS", "oskey": True, "alt": True},
        ),
        ("plinth.cam_add", {"type": "P", "value": "PRESS"}),
        ("plinth.cam_cycle", {"type": "N", "value": "PRESS", "shift": True}),
        ("plinth.cam_frame", {"type": "HOME", "value": "PRESS"}),
        ("plinth.cam_frame", {"type": "NUMPAD_PERIOD", "value": "PRESS"}),
    ]
    bindings.extend(_camera_view_bindings())
    return bindings


def _keymap_signature(idname: str, spec: dict[str, Any]) -> tuple:
    return (
        idname,
        str(spec.get("type", "")),
        str(spec.get("value", "")),
        bool(spec.get("any", False)),
        bool(spec.get("shift", False)),
        bool(spec.get("ctrl", False)),
        bool(spec.get("alt", False)),
        bool(spec.get("oskey", False)),
    )


def _item_flag(item, name: str) -> bool:
    """Read a keymap item modifier flag; Blender reports ``-1`` for an unset flag."""
    return int(getattr(item, name, 0) or 0) > 0


def _item_signature(item) -> tuple:
    return (
        str(item.idname),
        str(item.type),
        str(item.value),
        _item_flag(item, "any"),
        _item_flag(item, "shift"),
        _item_flag(item, "ctrl"),
        _item_flag(item, "alt"),
        _item_flag(item, "oskey"),
    )


def register_keymaps() -> None:
    """Register the add-on 3D View bindings once: Shift+click eyedropper and the cameras.

    Stage 05c puts every Studio camera keymap item that is not part of the Navigate tool in
    this one add-on keymap. Registration is idempotent: existing matching items are not
    duplicated, and ``unregister_keymaps`` removes exactly what this function added. The
    camera operators poll False outside the Studio workspace, so Layout keeps stock Blender.
    """
    kc = _keymap_config()
    if kc is None:
        return
    try:
        km = kc.keymaps.get("3D View")
        if km is None:
            km = kc.keymaps.new(name="3D View", space_type="VIEW_3D")
        existing = {_item_signature(item) for item in km.keymap_items}
        pick_spec = {
            "type": "LEFTMOUSE",
            "value": "PRESS",
            "any": False,
            "shift": True,
            "ctrl": False,
            "alt": False,
        }
        bindings: list[tuple[str, dict[str, Any]]] = [("plinth.pick_finish", pick_spec)]
        bindings.extend(camera_keymap_bindings())
        for idname, spec in bindings:
            signature = _keymap_signature(idname, spec)
            if signature in existing:
                continue
            kwargs: dict[str, Any] = {
                "type": spec.get("type", "PRESS"),
                "value": spec.get("value", "PRESS"),
                "any": bool(spec.get("any", False)),
                "shift": bool(spec.get("shift", False)),
                "ctrl": bool(spec.get("ctrl", False)),
                "alt": bool(spec.get("alt", False)),
                "oskey": bool(spec.get("oskey", False)),
            }
            km.keymap_items.new(idname, **kwargs)
            _KEYMAP_SIGNATURES.add(signature)
            existing.add(signature)
    except Exception:  # noqa: BLE001
        return


def unregister_keymaps() -> None:
    global _KEYMAP_SIGNATURES
    signatures = set(_KEYMAP_SIGNATURES)
    _KEYMAP_SIGNATURES = set()
    if not signatures:
        return
    kc = _keymap_config()
    if kc is None:
        return
    try:
        km = kc.keymaps.get("3D View")
        if km is None:
            return
        matches = [
            item for item in km.keymap_items if _item_signature(item) in signatures
        ]
        for item in matches:
            try:
                km.keymap_items.remove(item)
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        return


drops_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_drop_finish,
    PLINTH_OT_pick_finish,
    PLINTH_OT_asset_drag,
    PLINTH_OT_library_refresh,
    PLINTH_OT_library_save_finish,
    PLINTH_OT_library_toggle_favourite,
    PLINTH_OT_library_open_folder,
    PLINTH_OT_scene_tree_select,
    PLINTH_OT_scene_tree_hide,
    PLINTH_OT_scene_tree_isolate,
)

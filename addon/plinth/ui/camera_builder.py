# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read and write the Studio camera as ordinary Blender camera objects (Stage 05c).

Every operation writes native data only: the camera object's ``matrix_world`` and its
``Camera`` data (lens, type, shift, sensor, DOF). The only Plinth metadata are custom
properties on the camera object: ``plinth_target_distance`` (the derived target), the
saved snapshot JSON (``plinth_saved``), the lock flag (``plinth_locked``) and small UI
state flags. No parents, constraints or drivers are ever added.
"""

from __future__ import annotations

import json
import math
from typing import Any

import bpy
from mathutils import Matrix, Quaternion, Vector

from ..core import camera as core
from ..core import lighting as lighting_core

KEY_FREE = "plinth_free_camera"
KEY_COLLECTION = "plinth_studio_collection"
KEY_SOFTBOX = lighting_core.KEY_SOFTBOX


def _scene(context=None):
    scene = getattr(context, "scene", None) if context is not None else None
    if scene is None:
        scene = bpy.context.scene
    return scene


def _view_layer(context=None):
    layer = getattr(context, "view_layer", None) if context is not None else None
    if layer is not None:
        return layer
    try:
        return bpy.context.view_layer
    except Exception:  # noqa: BLE001
        return None


def update_scene(context=None) -> None:
    """Flush matrix changes to the depsgraph (safe headlessly)."""
    try:
        layer = _view_layer(context)
        if layer is not None:
            layer.update()
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Camera identity, collection and list


def is_camera(obj) -> bool:
    return obj is not None and getattr(obj, "type", "") == "CAMERA"


def is_free_camera(obj) -> bool:
    if obj is None:
        return False
    try:
        if obj.get(KEY_FREE):
            return True
    except Exception:  # noqa: BLE001
        pass
    return bool(getattr(obj, "name", "") == core.FREE_CAMERA_NAME and is_camera(obj))


def is_named_camera(obj) -> bool:
    return is_camera(obj) and not is_free_camera(obj)


def cameras_collection(scene, *, create: bool = True):
    """Return the ``Cameras`` collection, creating and linking it when asked."""
    collection = bpy.data.collections.get(core.CAMERAS_COLLECTION)
    if collection is None:
        if not create:
            return None
        collection = bpy.data.collections.new(core.CAMERAS_COLLECTION)
        collection[KEY_COLLECTION] = "cameras"
    try:
        if collection.name not in scene.collection.children:
            scene.collection.children.link(collection)
    except Exception:  # noqa: BLE001
        pass
    return collection


def _default_free_camera_matrix(scene) -> tuple[list[list[float]], float]:
    """Frame the model like the Studio preset does; fall back to a simple front view."""
    from . import lighting_builder

    try:
        bounds = lighting_builder.model_bounds(scene)
    except Exception:  # noqa: BLE001
        bounds = {"points": [], "centre": (0.0, 0.0, 0.0), "dims": (0.2, 0.2, 0.2)}
    centre = bounds.get("centre") or (0.0, 0.0, 0.0)
    if not bounds.get("points"):
        centre = (0.0, 0.0, 0.0)
        distance = 2.0
        matrix = core.matrix_from_spherical(
            centre, distance, -45.0, core.ISO_INCLINATION_DEG, 0.0
        )
        return matrix, distance
    dims = bounds["dims"]
    # Build the orientation first at unit distance, then fit the product's bounding box
    # into the rendered camera frame (lens, sensor and aspect) so the product fills most
    # of the frame instead of being a speck.
    probe = core.matrix_from_spherical(
        centre, 1.0, -45.0, core.ISO_INCLINATION_DEG, 0.0
    )
    right, up, back = core.axes_from_matrix(probe)
    forward = (-back[0], -back[1], -back[2])
    distance = core.frame_fit_distance(
        dims,
        right,
        up,
        forward,
        lens_mm=core.LENS_MM_DEFAULT,
        aspect=_aspect(scene),
    )
    matrix = core.matrix_from_spherical(
        centre, distance, -45.0, core.ISO_INCLINATION_DEG, 0.0
    )
    return matrix, distance


def ensure_free_camera(scene=None, context=None):
    """Return the ``Free Camera`` object, creating it in the ``Cameras`` collection once."""
    scene = _scene(context) if scene is None else scene
    collection = cameras_collection(scene, create=True)
    existing = bpy.data.objects.get(core.FREE_CAMERA_NAME)
    if is_camera(existing):
        try:
            existing[KEY_FREE] = True
            if existing.name not in collection.objects:
                collection.objects.link(existing)
        except Exception:  # noqa: BLE001
            pass
        return existing
    data = bpy.data.cameras.get(core.FREE_CAMERA_NAME)
    if data is None:
        data = bpy.data.cameras.new(core.FREE_CAMERA_NAME)
    data.lens = core.LENS_MM_DEFAULT
    data.lens_unit = core.LENS_UNIT_MM
    data.sensor_width = core.SENSOR_WIDTH_DEFAULT
    data.sensor_height = core.SENSOR_HEIGHT_DEFAULT
    data.clip_start = 0.001
    data.clip_end = 1000.0
    camera = bpy.data.objects.new(core.FREE_CAMERA_NAME, data)
    camera[KEY_FREE] = True
    camera[core.KEY_NAMED] = True
    camera[core.KEY_LOCKED] = False
    matrix, distance = _default_free_camera_matrix(scene)
    camera.matrix_world = Matrix(matrix)
    camera[core.KEY_TARGET_DISTANCE] = float(distance)
    collection.objects.link(camera)
    if getattr(scene, "camera", None) is None:
        scene.camera = camera
    update_scene(context)
    return camera


def ensure_camera_ready(scene=None, context=None):
    """Make sure the Free camera exists; used when the camera UI/operators are first used."""
    return ensure_free_camera(scene, context=context)


def scene_camera(scene, context=None):
    """Return the active camera object (``scene.camera``, else the active object, else Free)."""
    ensure_free_camera(scene, context=context)
    camera = getattr(scene, "camera", None)
    if is_camera(camera):
        return camera
    layer = _view_layer(context)
    active = getattr(getattr(layer, "objects", None), "active", None) if layer is not None else None
    if is_camera(active):
        return active
    return bpy.data.objects.get(core.FREE_CAMERA_NAME)


def panel_camera(context):
    """Camera shown in the Inspector: the active camera object, else ``scene.camera``."""
    scene = _scene(context)
    ensure_free_camera(scene, context=context)
    layer = _view_layer(context)
    active = getattr(getattr(layer, "objects", None), "active", None) if layer is not None else None
    if is_camera(active):
        return active
    if is_camera(getattr(scene, "camera", None)):
        return scene.camera
    return bpy.data.objects.get(core.FREE_CAMERA_NAME)


def camera_list(scene, context=None) -> tuple[core.CameraEntry, ...]:
    """Return the Camera list rows: Free Camera first, lock and (unsaved) flags."""
    ensure_free_camera(scene, context=context)
    entries: list[core.CameraEntry] = []
    for obj in bpy.data.objects:
        if not is_camera(obj):
            continue
        try:
            if obj.name not in scene.objects:
                continue
        except Exception:  # noqa: BLE001
            continue
        entries.append(
            core.CameraEntry(
                name=str(obj.name),
                locked=is_locked(obj),
                unsaved=is_unsaved(obj, scene),
                is_free=is_free_camera(obj),
            )
        )
    return core.ordered_entries(entries)


def select_camera(scene, name: str, context=None):
    """Make the named camera ``scene.camera`` and the active object."""
    obj = bpy.data.objects.get(name)
    if not is_camera(obj):
        return None
    try:
        if obj.name not in scene.objects:
            cameras_collection(scene, create=True).objects.link(obj)
    except Exception:  # noqa: BLE001
        pass
    scene.camera = obj
    layer = _view_layer(context)
    if layer is not None:
        try:
            for other in list(layer.objects):
                other.select_set(False)
        except Exception:  # noqa: BLE001
            pass
        try:
            obj.select_set(True)
            layer.objects.active = obj
        except Exception:  # noqa: BLE001
            pass
    update_scene(context)
    return obj


def cycle_camera(scene, context=None):
    """Make the next camera in the Camera list active (``Shift+N``)."""
    entries = camera_list(scene, context=context)
    if not entries:
        return None
    current = getattr(scene, "camera", None)
    names = [entry.name for entry in entries]
    if current is not None and current.name in names:
        index = (names.index(current.name) + 1) % len(names)
    else:
        index = 0
    return select_camera(scene, names[index], context=context)


# ---------------------------------------------------------------------------
# Matrix, derived target and small camera-state helpers


def matrix_of(camera) -> list[list[float]]:
    return [[float(value) for value in row] for row in camera.matrix_world]


def write_matrix(camera, matrix) -> None:
    camera.matrix_world = Matrix(matrix)


def _fallback_distance(camera, scene) -> float:
    from . import lighting_builder

    try:
        bounds = lighting_builder.model_bounds(scene)
        if bounds.get("points"):
            centre = Vector(bounds["centre"])
            distance = (camera.matrix_world.translation - centre).length
            if distance > 1.0e-6:
                return float(distance)
            return max(float(bounds["size"]), 1.0e-3)
    except Exception:  # noqa: BLE001
        pass
    return 1.0


def get_distance(camera, scene=None) -> float:
    """The derived-target distance ``d`` (custom prop, with a model-centre fallback)."""
    try:
        value = float(camera.get(core.KEY_TARGET_DISTANCE, 0.0) or 0.0)
        if value > 1.0e-9:
            return value
    except Exception:  # noqa: BLE001
        pass
    return _fallback_distance(camera, _scene(scene))


def set_distance(camera, distance: float) -> None:
    camera[core.KEY_TARGET_DISTANCE] = float(max(float(distance), 1.0e-9))


def target_world(camera, scene=None) -> Vector:
    d = get_distance(camera, scene)
    return Vector(core.target_from_matrix(matrix_of(camera), d))


def spherical_values(camera, scene=None) -> dict[str, float]:
    return core.spherical_from_matrix(matrix_of(camera), get_distance(camera, scene))


def current_mode(camera) -> str:
    try:
        value = str(camera.get(core.KEY_MODE, core.MODE_SPHERICAL) or core.MODE_SPHERICAL)
    except Exception:  # noqa: BLE001
        value = core.MODE_SPHERICAL
    return value if value in {key for key, _label in core.MODE_CHOICES} else core.MODE_SPHERICAL


def stay_above_ground(camera) -> bool:
    try:
        return bool(camera.get(core.KEY_STAY_ABOVE_GROUND, False))
    except Exception:  # noqa: BLE001
        return False


def keep_view_direction(camera) -> bool:
    try:
        return bool(camera.get(core.KEY_KEEP_VIEW_DIRECTION, False))
    except Exception:  # noqa: BLE001
        return False


def is_locked(camera) -> bool:
    if not is_named_camera(camera):
        return False
    try:
        return bool(camera.get(core.KEY_LOCKED, False))
    except Exception:  # noqa: BLE001
        return False


def _aspect(scene) -> float:
    render = scene.render
    width = max(int(getattr(render, "resolution_x", 1920) or 1920), 1)
    height = max(int(getattr(render, "resolution_y", 1080) or 1080), 1)
    return float(width) / float(height)


def _frame_pixels(scene) -> float:
    render = scene.render
    height = max(int(getattr(render, "resolution_y", 1080) or 1080), 1)
    return float(max(height, 1))


def _ortho_scale_for(camera, scene) -> float | None:
    data = camera.data
    if str(getattr(data, "type", "PERSP")) == core.LENS_ORTHO:
        return float(data.ortho_scale)
    return None


# ---------------------------------------------------------------------------
# Navigation (all write the active camera object directly)


def _finish_move(camera, scene, matrix, distance, context=None) -> None:
    write_matrix(camera, matrix)
    set_distance(camera, distance)
    update_scene(context)


def tumble_camera(
    camera,
    scene,
    delta_azimuth_deg: float,
    delta_inclination_deg: float,
    *,
    stay_above: bool | None = None,
    context=None,
) -> bool:
    if is_locked(camera):
        return False
    matrix = matrix_of(camera)
    d = get_distance(camera, scene)
    above = stay_above_ground(camera) if stay_above is None else bool(stay_above)
    new_matrix, new_d = core.tumble(
        matrix, d, delta_azimuth_deg, delta_inclination_deg, stay_above_ground=above
    )
    _finish_move(camera, scene, new_matrix, new_d, context)
    return True


def _pan_world_per_pixel(camera, scene) -> float:
    d = get_distance(camera, scene)
    data = camera.data
    if str(getattr(data, "type", "PERSP")) == core.LENS_ORTHO:
        return float(data.ortho_scale) / core.PAN_VIEW_PIXELS
    sensor = core.sensor_effective(
        float(data.sensor_width), float(data.sensor_height), str(data.sensor_fit)
    )
    half_fov = math.radians(core.fov_from_lens(float(data.lens), sensor)) * 0.5
    return 2.0 * d * math.tan(half_fov) / core.PAN_VIEW_PIXELS


def pan_camera(camera, scene, right: float, up: float, *, context=None) -> bool:
    """Move camera and target together in the view plane by world-space offsets."""
    if is_locked(camera):
        return False
    new_matrix = core.pan(matrix_of(camera), right, up)
    _finish_move(camera, scene, new_matrix, get_distance(camera, scene), context)
    return True


def pan_camera_pixels(camera, scene, dx: float, dy: float, *, context=None) -> bool:
    """Drag pan: content follows the pointer (camera moves opposite to the drag)."""
    scale = _pan_world_per_pixel(camera, scene)
    return pan_camera(camera, scene, -float(dx) * scale, -float(dy) * scale, context=context)


def _min_distance(scene) -> float:
    from . import lighting_builder

    try:
        bounds = lighting_builder.model_bounds(scene)
        size = float(bounds.get("size", lighting_core.DESIGN_SIZE) or lighting_core.DESIGN_SIZE)
    except Exception:  # noqa: BLE001
        size = lighting_core.DESIGN_SIZE
    return max(core.MIN_DISTANCE_FRACTION * size, 1.0e-5)


def dolly_camera(camera, scene, factor: float, *, context=None) -> bool:
    """Change d by a factor (orthographic: scale ``ortho_scale`` instead)."""
    if is_locked(camera):
        return False
    data = camera.data
    if str(getattr(data, "type", "PERSP")) == core.LENS_ORTHO:
        data.ortho_scale = core.zoom_ortho(float(data.ortho_scale), factor)
        update_scene(context)
        return True
    new_matrix, new_d = core.dolly(
        matrix_of(camera), get_distance(camera, scene), factor,
        min_distance=_min_distance(scene),
    )
    _finish_move(camera, scene, new_matrix, new_d, context)
    return True


def twist_camera(camera, scene, delta_deg: float, *, context=None) -> bool:
    if is_locked(camera):
        return False
    d = get_distance(camera, scene)
    new_matrix = core.twist(matrix_of(camera), d, delta_deg)
    _finish_move(camera, scene, new_matrix, d, context)
    return True


def set_lens(camera, lens_mm: float, *, context=None) -> float:
    data = camera.data
    data.lens_unit = core.LENS_UNIT_MM
    data.lens = core.clamp_lens(lens_mm)
    update_scene(context)
    return float(data.lens)


def fov_camera(camera, scene, steps: float, *, context=None) -> bool:
    if is_locked(camera):
        return False
    data = camera.data
    data.lens = core.fov_step(float(data.lens), float(steps))
    update_scene(context)
    return True


def fov_degrees(camera) -> float:
    return float(math.degrees(float(camera.data.angle)))


def set_fov(camera, fov_deg: float, *, context=None) -> float:
    """Set the camera field of view, clamped to the 8-300 mm focal length range."""
    data = camera.data
    sensor = core.sensor_effective(
        float(data.sensor_width), float(data.sensor_height), str(data.sensor_fit)
    )
    min_fov = core.fov_from_lens(core.LENS_MM_MAX, sensor)
    max_fov = core.fov_from_lens(core.LENS_MM_MIN, sensor)
    clamped = core.clamp(float(fov_deg), min_fov, max_fov)
    data.lens_unit = core.LENS_UNIT_FOV
    data.angle = math.radians(clamped)
    data.lens = core.clamp_lens(float(data.lens))
    update_scene(context)
    return float(math.degrees(float(data.angle)))


def set_camera_type(camera, type_name: str, *, context=None) -> str:
    choice = str(type_name).upper()
    valid = {key for key, _label in core.LENS_TYPE_CHOICES}
    if choice not in valid:
        raise ValueError(f"Unknown lens type: {type_name!r}")
    data = camera.data
    data.type = choice
    if choice == core.LENS_PANO:
        try:
            data.panorama_type = "EQUIRECTANGULAR"
        except Exception:  # noqa: BLE001
            pass
    elif choice == core.LENS_PERSPECTIVE:
        data.lens_unit = data.lens_unit
    update_scene(context)
    return choice


def set_view(camera, scene, view_key: str, *, context=None) -> bool:
    if is_locked(camera):
        return False
    d = get_distance(camera, scene)
    new_matrix = core.standard_view(matrix_of(camera), d, str(view_key).lower())
    _finish_move(camera, scene, new_matrix, d, context)
    return True


# ---------------------------------------------------------------------------
# Camera target (Point / Part / Model), raycasting and framing


def object_bbox_centre(obj) -> tuple[float, float, float]:
    """World-space bounding-box centre of one object."""
    try:
        bpy.context.view_layer.update()
    except Exception:  # noqa: BLE001
        pass
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    minimum = [min(point[i] for point in corners) for i in range(3)]
    maximum = [max(point[i] for point in corners) for i in range(3)]
    return tuple((minimum[i] + maximum[i]) * 0.5 for i in range(3))  # type: ignore[return-value]


def _collection_descendants(collection):
    yield collection
    for child in getattr(collection, "children", ()):
        yield from _collection_descendants(child)


def top_level_collection_for(scene, obj):
    """Return the top-level product collection under the scene that contains ``obj``.

    Plinth's own ``Cameras`` collection and rig collections are skipped, so Model mode uses
    the imported file's collection when one exists.
    """
    if obj is None:
        return None
    try:
        roots = list(scene.collection.children)
    except Exception:  # noqa: BLE001
        return None
    for root in roots:
        if root.name == core.CAMERAS_COLLECTION:
            continue
        try:
            if root.get("plinth_rig_collection"):
                continue
        except Exception:  # noqa: BLE001
            pass
        for candidate in _collection_descendants(root):
            try:
                if obj.name in candidate.objects:
                    return root
            except Exception:  # noqa: BLE001
                continue
    return None


def collection_bbox_centre(collection):
    """World bounding-box centre of all product meshes inside ``collection``."""
    from . import lighting_builder

    points = []
    for candidate in _collection_descendants(collection):
        for obj in candidate.objects:
            if not lighting_builder.is_model_mesh(obj):
                continue
            try:
                matrix = obj.matrix_world
                for corner in obj.bound_box:
                    point = matrix @ Vector(corner)
                    points.append((float(point.x), float(point.y), float(point.z)))
            except Exception:  # noqa: BLE001
                continue
    if not points:
        return None
    centre, _dims = lighting_core.bbox_extents(points)
    return tuple(float(value) for value in centre)


def raycast_scene(scene, origin, direction):
    """Cast a ray with the scene's own raycaster; returns a dict or ``None``."""
    delta = Vector(direction)
    if delta.length <= 1.0e-12:
        return None
    delta.normalize()
    try:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        hit, location, normal, face_index, obj, _matrix = scene.ray_cast(
            depsgraph, Vector(origin), delta
        )
    except Exception:  # noqa: BLE001
        return None
    if not hit or obj is None:
        return None
    return {
        "object": obj,
        "location": (float(location.x), float(location.y), float(location.z)),
        "normal": (float(normal.x), float(normal.y), float(normal.z)),
        "face_index": int(face_index),
    }


def set_camera_target(camera, scene, target, *, context=None) -> dict[str, Any] | None:
    """Re-aim at ``target`` keeping the camera position; returns target/distance."""
    if is_locked(camera):
        return None
    d = get_distance(camera, scene)
    new_matrix, new_d = core.set_target(matrix_of(camera), d, target)
    write_matrix(camera, new_matrix)
    set_distance(camera, new_d)
    update_scene(context)
    return {"target": tuple(float(v) for v in target), "distance": float(new_d)}


def resolve_target(
    scene,
    mode: str,
    *,
    object_name: str = "",
    point=None,
    ray_origin=None,
    ray_direction=None,
) -> tuple[tuple[float, float, float], Any] | None:
    """Resolve Point / Part / Model to a world-space target point."""
    from . import lighting_builder

    choice = str(mode or "POINT").upper()
    has_ray = (
        ray_origin is not None
        and ray_direction is not None
        and sum(float(value) ** 2 for value in ray_direction) > 1.0e-18
    )
    hit = raycast_scene(scene, ray_origin, ray_direction) if has_ray else None
    if choice == "POINT":
        if hit is not None:
            return hit["location"], hit["object"]
        if point is not None:
            return tuple(float(value) for value in point), None  # type: ignore[return-value]
        return None
    hit_object = hit["object"] if hit is not None else None
    obj = bpy.data.objects.get(object_name) if object_name else None
    if obj is None:
        obj = hit_object
    if choice == "PART":
        if obj is None:
            return None
        return object_bbox_centre(obj), obj
    if choice == "MODEL":
        collection = top_level_collection_for(scene, obj) if obj is not None else None
        if collection is not None:
            centre = collection_bbox_centre(collection)
            if centre is not None:
                return centre, obj
        try:
            bounds = lighting_builder.model_bounds(scene)
        except Exception:  # noqa: BLE001
            return None
        if not bounds.get("points"):
            return None
        return tuple(float(v) for v in bounds["centre"]), obj  # type: ignore[return-value]
    raise ValueError(f"Unknown camera target mode: {mode!r}")


def _bounds_for_objects(
    objects,
) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    from . import lighting_builder

    points: list[tuple[float, float, float]] = []
    for obj in objects:
        if not lighting_builder.is_model_mesh(obj):
            continue
        try:
            matrix = obj.matrix_world
            for corner in obj.bound_box:
                point = matrix @ Vector(corner)
                points.append((float(point.x), float(point.y), float(point.z)))
        except Exception:  # noqa: BLE001
            continue
    if not points:
        return None
    centre, dims = lighting_core.bbox_extents(points)
    return tuple(float(v) for v in centre), tuple(float(v) for v in dims)  # type: ignore[return-value]


def frame_camera(camera, scene, *, selected: bool = False, context=None) -> dict[str, Any] | None:
    """Fit the model (or the selected parts) in the frame using the current FOV."""
    if is_locked(camera):
        return None
    from . import lighting_builder

    bounds = None
    used = "model"
    if selected:
        layer = _view_layer(context)
        objects = []
        if layer is not None:
            try:
                objects = [
                    obj for obj in layer.objects
                    if obj.select_get() and getattr(obj, "type", "") == "MESH"
                ]
            except Exception:  # noqa: BLE001
                objects = []
        if objects:
            bounds = _bounds_for_objects(objects)
            used = "selected"
    if bounds is None:
        model = lighting_builder.model_bounds(scene)
        if not model.get("points"):
            return None
        bounds = (model["centre"], model["dims"])
    centre, dims = bounds
    data = camera.data
    matrix = matrix_of(camera)
    right, up, back = core.axes_from_matrix(matrix)
    forward = (-back[0], -back[1], -back[2])
    if str(getattr(data, "type", "PERSP")) == core.LENS_ORTHO:
        data.ortho_scale = core.ortho_scale_for(dims)
        distance = core.frame_distance(dims, core.LENS_MM_DEFAULT)
    else:
        distance = core.frame_fit_distance(
            dims,
            right,
            up,
            forward,
            lens_mm=float(data.lens),
            sensor_width=float(getattr(data, "sensor_width", core.SENSOR_WIDTH_DEFAULT)),
            sensor_height=float(
                getattr(data, "sensor_height", core.SENSOR_HEIGHT_DEFAULT)
            ),
            sensor_fit=str(getattr(data, "sensor_fit", "AUTO")),
            aspect=_aspect(scene),
        )
    position = tuple(
        float(centre[i]) - forward[i] * distance for i in range(3)
    )
    new_matrix = core.matrix_from_axes(position, right, up, back)
    _finish_move(camera, scene, new_matrix, distance, context)
    return {
        "centre": tuple(float(v) for v in centre),
        "dims": tuple(float(v) for v in dims),
        "distance": float(distance),
        "target": used,
    }


_ANIMATIONS: list[Any] = []


def animate_camera_to(camera, matrix, *, duration: float = 0.2) -> bool:
    """Move ``camera`` to ``matrix`` over ``duration`` seconds (GUI timer; instant headless)."""
    target_matrix = Matrix(matrix)
    if bpy.app.background or duration <= 0.0:
        camera.matrix_world = target_matrix
        update_scene()
        return True
    start_matrix = camera.matrix_world.copy()
    start_loc, start_quat, start_scale = start_matrix.decompose()
    end_loc, end_quat, end_scale = target_matrix.decompose()
    started = __import__("time").monotonic()

    def _tick():
        try:
            fraction = (__import__("time").monotonic() - started) / max(duration, 1.0e-6)
            if fraction >= 1.0:
                camera.matrix_world = target_matrix
                update_scene()
                _redraw_all()
                return None
            eased = fraction * fraction * (3.0 - 2.0 * fraction)
            location = start_loc.lerp(end_loc, eased)
            quaternion = start_quat.slerp(end_quat, eased)
            if not isinstance(quaternion, Quaternion):
                quaternion = end_quat
            scale = start_scale.lerp(end_scale, eased)
            camera.matrix_world = Matrix.LocRotScale(location, quaternion, scale)
            update_scene()
            _redraw_all()
            return 0.01
        except Exception:  # noqa: BLE001
            return None

    try:
        bpy.app.timers.register(_tick, first_interval=0.01, persistent=False)
    except Exception:  # noqa: BLE001
        camera.matrix_world = target_matrix
        update_scene()
        return False
    return True


def _redraw_all() -> None:
    try:
        for window in bpy.context.window_manager.windows:
            screen = window.screen
            if screen is None:
                continue
            for area in screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Saved snapshot ("(unsaved)", Save, Reset) and level + vertical shift


def _dof_state(camera) -> dict[str, Any]:
    dof = getattr(camera.data, "dof", None)
    if dof is None:
        return {}
    focus = getattr(dof, "focus_object", None)
    return {
        "use_dof": bool(dof.use_dof),
        "focus_object": str(focus.name) if focus is not None else "",
        "focus_distance": float(dof.focus_distance),
        "aperture_fstop": float(dof.aperture_fstop),
        "aperture_blades": int(dof.aperture_blades),
        "aperture_rotation": float(dof.aperture_rotation),
        "aperture_ratio": float(dof.aperture_ratio),
    }


def camera_state(camera, scene=None) -> dict[str, Any]:
    """JSON-serialisable live camera values: matrix, lens, type, shift, sensor, DOF."""
    data = camera.data
    return {
        "matrix": matrix_of(camera),
        "lens": float(data.lens),
        "type": str(data.type),
        "ortho_scale": float(data.ortho_scale),
        "shift_x": float(data.shift_x),
        "shift_y": float(data.shift_y),
        "sensor_width": float(data.sensor_width),
        "sensor_height": float(data.sensor_height),
        "sensor_fit": str(data.sensor_fit),
        "lens_unit": str(data.lens_unit),
        "panorama_type": str(getattr(data, "panorama_type", "EQUIRECTANGULAR")),
        "clip_start": float(data.clip_start),
        "clip_end": float(data.clip_end),
        "target_distance": float(get_distance(camera, scene)),
        "dof": _dof_state(camera),
    }


def read_saved(camera) -> dict[str, Any] | None:
    try:
        raw = camera.get(core.KEY_SAVED)
    except Exception:  # noqa: BLE001
        return None
    if not raw:
        return None
    try:
        value = json.loads(str(raw))
    except Exception:  # noqa: BLE001
        return None
    return value if isinstance(value, dict) else None


def save_camera(camera, scene=None) -> dict[str, Any]:
    state = camera_state(camera, scene)
    camera[core.KEY_SAVED] = json.dumps(state, sort_keys=True)
    return state


def is_unsaved(camera, scene=None) -> bool:
    saved = read_saved(camera)
    if saved is None:
        return False
    live = camera_state(camera, scene)
    return not core.snapshot_matches(live, saved)


def reset_camera(camera, scene=None, *, context=None) -> bool:
    saved = read_saved(camera)
    return saved is not None and write_camera_state(camera, saved, context=context)


def write_camera_state(camera, saved: dict[str, Any], *, context=None) -> bool:
    """Write the values :func:`camera_state` read back to ``camera``."""
    data = camera.data
    try:
        write_matrix(camera, saved["matrix"])
        camera[core.KEY_TARGET_DISTANCE] = float(saved.get("target_distance", 1.0))
        data.type = str(saved.get("type", data.type))
        data.lens = float(saved.get("lens", data.lens))
        data.ortho_scale = float(saved.get("ortho_scale", data.ortho_scale))
        data.shift_x = float(saved.get("shift_x", data.shift_x))
        data.shift_y = float(saved.get("shift_y", data.shift_y))
        data.sensor_width = float(saved.get("sensor_width", data.sensor_width))
        data.sensor_height = float(saved.get("sensor_height", data.sensor_height))
        data.sensor_fit = str(saved.get("sensor_fit", data.sensor_fit))
        data.lens_unit = str(saved.get("lens_unit", data.lens_unit))
        if "panorama_type" in saved and hasattr(data, "panorama_type"):
            data.panorama_type = str(saved["panorama_type"])
        data.clip_start = float(saved.get("clip_start", data.clip_start))
        data.clip_end = float(saved.get("clip_end", data.clip_end))
        dof_saved = saved.get("dof") or {}
        dof = getattr(data, "dof", None)
        if dof is not None and dof_saved:
            dof.use_dof = bool(dof_saved.get("use_dof", False))
            focus_name = str(dof_saved.get("focus_object", "") or "")
            dof.focus_object = bpy.data.objects.get(focus_name) if focus_name else None
            dof.focus_distance = float(dof_saved.get("focus_distance", dof.focus_distance))
            dof.aperture_fstop = float(dof_saved.get("aperture_fstop", dof.aperture_fstop))
            dof.aperture_blades = int(dof_saved.get("aperture_blades", dof.aperture_blades))
            dof.aperture_rotation = float(
                dof_saved.get("aperture_rotation", dof.aperture_rotation)
            )
            dof.aperture_ratio = float(dof_saved.get("aperture_ratio", dof.aperture_ratio))
    except (KeyError, TypeError, ValueError):
        return False
    update_scene(context)
    return True


def level_and_estimate_vertical_shift(camera, scene, *, context=None) -> dict[str, Any] | None:
    """Level the camera (inclination -> 0) and set shift_y so the target keeps its height."""
    matrix = matrix_of(camera)
    d = get_distance(camera, scene)
    leveled = core.level_rotation(matrix)
    if leveled is None:
        return None
    data = camera.data
    target = core.target_from_matrix(matrix, d)
    opts: dict[str, Any] = {
        "lens_mm": float(data.lens),
        "sensor_width": float(data.sensor_width),
        "sensor_height": float(data.sensor_height),
        "sensor_fit": str(data.sensor_fit),
        "aspect": _aspect(scene),
        "ortho_scale": _ortho_scale_for(camera, scene),
    }
    old_y = core.ndc_y(matrix, target, shift_y=float(data.shift_y), **opts)
    if old_y is None:
        return None
    new_shift = core.estimate_vertical_shift(leveled, target, target_ndc_y=old_y, **opts)
    if new_shift is None:
        return None
    write_matrix(camera, leveled)
    set_distance(camera, d)
    data.shift_y = float(new_shift)
    update_scene(context)
    return {
        "shift_y": float(new_shift),
        "target_ndc_y": float(old_y),
        "inclination": 0.0,
    }


# ---------------------------------------------------------------------------
# Lock, Add camera, Delete camera


def sync_lock_gizmo(context=None) -> None:
    """Hide Blender's navigation gizmo on Studio viewports while the active camera is locked."""
    screens = []
    try:
        workspace = bpy.data.workspaces.get("Studio")
        if workspace is not None:
            screens.extend(list(workspace.screens))
    except Exception:  # noqa: BLE001
        pass
    try:
        for window in bpy.context.window_manager.windows:
            current = getattr(window, "screen", None)
            if current is not None:
                screens.append(current)
    except Exception:  # noqa: BLE001
        pass
    seen: set[str] = set()
    unique_screens = []
    for screen in screens:
        name = str(getattr(screen, "name", ""))
        if name not in seen:
            seen.add(name)
            unique_screens.append(screen)
    for screen in unique_screens:
        try:
            areas = [area for area in screen.areas if area.type == "VIEW_3D"]
        except Exception:  # noqa: BLE001
            continue
        for area in areas:
            space = getattr(area, "spaces", None)
            space = space.active if space is not None else None
            if space is None:
                continue
            try:
                scene = getattr(context, "scene", None) if context is not None else None
                scene = scene or bpy.context.scene
                camera = scene.camera
            except Exception:  # noqa: BLE001
                camera = None
            try:
                space.show_gizmo_navigate = not is_locked(camera)
                area.tag_redraw()
            except Exception:  # noqa: BLE001
                pass


def lock_camera(camera, scene=None, *, context=None) -> bool:
    """Lock a named camera: Plinth nav poll refuses and the object transform is locked."""
    if not is_named_camera(camera):
        return False
    camera[core.KEY_LOCKED] = True
    camera.lock_location = (True, True, True)
    camera.lock_rotation = (True, True, True)
    try:
        camera.lock_rotation_w = True
    except Exception:  # noqa: BLE001
        pass
    sync_lock_gizmo(context)
    update_scene(context)
    return True


def unlock_camera(camera, scene=None, *, context=None) -> bool:
    if not is_named_camera(camera):
        return False
    camera[core.KEY_LOCKED] = False
    camera.lock_location = (False, False, False)
    camera.lock_rotation = (False, False, False)
    try:
        camera.lock_rotation_w = False
    except Exception:  # noqa: BLE001
        pass
    sync_lock_gizmo(context)
    update_scene(context)
    return True


def toggle_lock(camera, scene=None, *, context=None) -> bool:
    if not is_named_camera(camera):
        return False
    if is_locked(camera):
        return unlock_camera(camera, scene, context=context)
    return lock_camera(camera, scene, context=context)


def add_camera(scene=None, context=None):
    """Duplicate the active camera (object + data) as ``Camera N`` and make it active."""
    scene = _scene(context) if scene is None else scene
    ensure_free_camera(scene, context=context)
    source = getattr(scene, "camera", None)
    if not is_camera(source):
        layer = _view_layer(context)
        active = (
            getattr(getattr(layer, "objects", None), "active", None)
            if layer is not None
            else None
        )
        source = active if is_camera(active) else bpy.data.objects.get(core.FREE_CAMERA_NAME)
    if not is_camera(source):
        return None
    name = core.next_camera_name([obj.name for obj in bpy.data.objects])
    data = source.data.copy()
    data.name = name
    camera = source.copy()
    camera.data = data
    camera.name = name
    camera[core.KEY_NAMED] = True
    camera[core.KEY_LOCKED] = False
    camera[KEY_FREE] = False
    camera.lock_location = (False, False, False)
    camera.lock_rotation = (False, False, False)
    try:
        camera.lock_rotation_w = False
    except Exception:  # noqa: BLE001
        pass
    try:
        if core.KEY_SAVED in camera:
            del camera[core.KEY_SAVED]
    except Exception:  # noqa: BLE001
        pass
    camera[core.KEY_TARGET_DISTANCE] = float(get_distance(source, scene))
    collection = cameras_collection(scene, create=True)
    collection.objects.link(camera)
    select_camera(scene, name, context=context)
    return camera


def delete_camera(camera, scene=None, *, context=None) -> bool:
    """Delete a named camera; the Free camera can never be deleted."""
    if not is_named_camera(camera):
        return False
    scene = _scene(context) if scene is None else scene
    name = str(camera.name)
    data = camera.data
    layer = _view_layer(context)
    try:
        was_active = layer is not None and getattr(layer.objects, "active", None) == camera
    except Exception:  # noqa: BLE001
        was_active = False
    was_scene_camera = getattr(scene, "camera", None) == camera
    try:
        bpy.data.objects.remove(camera, do_unlink=True)
    except Exception:  # noqa: BLE001
        return False
    if data is not None and getattr(data, "users", 0) == 0:
        try:
            bpy.data.cameras.remove(data)
        except Exception:  # noqa: BLE001
            pass
    free = ensure_free_camera(scene, context=context)
    if was_scene_camera:
        entries = camera_list(scene, context=context)
        replacement = free if is_camera(free) else None
        if replacement is None and entries:
            replacement = bpy.data.objects.get(entries[0].name)
        scene.camera = replacement
    if was_active and layer is not None:
        try:
            layer.objects.active = free
        except Exception:  # noqa: BLE001
            pass
    _ = name
    update_scene(context)
    return True


# ---------------------------------------------------------------------------
# Inspector controls


def set_camera_spherical(camera, scene, *, context=None, **updates) -> dict[str, float]:
    """Write one or more spherical values by rebuilding the camera matrix."""
    d = get_distance(camera, scene)
    values = core.spherical_from_matrix(matrix_of(camera), d)
    if "distance" in updates and updates["distance"] is not None:
        d = max(float(updates["distance"]), 1.0e-4)
    azimuth = values["azimuth"]
    inclination = values["inclination"]
    twist_deg = values["twist"]
    if "azimuth" in updates and updates["azimuth"] is not None:
        azimuth = core.wrap_angle(float(updates["azimuth"]))
    if "inclination" in updates and updates["inclination"] is not None:
        inclination = core.clamp(float(updates["inclination"]), -90.0, 90.0)
        if stay_above_ground(camera):
            inclination = max(0.0, inclination)
    if "twist" in updates and updates["twist"] is not None:
        twist_deg = core.wrap_angle(float(updates["twist"]))
    target = core.target_from_matrix(matrix_of(camera), get_distance(camera, scene))
    new_matrix = core.matrix_from_spherical(target, d, azimuth, inclination, twist_deg)
    _finish_move(camera, scene, new_matrix, d, context)
    return core.spherical_from_matrix(new_matrix, d)


def set_camera_position(camera, scene, position, *, context=None) -> dict[str, Any]:
    new_matrix, new_d = core.set_position(
        matrix_of(camera),
        get_distance(camera, scene),
        position,
        keep_view_direction=keep_view_direction(camera),
    )
    _finish_move(camera, scene, new_matrix, new_d, context)
    return {"position": tuple(float(v) for v in position), "distance": float(new_d)}


def set_camera_target_point(camera, scene, target, *, context=None) -> dict[str, Any] | None:
    return set_camera_target(camera, scene, target, context=context)


def apply_inspector_key(
    context,
    key: str,
    *,
    value: float | None = None,
    choice: str = "",
) -> bool:
    """Apply one Camera Inspector control; raises KeyError/ValueError on bad input."""
    scene = _scene(context)
    camera = panel_camera(context)
    if camera is None:
        raise KeyError("No camera in this scene")
    key = str(key)
    toggle = None if value is None else bool(value)
    if key == "camera:select":
        return select_camera(scene, str(choice), context=context) is not None
    if key == "camera:mode":
        mode = str(choice).upper()
        if mode not in {item for item, _label in core.MODE_CHOICES}:
            raise ValueError(f"Unknown camera mode: {choice!r}")
        camera[core.KEY_MODE] = mode
        return True
    if key == "camera:distance":
        mm = float(value if value is not None else 0.0)
        set_camera_spherical(camera, scene, context=context, distance=mm / 1000.0)
        return True
    if key == "camera:azimuth":
        set_camera_spherical(camera, scene, context=context, azimuth=float(value or 0.0))
        return True
    if key == "camera:inclination":
        set_camera_spherical(
            camera, scene, context=context, inclination=float(value or 0.0)
        )
        return True
    if key == "camera:twist":
        set_camera_spherical(camera, scene, context=context, twist=float(value or 0.0))
        return True
    if key in {"camera:position_x", "camera:position_y", "camera:position_z"}:
        axis = {"x": 0, "y": 1, "z": 2}[key[-1]]
        position = list(matrix_of(camera))
        current = [float(matrix_of(camera)[i][3]) for i in range(3)]
        current[axis] = float(value or 0.0) / 1000.0
        set_camera_position(camera, scene, tuple(current), context=context)
        _ = position
        return True
    if key in {"camera:target_x", "camera:target_y", "camera:target_z"}:
        axis = {"x": 0, "y": 1, "z": 2}[key[-1]]
        target = list(target_world(camera, scene))
        target[axis] = float(value or 0.0) / 1000.0
        set_camera_target(camera, scene, tuple(target), context=context)
        return True
    if key == "camera:stay_above_ground":
        new_value = (not stay_above_ground(camera)) if toggle is None else toggle
        camera[core.KEY_STAY_ABOVE_GROUND] = bool(new_value)
        if new_value:
            values = spherical_values(camera, scene)
            if values["inclination"] < 0.0:
                set_camera_spherical(camera, scene, context=context, inclination=0.0)
        return True
    if key == "camera:keep_view_direction":
        new_value = (not keep_view_direction(camera)) if toggle is None else toggle
        camera[core.KEY_KEEP_VIEW_DIRECTION] = bool(new_value)
        return True
    if key == "camera:view":
        return set_view(camera, scene, str(choice), context=context)
    if key == "camera:lens_type":
        set_camera_type(camera, str(choice), context=context)
        return True
    if key == "camera:lens_unit":
        unit = str(choice)
        if unit not in {item for item, _label in core.LENS_UNIT_CHOICES}:
            raise ValueError(f"Unknown lens unit: {choice!r}")
        camera.data.lens_unit = unit
        update_scene(context)
        return True
    if key == "camera:focal_length":
        set_lens(camera, float(value or core.LENS_MM_DEFAULT), context=context)
        return True
    if key == "camera:fov":
        set_fov(camera, float(value or 0.0), context=context)
        return True
    if key == "camera:shift_x":
        camera.data.shift_x = core.clamp_shift(float(value or 0.0))
        update_scene(context)
        return True
    if key == "camera:shift_y":
        camera.data.shift_y = core.clamp_shift(float(value or 0.0))
        update_scene(context)
        return True
    if key == "camera:locked":
        if not is_named_camera(camera):
            return False
        if toggle is None:
            return toggle_lock(camera, scene, context=context)
        if toggle:
            return lock_camera(camera, scene, context=context)
        return unlock_camera(camera, scene, context=context)
    if key == "camera:level_shift":
        return level_and_estimate_vertical_shift(camera, scene, context=context) is not None
    if key == "camera:add":
        return add_camera(scene, context=context) is not None
    if key == "camera:save":
        save_camera(camera, scene)
        return True
    if key == "camera:reset":
        return reset_camera(camera, scene, context=context)
    if key == "camera:delete":
        return delete_camera(camera, scene, context=context)
    raise KeyError(f"Unknown camera control: {key!r}")

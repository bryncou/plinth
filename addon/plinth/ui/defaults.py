# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Live-render defaults for Plinth Studio (shared by startup generation and the add-on)."""

from __future__ import annotations

import os

from ..core import devices as devices_core
from ..core import light_settings as light_core
from ..core import studio as studio_core


def _cycles_preferences(context):
    """Return the Cycles add-on preferences, or ``None`` when Cycles is unavailable."""
    try:
        addons = context.preferences.addons
        if "cycles" not in addons:
            return None
        return addons["cycles"].preferences
    except Exception:  # noqa: BLE001 - machines without a working Cycles add-on fall back to CPU
        return None


def detect_cycles_device(context) -> str:
    """Return ``"GPU"`` when a Cycles GPU device exists, otherwise ``"CPU"``.

    Probes backends in preference order METAL, OPTIX, CUDA, HIP, ONEAPI. A user's existing
    non-NONE backend with a GPU is respected; otherwise the first backend with a device is
    selected and its non-CPU devices are enabled (``use = True``). Never raises on machines
    without a GPU or a Cycles add-on.
    """
    prefs = _cycles_preferences(context)
    if prefs is None:
        return "CPU"
    try:
        supported = [
            entry[0]
            for entry in prefs.get_device_types(context)
            if entry and entry[0] not in {"", "NONE"}
        ]
        if not supported:
            return "CPU"

        def refresh() -> None:
            if hasattr(prefs, "refresh_devices"):
                prefs.refresh_devices()

        def backend_gpu_entries(backend: str):
            if backend not in supported:
                return []
            refresh()
            try:
                entries = list(prefs.get_devices_for_type(backend))
            except Exception:  # noqa: BLE001
                return []
            return [
                entry
                for entry in entries
                if str(getattr(entry, "type", "")) != "CPU"
            ]

        def enable_entries(entries) -> None:
            for entry in entries:
                try:
                    entry.use = True
                except Exception:  # noqa: BLE001
                    pass

        current = str(getattr(prefs, "compute_device_type", "NONE") or "NONE")
        if current not in {"", "NONE"}:
            current_entries = backend_gpu_entries(current)
            if current_entries:
                enable_entries(current_entries)
                return "GPU"

        available: dict[str, int] = {}
        for backend in devices_core.BACKEND_ORDER:
            if backend in supported:
                available[backend] = len(backend_gpu_entries(backend))
        chosen = devices_core.choose_backend(available)
        if chosen is None:
            return "CPU"
        prefs.compute_device_type = chosen
        refresh()
        enable_entries(backend_gpu_entries(chosen))
        return "GPU"
    except Exception:  # noqa: BLE001 - never crash on GPU probes (headless CI, unsupported GPUs)
        return "CPU"


def oidn_gpu_supported(context, device: str) -> bool:
    """Whether OpenImageDenoise can use the GPU on this machine."""
    if device != "GPU":
        return False
    prefs = _cycles_preferences(context)
    if prefs is None:
        return False
    try:
        if hasattr(prefs, "has_oidn_gpu_devices"):
            return bool(prefs.has_oidn_gpu_devices())
    except Exception:  # noqa: BLE001
        return False
    return True


def backdrop_filepath() -> str:
    """Resolve Blender's bundled CC0 studio HDRI at runtime (never copy it)."""
    import bpy

    try:
        root = bpy.utils.system_resource("DATAFILES")
    except Exception:  # noqa: BLE001
        return ""
    if not root:
        return ""
    return os.path.join(str(root), studio_core.BACKDROP_FILE)


def _studio_backdrop_is_broken(world) -> bool:
    """Whether ``world`` is the plain Studio Backdrop with an HDRI that cannot be read."""
    import bpy

    if world.get("plinth_backdrop") != "studio":
        return False
    images = [
        node.image
        for node in (world.node_tree.nodes if world.node_tree is not None else ())
        if node.bl_idname == "ShaderNodeTexEnvironment" and node.image is not None
    ]
    return not any(
        image.packed_file is not None or os.path.isfile(bpy.path.abspath(image.filepath))
        for image in images
    )


def ensure_studio_backdrop(scene):
    """Create/reuse the Studio Backdrop world from Blender's bundled ``studio.exr``.

    An existing world is returned untouched, whether it is the user's own or one a studio
    preset built (both kinds of Plinth world carry a ``plinth_backdrop`` marker). The one
    exception is this function's own ``"studio"`` world when its HDRI file is missing on this
    machine, which is built again from the local copy.
    """
    import bpy

    world = scene.world
    if world is not None and (
        world.get("plinth_locked") or not _studio_backdrop_is_broken(world)
    ):
        return world

    path = backdrop_filepath()
    if not path or not os.path.isfile(path):
        return None
    try:
        image = bpy.data.images.load(path, check_existing=True)
    except Exception:  # noqa: BLE001
        return None

    if world is None:
        existing = bpy.data.worlds.get("Studio Backdrop")
        if existing is not None and existing.get("plinth_backdrop") == "studio":
            world = existing
        else:
            world = bpy.data.worlds.new("Studio Backdrop")
        scene.world = world
    world.use_nodes = True
    tree = world.node_tree
    if tree is None:
        return world
    tree.nodes.clear()
    texture = tree.nodes.new("ShaderNodeTexEnvironment")
    texture.image = image
    texture.location = (-360.0, 0.0)
    background = tree.nodes.new("ShaderNodeBackground")
    background.inputs["Strength"].default_value = 1.0
    background.location = (-80.0, 0.0)
    output = tree.nodes.new("ShaderNodeOutputWorld")
    output.location = (220.0, 0.0)
    tree.links.new(texture.outputs["Color"], background.inputs["Color"])
    tree.links.new(background.outputs["Background"], output.inputs["Surface"])
    world["plinth_backdrop"] = "studio"
    return world


def apply_loaded_file_device(scene, *, context=None) -> str:
    """Set only ``scene.cycles.device`` to GPU for an opened user file when a GPU exists.

    This is the one documented exception to "change nothing on open" in Studio: if the file
    says CPU and a GPU is available, the device switches to GPU; no other scene or render data
    is touched. Returns the resulting device string.
    """
    if scene is None:
        return "CPU"
    try:
        current = str(getattr(scene.cycles, "device", "CPU"))
    except Exception:  # noqa: BLE001
        return "CPU"
    if current != "CPU":
        return current
    if context is None:
        try:
            import bpy

            context = bpy.context
        except Exception:  # noqa: BLE001
            context = None
    if context is None:
        return current
    try:
        if detect_cycles_device(context) == "GPU":
            scene.cycles.device = "GPU"
            return "GPU"
    except Exception:  # noqa: BLE001
        pass
    return current


def apply_device_defaults(scene, *, context, detect_gpu: bool = True) -> str:
    """Render and denoise on this computer's GPU when it has one; returns the device."""
    device = detect_cycles_device(context) if detect_gpu and context is not None else "CPU"
    denoise_on_gpu = oidn_gpu_supported(context, device) if context is not None else False
    cycles = scene.cycles
    cycles.device = device
    cycles.denoising_use_gpu = denoise_on_gpu
    cycles.preview_denoising_use_gpu = denoise_on_gpu
    return device


def apply_studio_defaults(
    scene,
    *,
    context=None,
    detect_gpu: bool = True,
    backdrop: bool = True,
) -> str:
    """Apply every Stage 01 live-render default to ``scene`` and return the chosen device.

    ``detect_gpu=False`` forces CPU, which ``tools/make_startup.py`` uses so the committed
    ``startup.blend`` stays deterministic across operating systems; the template runtime
    enables an available GPU with ``apply_device_defaults``.
    """
    if context is None:
        try:
            import bpy

            context = bpy.context
        except Exception:  # noqa: BLE001
            context = None

    scene.unit_settings.system = studio_core.UNIT_SYSTEM
    scene.unit_settings.scale_length = studio_core.UNIT_SCALE
    scene.unit_settings.length_unit = studio_core.LENGTH_UNIT
    scene.render.engine = studio_core.ENGINE

    cycles = scene.cycles
    device = apply_device_defaults(scene, context=context, detect_gpu=detect_gpu)
    cycles.use_denoising = True
    cycles.denoiser = studio_core.DENOISER
    cycles.use_preview_denoising = True
    cycles.preview_denoiser = studio_core.DENOISER
    cycles.use_adaptive_sampling = True
    cycles.use_preview_adaptive_sampling = True
    cycles.samples = studio_core.PREVIEW_SAMPLES
    cycles.preview_samples = studio_core.PREVIEW_SAMPLES
    # The Product lighting preset; the other values it sets are already Blender's defaults.
    product = light_core.PRESET_BY_KEY["PRODUCT"].settings
    cycles.caustics_reflective = product.caustics
    cycles.caustics_refractive = product.caustics

    scene.view_settings.view_transform = studio_core.VIEW_TRANSFORM
    scene.view_settings.exposure = studio_core.EXPOSURE

    if backdrop:
        ensure_studio_backdrop(scene)
    return device


def device_label(context, scene=None) -> str:
    """Return a short human device label for the HUD (e.g. ``Apple M5 · GPU``)."""
    if context is None:
        return "CPU"
    if scene is None:
        try:
            scene = context.scene
        except Exception:  # noqa: BLE001
            scene = None
    device = "CPU"
    if scene is not None:
        try:
            device = scene.cycles.device
        except Exception:  # noqa: BLE001
            pass
    prefs = _cycles_preferences(context)
    if prefs is not None:
        try:
            devices = list(prefs.devices)
            if device == "GPU":
                gpu_devices = [
                    entry for entry in devices if entry.type != "CPU" and entry.use
                ] or [entry for entry in devices if entry.type != "CPU"]
                if gpu_devices:
                    name = gpu_devices[0].name.split("(", 1)[0].strip()
                    return f"{name} · GPU"
            else:
                cpu = next((entry for entry in devices if entry.type == "CPU"), None)
                if cpu is not None:
                    return f"{cpu.name} · CPU"
        except Exception:  # noqa: BLE001
            pass
    return device

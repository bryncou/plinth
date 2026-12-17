# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Live-render defaults for Plinth Studio (shared by startup generation and the add-on)."""

from __future__ import annotations

import os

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

    Uses the preferences API and never raises on machines without a GPU or a Cycles add-on.
    """
    prefs = _cycles_preferences(context)
    if prefs is None:
        return "CPU"
    try:
        device_types = [
            entry[0]
            for entry in prefs.get_device_types(context)
            if entry and entry[0] not in {"", "NONE"}
        ]
        if not device_types:
            return "CPU"
        if getattr(prefs, "compute_device_type", "NONE") == "NONE":
            prefs.compute_device_type = device_types[0]
        if hasattr(prefs, "refresh_devices"):
            prefs.refresh_devices()
        gpu_count = prefs.get_num_gpu_devices() if hasattr(prefs, "get_num_gpu_devices") else 0
        if getattr(prefs, "compute_device_type", "NONE") != "NONE" and int(gpu_count) > 0:
            return "GPU"
    except Exception:  # noqa: BLE001 - never crash on GPU probes (headless CI, unsupported GPUs)
        return "CPU"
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


def ensure_studio_backdrop(scene):
    """Create/reuse the Studio Backdrop world from Blender's bundled ``studio.exr``."""
    import bpy

    path = backdrop_filepath()
    if not path or not os.path.isfile(path):
        return None
    try:
        image = bpy.data.images.load(path, check_existing=True)
    except Exception:  # noqa: BLE001
        return None

    world = scene.world
    if world is None:
        world = bpy.data.worlds.get("Studio Backdrop") or bpy.data.worlds.new("Studio Backdrop")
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
    re-runs this function with ``detect_gpu=True`` to enable an available GPU.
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
    device = detect_cycles_device(context) if detect_gpu and context is not None else "CPU"
    cycles.device = device
    cycles.use_denoising = True
    cycles.denoiser = studio_core.DENOISER
    cycles.use_preview_denoising = True
    cycles.preview_denoiser = studio_core.DENOISER
    denoise_on_gpu = oidn_gpu_supported(context, device) if context is not None else False
    cycles.denoising_use_gpu = denoise_on_gpu
    cycles.preview_denoising_use_gpu = denoise_on_gpu
    cycles.use_adaptive_sampling = True
    cycles.use_preview_adaptive_sampling = True
    cycles.samples = studio_core.PREVIEW_SAMPLES
    cycles.preview_samples = studio_core.PREVIEW_SAMPLES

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

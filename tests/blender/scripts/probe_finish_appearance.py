# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the physical sanity of Brushed metal and Translucent (Stage 03).

Run as: blender -b --factory-startup --python probe_finish_appearance.py -- <extension module>
Renders small 64x64 patches and prints FINISH_APPEARANCE_OK on success; any failed
assertion exits non-zero.
"""

from __future__ import annotations

import importlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

BRUSHED_MAE_THRESHOLD = 0.02
TRANSLUCENT_DELTA_THRESHOLD = 5.0


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


def _luminance(rgb: bytes | bytearray, offset: int) -> float:
    return 0.3 * rgb[offset] + 0.59 * rgb[offset + 1] + 0.11 * rgb[offset + 2]


def main() -> None:
    import bpy
    from mathutils import Vector

    module_name = _module_arg()
    if bpy.ops.preferences.addon_enable(module=module_name) != {"FINISHED"}:
        raise RuntimeError(f"could not enable {module_name}")
    repo_root = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd()))
    tools_path = str(repo_root / "tools")
    if tools_path not in sys.path:
        sys.path.insert(0, tools_path)
    import make_finish_sheets
    from render_thumbnails import build_shader_ball_scene, render_material, set_backlight

    core = importlib.import_module(f"{module_name}.core.finishes")
    finish_builder = importlib.import_module(f"{module_name}.ui.finish_builder")

    def material(name: str, type_name: str, params: dict | None = None):
        spec = core.FinishSpec(
            id=name,
            name=name,
            category="Metals",
            type=type_name,
            params=dict(params or {}),
        )
        return finish_builder.create_finish_material(spec)

    temp = Path(tempfile.mkdtemp(prefix="plinth-finish-appearance-"))
    try:
        scene, ball = build_shader_ball_scene()

        # Brushed metal: a close-up patch where linear and radial brushing must differ.
        camera = scene.camera
        ball_center = Vector((0.0, 0.0, ball.location.z))
        original_location = camera.location.copy()
        original_rotation = camera.rotation_euler.copy()
        original_lens = camera.data.lens
        direction = (camera.location - ball_center).normalized()
        camera.data.lens = 85.0
        camera.location = ball_center + direction * 0.25
        camera.rotation_euler = (ball_center - camera.location).to_track_quat(
            "-Z", "Y"
        ).to_euler()
        linear_png = temp / "brushed_linear.png"
        radial_png = temp / "brushed_radial.png"
        render_material(
            scene,
            ball,
            material("Probe Brushed Linear", "brushed_metal"),
            linear_png,
            size=64,
            samples=8,
        )
        render_material(
            scene,
            ball,
            material("Probe Brushed Radial", "brushed_metal", {"brush_direction": 1.0}),
            radial_png,
            size=64,
            samples=8,
        )
        width, height, linear_rgb = make_finish_sheets.read_png_rgb(linear_png)
        rw, rh, radial_rgb = make_finish_sheets.read_png_rgb(radial_png)
        assert (width, height) == (64, 64) == (rw, rh), (width, height, rw, rh)
        diffs = (abs(a - b) for a, b in zip(linear_rgb, radial_rgb, strict=False))
        mae = sum(diffs) / len(linear_rgb)
        mae_fraction = mae / 255.0
        print(f"FINISH_APPEARANCE_BRUSHED_MAE {mae_fraction:.4f}", flush=True)
        assert mae_fraction > BRUSHED_MAE_THRESHOLD, (
            f"brushed linear vs radial MAE {mae_fraction:.4f} "
            f"is not above {BRUSHED_MAE_THRESHOLD}"
        )

        # Translucent: a light behind the ball must make the default read brighter than
        # the same finish with Light pass-through 0. Only the ball is visible (transparent
        # film, floor/plinth/backdrop hidden) so the comparison is strictly on ball pixels.
        camera.location = original_location
        camera.rotation_euler = original_rotation
        camera.data.lens = original_lens
        for name in ("Shader Ball Floor", "Shader Ball Plinth", "Shader Ball Backdrop"):
            obj = scene.objects.get(name)
            if obj is not None:
                obj.hide_render = True
        scene.render.film_transparent = True
        set_backlight(scene, True)
        default_png = temp / "translucent_default.png"
        pass_zero_png = temp / "translucent_pass0.png"
        render_material(
            scene,
            ball,
            material("Probe Translucent Default", "translucent"),
            default_png,
            size=64,
            samples=8,
        )
        render_material(
            scene,
            ball,
            material("Probe Translucent Pass0", "translucent", {"pass_through": 0.0}),
            pass_zero_png,
            size=64,
            samples=8,
        )
        w, h, default_rgb = make_finish_sheets.read_png_rgb(default_png)
        w0, h0, zero_rgb = make_finish_sheets.read_png_rgb(pass_zero_png)
        assert (w, h) == (64, 64) == (w0, h0), (w, h, w0, h0)
        mask = [
            offset
            for offset in range(0, len(zero_rgb), 3)
            if _luminance(zero_rgb, offset) > 10.0
        ]
        assert len(mask) > 500, f"backlit ball mask too small: {len(mask)} pixels"
        default_mean = sum(_luminance(default_rgb, i) for i in mask) / len(mask)
        zero_mean = sum(_luminance(zero_rgb, i) for i in mask) / len(mask)
        delta = default_mean - zero_mean
        print(
            f"FINISH_APPEARANCE_TRANSLUCENT default={default_mean:.1f} "
            f"pass0={zero_mean:.1f} delta={delta:.1f}",
            flush=True,
        )
        assert delta > TRANSLUCENT_DELTA_THRESHOLD, (
            f"translucent default backlit ball ({default_mean:.1f}) is not brighter than "
            f"pass-through 0 ({zero_mean:.1f}) by {TRANSLUCENT_DELTA_THRESHOLD}"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    print("FINISH_APPEARANCE_OK", flush=True)


if __name__ == "__main__":
    main()

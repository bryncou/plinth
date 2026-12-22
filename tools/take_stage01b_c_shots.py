#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI gate screenshots for Stage 01b Step C (Blender 5.2.2 GUI, not ``-b``).

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` folder::

    BLENDER_USER_RESOURCES=<temp user dir> \\
        /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \\
        --window-geometry 20 40 1440 900 --python tools/take_stage01b_c_shots.py

Turns the splash off, opens the Plinth Studio template, selects the sample part
``Speaker Body``, then for each of the Scene, Material, Camera, Environment, Lighting
and Image tabs sets ``wm.plinth_ui.project_tab``, waits for redraws and saves
``handback/img/STAGE-01b/C-tab-<tab>.png``. For the Material tab it applies the
``Anodised Black`` library finish (a real Plinth finish) so the Finish panel shows its
real controls. Before the Environment / Lighting / Image tabs it applies the real Stage 05
``Clean white`` studio preset so those tabs show real lights, LightMix groups, the
Backdrop world and view settings; the Lighting shot sets the Fill LightMix gain to
-0.30 EV and the Image shot sets a 25-75% centred render border. Logs the Properties
``space.context``, ``pin_id``, panel labels/orders, the Finish control proxy rows, the
world brightness, light values and region readout for every tab and ends with
``STAGE01B_C_SHOTS_OK`` in ``/tmp/stage01b_c_shots.log``.

Screenshot-only panel collapse (to fit the whole tab content in the 829 pt window):

    PLINTH_C_COLLAPSE="SCENE:OBJECT_PT_transform,\
MATERIAL:PLINTH_PT_material_part,MATERIAL:PLINTH_PT_finish_settings,\
MATERIAL:PLINTH_PT_in_this_scene,\
CAMERA:DATA_PT_lens,CAMERA:CYCLES_CAMERA_PT_dof,CAMERA:CYCLES_CAMERA_PT_dof_aperture,\
CAMERA:PLINTH_PT_camera_position,\
LIGHTING:CYCLES_RENDER_PT_light_paths,LIGHTING:CYCLES_RENDER_PT_sampling,\
IMAGE:RENDER_PT_format,IMAGE:RENDER_PT_output"

Each panel class is re-registered with ``DEFAULT_CLOSED`` for the run only. For the
Lighting shot, ``PLINTH_C_LIGHT_SUBPANELS=closed`` keeps the per-light expandable
sub-panels closed so the Lights list, LightMix, Light Paths and Sampling headers all fit
in the 829 pt window.
"""

from __future__ import annotations

import os
import traceback
from pathlib import Path

import bpy

MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
REPO = Path(__file__).resolve().parents[1]
SHOTS = Path(
    os.environ.get("PLINTH_C_SHOTS", str(REPO / "handback" / "img" / "STAGE-01b"))
)
LOG = Path(os.environ.get("PLINTH_C_SHOTS_LOG", "/tmp/stage01b_c_shots.log"))
WAIT = float(os.environ.get("PLINTH_SCREEN_WAIT", "6.0"))
TEMPLATE_ID = "plinth_studio"

SHOTS_TO_TAKE = (
    ("SCENE", "C-tab-scene.png"),
    ("MATERIAL", "C-tab-material.png"),
    ("CAMERA", "C-tab-camera.png"),
    ("ENVIRONMENT", "C-tab-environment.png"),
    ("LIGHTING", "C-tab-lighting.png"),
    ("IMAGE", "C-tab-image.png"),
)
_PRESET_TABS = {"ENVIRONMENT", "LIGHTING", "IMAGE"}
_PREPARED = {"done": False}
_ONLY = os.environ.get("PLINTH_C_ONLY", "").strip()
if _ONLY:
    SHOTS_TO_TAKE = tuple(item for item in SHOTS_TO_TAKE if item[0] in _ONLY.split(","))

# Screenshot-only panel collapse, e.g. "SCENE:OBJECT_PT_transform,CAMERA:DATA_PT_lens".
# The gate requires the whole tab content to fit; Blender panels are collapsed for the shot.
COLLAPSE: dict[str, list[str]] = {}
for _item in os.environ.get("PLINTH_C_COLLAPSE", "").split(","):
    if ":" in _item:
        _tab, _cls_name = _item.split(":", 1)
        COLLAPSE.setdefault(_tab.strip(), []).append(_cls_name.strip())


def log(*args) -> None:
    text = " ".join(str(arg) for arg in args)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(text + "\n")
    print(text, flush=True)


def window():
    return bpy.context.window_manager.windows[0]


def studio_screen():
    workspace = bpy.data.workspaces.get("Studio")
    if workspace is not None and len(workspace.screens) > 0:
        for item in bpy.context.window_manager.windows:
            for screen in workspace.screens:
                if item.screen == screen:
                    return screen
        return workspace.screens[0]
    return window().screen


def project_area(screen):
    for area in screen.areas:
        if area.type == "PROPERTIES":
            return area
    return None


def redraw_rounds(count: int, then) -> None:
    state = {"left": count}

    def tick():
        try:
            with bpy.context.temp_override(window=window(), screen=window().screen):
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception as exc:  # noqa: BLE001
            log("REDRAW_ERR", repr(exc))
        state["left"] -= 1
        if state["left"] <= 0:
            then()
            return None
        return 0.4

    tick.__name__ = "stage01b_c_redraw"
    bpy.app.timers.register(tick, first_interval=0.2, persistent=True)


def screenshot(name: str) -> Path:
    path = SHOTS / name
    SHOTS.mkdir(parents=True, exist_ok=True)
    win = window()
    screen = studio_screen()
    with bpy.context.temp_override(window=win, screen=screen):
        result = bpy.ops.screen.screenshot(filepath=str(path))
    log("SHOT", name, result, path.stat().st_size if path.is_file() else None)
    return path


def visible_panels(space) -> list[str]:
    """Registered Properties panels whose context and poll match the current space."""
    try:
        import bl_app_override
    except Exception:  # noqa: BLE001
        return []
    current = str(space.context).lower()
    names: list[str] = []
    for cls in bl_app_override.class_filter(bpy.types.Panel):
        if getattr(cls, "bl_space_type", "") != "PROPERTIES":
            continue
        if getattr(cls, "bl_region_type", "") != "WINDOW":
            continue
        raw = getattr(cls, "bl_context", "") or ""
        contexts = [raw] if isinstance(raw, str) else list(raw)
        if current not in [str(item).lower() for item in contexts]:
            continue
        try:
            if not cls.poll(bpy.context):
                continue
        except Exception:  # noqa: BLE001
            continue
        names.append(cls.__name__)
    return sorted(names)


def log_space(tab: str) -> None:
    screen = studio_screen()
    area = project_area(screen)
    if area is None:
        log("SPACE", tab, "no PROPERTIES area")
        return
    space = area.spaces.active
    log(
        "SPACE",
        tab,
        "context",
        space.context,
        "pin_id",
        getattr(space.pin_id, "name", None) if space.pin_id is not None else None,
        "use_pin_id",
        space.use_pin_id,
        "region_w",
        area.width,
    )
    log("PANELS", tab, ",".join(visible_panels(space)))
    for name in (
        "PLINTH_PT_scene_part",
        "PLINTH_PT_scene_info",
        "OBJECT_PT_transform",
        "OBJECT_PT_visibility",
        "PLINTH_PT_cameras",
        "PLINTH_PT_camera_position",
        "DATA_PT_lens",
        "DATA_PT_camera_dof",
        "DATA_PT_camera",
        "DATA_PT_camera_safe_areas",
        "PLINTH_PT_environments",
        "PLINTH_PT_environment_adjustments",
        "PLINTH_PT_environment_transform",
        "PLINTH_PT_environment_background",
        "PLINTH_PT_environment_ground",
        "CYCLES_WORLD_PT_surface",
        "CYCLES_WORLD_PT_settings",
        "PLINTH_PT_studio",
        "PLINTH_PT_lights",
        "PLINTH_PT_lightmix",
        "CYCLES_RENDER_PT_light_paths",
        "CYCLES_RENDER_PT_sampling",
        "PLINTH_PT_image_resolution",
        "PLINTH_PT_image_tone",
        "PLINTH_PT_image_curves",
        "PLINTH_PT_image_denoise",
        "PLINTH_PT_region_render",
        "RENDER_PT_format",
        "RENDER_PT_output",
    ):
        cls = getattr(bpy.types, name, None)
        if cls is not None:
            log(
                "PANELCLS",
                name,
                "label",
                getattr(cls, "bl_label", None),
                "order",
                getattr(cls, "bl_order", None),
            )


def collapse_panels(tab: str) -> None:
    """Mark the tab's Blender panels DEFAULT_CLOSED for the screenshot (re-registered)."""
    for name in COLLAPSE.get(tab, []):
        cls = getattr(bpy.types, name, None)
        if cls is None or not getattr(cls, "is_registered", False):
            log("COLLAPSE", name, "unavailable")
            continue
        options = set(getattr(cls, "bl_options", set()) or set())
        if "DEFAULT_CLOSED" in options:
            continue
        try:
            bpy.utils.unregister_class(cls)
            cls.bl_options = options | {"DEFAULT_CLOSED"}
            bpy.utils.register_class(cls)
            log("COLLAPSE", name, sorted(cls.bl_options))
        except Exception as exc:  # noqa: BLE001
            log("COLLAPSE_ERR", name, repr(exc))


def apply_library_finish() -> None:
    """Give Speaker Body a real Plinth finish so the Material tab shows its controls."""
    import importlib

    finishes = importlib.import_module(MODULE + ".core.finishes")
    builder = importlib.import_module(MODULE + ".ui.finish_builder")
    spec = finishes.library_spec("anodised_black")
    scene = bpy.context.scene
    obj = scene.objects.get("Speaker Body")
    if spec is None or obj is None or not obj.material_slots:
        log("FINISH", "unavailable", spec, obj)
        return
    material = None
    for item in bpy.data.materials:
        if str(item.get(finishes.KEY_FINISH_ID, "") or "") == spec.id:
            material = item
            break
    if material is None:
        material = builder.create_finish_material(spec)
    obj.material_slots[0].material = material
    log(
        "FINISH",
        material.name,
        spec.id,
        "finish_type",
        getattr(builder.finish_type_of_material(material), "name", None),
    )


def log_finish_controls() -> None:
    """Log the active finish model and the proxy property each row draws."""
    import importlib

    finish_inspector = importlib.import_module(MODULE + ".ui.finish_inspector")
    material_tab = importlib.import_module(MODULE + ".ui.material_tab")
    material = finish_inspector.active_material(bpy.context)
    model = finish_inspector.build_model(bpy.context, material)
    proxy = bpy.context.window_manager.plinth_ui.finish_proxy
    material_tab._sync_proxy(proxy, material, model)
    rows = []
    for control in (*model.controls, *model.advanced):
        attr = material_tab._control_attr(material, control)
        value = getattr(proxy, attr) if attr else None
        if isinstance(value, bool):
            pass
        elif isinstance(value, (int, float)):
            value = round(float(value), 3)
        elif value is not None:
            value = tuple(round(float(item), 3) for item in value)
        rows.append((control.label, control.kind, attr, value))
    log(
        "CONTROLS",
        getattr(material, "name", None),
        "has_finish",
        model.has_finish,
        "note",
        model.note,
        rows,
    )


def select_part() -> None:
    scene = bpy.context.scene
    obj = scene.objects.get("Speaker Body")
    if obj is None:
        return
    for other in scene.objects:
        try:
            other.select_set(False)
        except Exception:  # noqa: BLE001
            pass
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    active = bpy.context.view_layer.objects.active
    log("ACTIVE", active.name if active is not None else None)
    import importlib

    project_tabs = importlib.import_module(MODULE + ".ui.project_tabs")
    project_tabs.apply(bpy.context)


def prepare_preset() -> None:
    """Apply the real Stage 05 Clean white preset for the Environment/Lighting/Image shots."""
    if _PREPARED["done"]:
        return
    _PREPARED["done"] = True
    import importlib

    result = bpy.ops.plinth.apply_studio_preset(preset_id="clean_white")
    scene = bpy.context.scene
    lights = sorted(obj.name for obj in scene.objects if obj.type == "LIGHT")
    log(
        "PRESET",
        "clean_white",
        result,
        "world",
        getattr(scene.world, "name", None),
        "lights",
        lights,
    )
    project_tabs = importlib.import_module(MODULE + ".ui.project_tabs")
    project_tabs.apply(bpy.context)


def prepare_tab(tab: str) -> None:
    """Set up the real Stage 05 data each of the new tabs shows in its shot."""
    import importlib

    scene = bpy.context.scene
    ui = bpy.context.window_manager.plinth_ui
    if tab == "ENVIRONMENT":
        environment_tab = importlib.import_module(MODULE + ".ui.environment_tab")
        environment_tab.sync_index(bpy.context)
        log(
            "ENVIRONMENT",
            "world",
            getattr(scene.world, "name", None),
            "backdrop_ev",
            environment_tab.backdrop_ev(scene.world),
            "brightness",
            round(float(ui.environment_brightness), 3),
            "index",
            int(ui.environment_index),
        )
    elif tab == "LIGHTING":
        lighting_tab = importlib.import_module(MODULE + ".ui.lighting_tab")
        if os.environ.get("PLINTH_C_LIGHT_SUBPANELS", "") == "closed":
            # Screenshot-only: keep every per-light sub-panel closed to fit the whole tab.
            lighting_tab.active_light = lambda _context: None
            log("COLLAPSE", "PLINTH_PT_lights", "subpanels")
        lighting_tab.sync_lightmix(bpy.context)
        for item in ui.lightmix_proxy:
            if item.group == "Fill":
                item.mix_ev = -0.3
        lights = [obj for obj in scene.objects if obj.type == "LIGHT"]
        log(
            "LIGHTS",
            [
                (
                    obj.name,
                    round(float(obj.plinth_light.ev), 2),
                    round(float(obj.plinth_light.size_mm), 0),
                    round(float(obj.plinth_light.kelvin), 0),
                    round(float(obj.plinth_light.spread_deg), 0),
                    bool(obj.plinth_light.reflections_only),
                )
                for obj in lights
            ],
            "lightmix",
            [(item.group, round(float(item.mix_ev), 2)) for item in ui.lightmix_proxy],
            "preset",
            str(ui.lighting_preset),
        )
    elif tab == "IMAGE":
        image_tab = importlib.import_module(MODULE + ".ui.image_tab")
        render = scene.render
        render.use_border = True
        render.use_crop_to_border = True
        render.border_min_x = 0.25
        render.border_max_x = 0.75
        render.border_min_y = 0.25
        render.border_max_y = 0.75
        view = scene.view_settings
        log(
            "IMAGE",
            "resolution",
            render.resolution_x,
            render.resolution_y,
            render.resolution_percentage,
            "view_transform",
            view.view_transform,
            "look",
            view.look,
            "exposure",
            round(float(view.exposure), 3),
            "white_balance",
            bool(view.use_white_balance),
            "region",
            image_tab.region_pixels(scene),
        )


def take_next(index: int = 0) -> None:
    try:
        if index >= len(SHOTS_TO_TAKE):
            log("STAGE01B_C_SHOTS_OK")
            try:
                bpy.ops.wm.quit_blender()
            except Exception:  # noqa: BLE001
                pass
            return
        tab, filename = SHOTS_TO_TAKE[index]
        import importlib

        project_tabs = importlib.import_module(MODULE + ".ui.project_tabs")
        if tab in _PRESET_TABS:
            prepare_preset()
        if tab == "MATERIAL":
            apply_library_finish()
        collapse_panels(tab)
        project_tabs.set_tab(bpy.context, tab)
        project_tabs.apply(bpy.context, tab)
        prepare_tab(tab)
        log("TAB", bpy.context.window_manager.plinth_ui.project_tab)
        if tab == "MATERIAL":
            log_finish_controls()

        def finish_round() -> None:
            try:
                log_space(tab)
                screenshot(filename)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            # Let Blender settle the captured frame before switching to the next tab.
            bpy.app.timers.register(
                lambda: take_next(index + 1), first_interval=0.4, persistent=True
            )

        redraw_rounds(10, finish_round)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        log("STAGE01B_C_SHOTS_FAIL")
        try:
            bpy.ops.wm.quit_blender()
        except Exception:  # noqa: BLE001
            pass


def phase_tabs() -> None:
    try:
        win = window()
        log("WINDOW", win.x, win.y, win.width, win.height)
        screen = studio_screen()
        log("SCREEN", screen.name)
        select_part()
        take_next(0)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        log("STAGE01B_C_SHOTS_FAIL")


def main() -> None:
    LOG.write_text("", encoding="utf-8")
    bpy.context.preferences.view.show_splash = False
    if MODULE not in bpy.context.preferences.addons:
        result = bpy.ops.preferences.addon_enable(module=MODULE)
        log("ENABLE", MODULE, result)
    result = bpy.ops.wm.read_homefile(app_template=TEMPLATE_ID, load_ui=True)
    log("LOAD_TEMPLATE", TEMPLATE_ID, result)
    bpy.app.timers.register(phase_tabs, first_interval=WAIT, persistent=True)


if __name__ == "__main__":
    if bpy.app.background:
        raise SystemExit("take_stage01b_c_shots.py must run in the Blender GUI (no -b)")
    main()

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Studio-drawn left Library panel: tabs, catalogs, search, thumbnails, Scene tree.

Drawing lives in the left viewport area of the Studio template (the same GPU/blf pattern as
the right Inspector, see ``studio_draw``). Mouse input is routed here first from the
persistent ``plinth.inspector_input`` modal operator: clicks set the tab, catalog folder,
favourites filter, search text, thumbnail size, selection and Scene tree state, and dragging
a thumbnail into the centre viewport runs ``plinth.drop_finish`` under the cursor with the
Shift (linked) and Alt (unique) modifiers.
"""

from __future__ import annotations

from typing import Any

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from ..core import colour as colour_core
from ..core import drops as drops_core
from ..core import scene_tree
from ..core import studio as studio_core
from . import library, theme

_FONT_ID = 0
_SHADER: Any = None
_TEXTURES: dict[str, Any] = {}
_DRAG: dict[str, Any] | None = None
_DRAW_ERROR = [""]


# ---------------------------------------------------------------------------
# Geometry helpers


def panel_region(context, mouse_x: float, mouse_y: float) -> dict[str, Any] | None:
    """Return the left Library dock under the pointer, with panel-local coordinates."""
    window = getattr(context, "window", None)
    if window is None:
        try:
            window = bpy.context.window_manager.windows[0]
        except Exception:  # noqa: BLE001
            return None
    screen = window.screen
    if screen is None:
        return None
    areas = [area for area in screen.areas if area.type == "VIEW_3D"]
    if len(areas) != 4:
        return None
    rects = [(area.x, area.y, area.width, area.height) for area in areas]
    roles = studio_core.assign_viewport_roles(rects)
    left = None
    for index, role in enumerate(roles):
        if role == studio_core.ROLE_LEFT:
            left = areas[index]
    if left is None:
        return None
    if not (left.x <= mouse_x < left.x + left.width and left.y <= mouse_y < left.y + left.height):
        return None
    region = next((item for item in left.regions if item.type == "WINDOW"), None)
    if region is None or region.width <= 1 or region.height <= 1:
        return None
    # Region.x / Region.y are already window coordinates (the region's winrct origin).
    local_x = float(mouse_x) - region.x
    local_y = float(mouse_y) - region.y
    return {
        "x": local_x,
        "y_top": float(region.height) - local_y,
        "width": float(region.width),
        "height": float(region.height),
    }


def _hit(rect, x: float, y_top: float) -> bool:
    rx, ry, rw, rh = rect
    return rx <= x < rx + rw and ry <= y_top < ry + rh


# ---------------------------------------------------------------------------
# Layout: one pass used by both drawing and hit testing


def compute_layout(context, width: float, height: float, scale: float) -> dict[str, Any]:
    state = library.state()
    pad = 14.0 * scale
    gap = 6.0 * scale
    inner = width - 2.0 * pad
    layout: dict[str, Any] = {
        "pad": pad,
        "width": width,
        "height": height,
        "scale": scale,
        "tabs": [],
        "folders": [],
        "thumbs": [],
        "tree": [],
        "buttons": {},
        "slider": None,
        "search": None,
        "grid": None,
        "tree_area": None,
        "placeholder": "",
        "scroll_max": 0.0,
        "tree_scroll_max": 0.0,
    }
    y = pad
    layout["title_y"] = y + 2.0 * scale
    layout["buttons"]["refresh"] = (width - pad - 22.0 * scale, y, 22.0 * scale, 22.0 * scale)
    y += 28.0 * scale
    tab_size = 11.0 * scale
    x = pad
    for label in studio_core.LIBRARY_TABS:
        blf.size(_FONT_ID, tab_size)
        tab_w = float(blf.dimensions(_FONT_ID, label)[0]) + 14.0 * scale
        layout["tabs"].append({"label": label, "rect": (x - 4.0 * scale, y, tab_w, 24.0 * scale)})
        x += tab_w + 2.0 * scale
    layout["tabs_y"] = y
    y += 30.0 * scale
    tabs = library.library_core
    if state.tab not in (tabs.TAB_FINISHES, tabs.TAB_LIGHTING):
        layout["placeholder"] = tabs.tab_placeholder(state.tab)
        layout["placeholder_y"] = y + 8.0 * scale
    else:
        is_finishes = state.tab == tabs.TAB_FINISHES
        layout["search_placeholder"] = (
            "Search finishes\u2026" if is_finishes else "Search presets\u2026"
        )
        star_w = 24.0 * scale
        if is_finishes:
            layout["search"] = (pad, y, inner - star_w - gap, 24.0 * scale)
            layout["buttons"]["favourites"] = (width - pad - star_w, y, star_w, 24.0 * scale)
        else:
            layout["search"] = (pad, y, inner, 24.0 * scale)
        layout["search_text_y"] = y + 6.0 * scale
        y += 30.0 * scale
        if is_finishes and not state.flat:
            folders = library.folders_for_tab()
            rows = [
                tabs.CatalogFolder(
                    path="",
                    library="",
                    label="All assets",
                    depth=0,
                    count=len(tabs.tab_assets(state.tab, library.get_index().assets)),
                    catalog="",
                )
            ] + list(folders)
            max_rows = 7
            row_h = 18.0 * scale
            for index, folder in enumerate(rows[:max_rows]):
                layout["folders"].append(
                    {
                        "folder": folder,
                        "rect": (pad, y + index * row_h, inner, row_h),
                        "row_h": row_h,
                    }
                )
            shown = min(len(rows), max_rows)
            y += shown * row_h + gap
        if is_finishes:
            layout["buttons"]["flat"] = (pad, y, 84.0 * scale, 20.0 * scale)
        # Size label sits between the Flat list / Folders button and the slider so the long
        # label and the button never overlap ("FoldersSize 104px").
        size_text = f"Size {library.thumbnail_px()}px"
        blf.size(_FONT_ID, 10.5 * scale)
        size_label_w = float(blf.dimensions(_FONT_ID, size_text)[0])
        label_x = pad + (84.0 * scale + 8.0 * scale if is_finishes else 0.0)
        layout["size_label"] = (label_x, y, size_label_w, 20.0 * scale)
        slider_x = label_x + size_label_w + 8.0 * scale
        layout["slider"] = (
            slider_x,
            y + 3.0 * scale,
            max(24.0 * scale, width - pad - slider_x),
            14.0 * scale,
        )
        y += 26.0 * scale
        if is_finishes:
            layout["buttons"]["save"] = (pad, y, inner, 22.0 * scale)
            layout["save_y"] = y
            y += 28.0 * scale
    # Split the remaining height: about two thumbnail rows for the grid (at least 260 px),
    # and at least five Scene tree rows below it.
    thumb = float(library.thumbnail_px()) * scale
    tile_h = thumb + 20.0 * scale
    tree_top = max(y + 2.0 * tile_h + gap, y + 260.0 * scale + gap, height * 0.5)
    tree_top = min(tree_top, height - 140.0 * scale)
    tree_top = max(tree_top, y + 20.0 * scale)
    if state.tab in (tabs.TAB_FINISHES, tabs.TAB_LIGHTING):
        layout["grid"] = (pad, y, inner, max(20.0 * scale, tree_top - gap - y))
    tree_top = max(tree_top, y + 20.0 * scale)
    layout["tree_top"] = tree_top
    layout["tree_area"] = (
        pad,
        tree_top + 24.0 * scale,
        inner,
        max(20.0 * scale, height - tree_top - 24.0 * scale - pad),
    )
    _layout_grid(layout, context, state)
    _layout_tree(layout, context, state)
    return layout


def _layout_grid(layout: dict[str, Any], context, state) -> None:
    grid = layout.get("grid")
    if grid is None:
        return
    scale = layout["scale"]
    gx, gy, gw, gh = grid
    thumb = float(library.thumbnail_px()) * scale
    tile_w = max(thumb + 8.0 * scale, 64.0 * scale)
    gap = 8.0 * scale
    columns = max(1, int((gw + gap) // (tile_w + gap)))
    label_h = 14.0 * scale
    tile_h = thumb + label_h + 6.0 * scale
    assets = library.visible_assets()
    layout["grid_info"] = {
        "columns": columns,
        "tile_w": tile_w,
        "tile_h": tile_h,
        "thumb": thumb,
        "gap": gap,
        "assets": len(assets),
    }
    rows = max(1, int((len(assets) + columns - 1) // columns))
    content_h = rows * tile_h
    state.grid_scroll = max(0.0, min(state.grid_scroll, max(0.0, content_h - gh)))
    layout["scroll_max"] = max(0.0, content_h - gh)
    offset = state.grid_scroll
    favourites = library.favourites()
    for index, asset in enumerate(assets):
        row = index // columns
        col = index % columns
        tx = gx + col * (tile_w + gap)
        ty = gy + row * tile_h - offset
        if ty < gy - 0.5 or ty + tile_h > gy + gh + 0.5:
            continue
        star = 16.0 * scale
        layout["thumbs"].append(
            {
                "asset": asset,
                "rect": (tx, ty, tile_w, tile_h),
                "thumb_rect": (tx, ty, thumb, thumb),
                "star_rect": (tx + thumb - star - 2.0 * scale, ty + 2.0 * scale, star, star),
                "favourite": asset.key in favourites,
                "selected": asset.key == state.selected_key,
                "name_y": ty + thumb + 4.0 * scale,
            }
        )


def _tree_objects(context) -> list[scene_tree.TreeObject]:
    state = library.state()
    result: list[scene_tree.TreeObject] = []
    try:
        objects = list(context.scene.objects)
    except Exception:  # noqa: BLE001
        try:
            objects = list(bpy.context.window_manager.windows[0].scene.objects)
        except Exception:  # noqa: BLE001
            objects = []
    for obj in objects:
        swatch = ""
        label = ""
        if getattr(obj, "type", "") == "MESH" and obj.data is not None:
            materials = [m for m in obj.data.materials if m is not None]
            if materials:
                material = materials[0]
                swatch = library.material_swatch_hex(material)
                label = library.material_finish_name(material)
        hidden = (
            bool(getattr(obj, "hide_viewport", False))
            or bool(getattr(obj, "hide_get", lambda: False)())
            or str(obj.name) in state.tree_hidden
        )
        result.append(
            scene_tree.TreeObject(
                name=str(obj.name),
                kind=scene_tree.kind_for_type(getattr(obj, "type", "")),
                parent=str(obj.parent.name) if getattr(obj, "parent", None) is not None else "",
                hidden=hidden,
                swatch=swatch,
                finish_label=label,
            )
        )
    return result


def _layout_tree(layout: dict[str, Any], context, state) -> None:
    area = layout.get("tree_area")
    if area is None:
        return
    scale = layout["scale"]
    ax, ay, aw, ah = area
    row_h = 20.0 * scale
    try:
        rows = scene_tree.build_rows(_tree_objects(context), isolated=state.tree_isolated)
    except Exception:  # noqa: BLE001
        rows = ()
    content_h = len(rows) * row_h
    max_scroll = max(0.0, content_h - ah)
    layout["tree_scroll_max"] = max_scroll
    state.tree_scroll = max(0.0, min(float(state.tree_scroll), max_scroll))
    offset = state.tree_scroll
    for index, row in enumerate(rows):
        eye = 16.0 * scale
        ry = ay + index * row_h - offset
        if ry < ay - 0.5 or ry + row_h > ay + ah + 0.5:
            continue
        layout["tree"].append(
            {
                "row": row,
                "rect": (ax, ry, aw - 2.0 * eye - 4.0 * scale, row_h),
                "eye_rect": (ax + aw - 2.0 * eye - 4.0 * scale, ry + 2.0 * scale, eye, eye),
                "isolate_rect": (ax + aw - eye, ry + 2.0 * scale, eye, eye),
            }
        )


# ---------------------------------------------------------------------------
# GPU helpers: textured thumbnails


def _shader():
    global _SHADER
    if _SHADER is not None:
        return _SHADER
    info = gpu.types.GPUShaderCreateInfo()
    info.vertex_in(0, "VEC2", "pos")
    info.vertex_in(1, "VEC2", "uv")
    interface = gpu.types.GPUStageInterfaceInfo("plinth_image_iface")
    interface.smooth("VEC2", "v_uv")
    info.vertex_out(interface)
    info.fragment_out(0, "VEC4", "fragColor")
    info.sampler(0, "FLOAT_2D", "image")
    info.push_constant("VEC4", "rect")
    info.push_constant("VEC2", "viewport")
    info.vertex_source(
        "void main()\n"
        "{\n"
        "  vec2 p = (rect.xy + pos * rect.zw) / viewport;\n"
        "  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);\n"
        "  v_uv = uv;\n"
        "}\n"
    )
    info.fragment_source("void main()\n{\n  fragColor = texture(image, v_uv);\n}\n")
    _SHADER = gpu.shader.create_from_info(info)
    return _SHADER


def _texture_for(key: str):
    if key in _TEXTURES:
        return _TEXTURES[key]
    preview = library.preview_for(key)
    if not preview.valid:
        return None
    if len(_TEXTURES) > 512:
        _TEXTURES.clear()
    try:
        import numpy as np

        # Blender's GPUTexture only accepts a FLOAT buffer for its initial pixel data: upload
        # the stored RGBA8 preview bytes as 0..1 floats and let the texture store them as RGBA8.
        pixels = np.frombuffer(preview.rgba, dtype=np.uint8).astype(np.float32) / 255.0
        buffer = gpu.types.Buffer(
            "FLOAT", (preview.width, preview.height, 4), pixels
        )
        texture = gpu.types.GPUTexture(
            (preview.width, preview.height), format="RGBA8", data=buffer
        )
    except Exception:  # noqa: BLE001
        return None
    _TEXTURES[key] = texture
    return texture


def clear_texture_cache() -> None:
    _TEXTURES.clear()


def _draw_texture(
    texture, x: float, y_bottom: float, w: float, h: float, vw: float, vh: float
) -> bool:
    try:
        shader = _shader()
        batch = batch_for_shader(
            shader,
            "TRIS",
            {
                "pos": [
                    (0.0, 0.0),
                    (1.0, 0.0),
                    (1.0, 1.0),
                    (0.0, 0.0),
                    (1.0, 1.0),
                    (0.0, 1.0),
                ],
                "uv": [
                    (0.0, 1.0),
                    (1.0, 1.0),
                    (1.0, 0.0),
                    (0.0, 1.0),
                    (1.0, 0.0),
                    (0.0, 0.0),
                ],
            },
        )
    except Exception as exc:  # noqa: BLE001 - keep drawing the fallback swatch, but record it
        if not _DRAW_ERROR[0]:
            _DRAW_ERROR[0] = repr(exc)
        return False
    try:
        shader.bind()
        shader.uniform_float("rect", (float(x), float(y_bottom), float(w), float(h)))
        shader.uniform_float("viewport", (float(vw), float(vh)))
        shader.uniform_sampler("image", texture)
        batch.draw(shader)
    except Exception as exc:  # noqa: BLE001 - keep drawing the fallback swatch, but record it
        if not _DRAW_ERROR[0]:
            _DRAW_ERROR[0] = repr(exc)
        return False
    return True


def _draw_swatch(x: float, y_bottom: float, w: float, h: float, hex_colour: str) -> None:
    from . import studio_draw

    try:
        red, green, blue, _alpha = colour_core.hex_to_linear_rgba(hex_colour or "#808080")
        colour = (red, green, blue, 1.0)
    except ValueError:
        colour = (0.5, 0.5, 0.5, 1.0)
    studio_draw._rect(x, y_bottom, w, h, colour)


# ---------------------------------------------------------------------------
# Drawing


def draw_panel(context, width: float, height: float, scale: float) -> None:
    """Draw the whole left Library panel (called from ``studio_draw``)."""
    from . import studio_draw

    studio_draw._draw_panel_frame(width, height)
    try:
        layout = compute_layout(context, width, height, scale)
        _draw_layout(context, layout, width, height, scale)
    except Exception as exc:  # noqa: BLE001 - the viewport must never fail to draw
        if not _DRAW_ERROR[0]:
            _DRAW_ERROR[0] = repr(exc)
        studio_draw._text(
            "Library", 16.0 * scale, height - 30.0 * scale, 15.0 * scale, theme.PANEL_HEADING
        )
        studio_draw._text(
            "Library panel error: see window console",
            16.0 * scale,
            height - 56.0 * scale,
            11.0 * scale,
            theme.PANEL_MUTED,
        )
        return
    _draw_toast(context, width, height, scale)


def last_draw_error() -> str:
    return _DRAW_ERROR[0]


def _draw_layout(
    context, layout: dict[str, Any], width: float, height: float, scale: float
) -> None:
    from . import studio_draw

    state = library.state()
    pad = layout["pad"]
    studio_draw._text(
        "Library", pad, height - layout["title_y"] - 16.0 * scale, 15.0 * scale, theme.PANEL_HEADING
    )
    rx, ry, rw, rh = layout["buttons"]["refresh"]
    studio_draw._rect(rx, height - ry - rh, rw, rh, theme.INSPECTOR_BUTTON)
    studio_draw._text(
        "\u21bb",
        rx + 5.0 * scale,
        height - ry - rh + 5.0 * scale,
        13.0 * scale,
        theme.PANEL_HEADING,
    )
    # Tabs
    for tab in layout["tabs"]:
        tx, ty, tw, th = tab["rect"]
        active = tab["label"] == state.tab
        bottom = height - ty - th
        if active:
            studio_draw._rect(tx, bottom, tw, th, theme.PANEL_TAB_ACTIVE)
            studio_draw._rect(tx, bottom, tw, 2.0 * scale, theme.PANEL_TAB_UNDERLINE)
        studio_draw._text(
            tab["label"],
            tx + 5.0 * scale,
            bottom + 7.0 * scale,
            11.0 * scale,
            theme.PANEL_HEADING if active else theme.PANEL_TEXT,
        )
    if layout["placeholder"]:
        studio_draw._text(
            layout["placeholder"],
            pad,
            height - layout["placeholder_y"],
            11.0 * scale,
            theme.PANEL_MUTED,
        )
    else:
        _draw_finishes_tab(context, layout, width, height, scale)
    _draw_tree(context, layout, width, height, scale)
    if _DRAG is not None:
        _draw_drag_label(context, width, height, scale)


def _draw_finishes_tab(context, layout, width: float, height: float, scale: float) -> None:
    from . import studio_draw

    state = library.state()
    sx, sy, sw, sh = layout["search"]
    bottom = height - sy - sh
    studio_draw._rect(sx, bottom, sw, sh, theme.INSPECTOR_ROW_BACKGROUND)
    studio_draw._rect(
        sx,
        bottom,
        sw,
        1.0,
        theme.INSPECTOR_BUTTON_BORDER if state.search_focus else theme.PANEL_BORDER,
    )
    studio_draw._rect(sx, bottom + sh - 1.0, sw, 1.0, theme.PANEL_BORDER)
    text = state.search.strip() or layout.get("search_placeholder", "Search finishes\u2026")
    colour = theme.PANEL_HEADING if state.search.strip() else theme.PANEL_MUTED
    if state.search_focus:
        text += "|"
    studio_draw._text(
        studio_draw._fit_text(text, 11.0 * scale, sw - 12.0 * scale),
        sx + 6.0 * scale,
        bottom + 6.0 * scale,
        11.0 * scale,
        colour,
    )
    if "favourites" in layout["buttons"]:
        fx, fy, fw, fh = layout["buttons"]["favourites"]
        fbottom = height - fy - fh
        studio_draw._rect(
            fx,
            fbottom,
            fw,
            fh,
            theme.INSPECTOR_BUTTON if state.favourites_only else theme.INSPECTOR_ROW_BACKGROUND,
        )
        studio_draw._text(
            "\u2605",
            fx + 6.0 * scale,
            fbottom + 5.0 * scale,
            13.0 * scale,
            (1.0, 0.82, 0.25, 1.0) if state.favourites_only else theme.PANEL_MUTED,
        )
    for entry in layout["folders"]:
        folder = entry["folder"]
        rx, ry, rw, rh = entry["rect"]
        rbottom = height - ry - rh
        selected = (folder.path or "") == (state.catalog or "")
        if selected:
            studio_draw._rect(
                rx - 4.0 * scale, rbottom, rw + 8.0 * scale, rh, theme.PANEL_ROW_BACKGROUND
            )
        label = studio_draw._fit_text(
            f"{folder.label}  ({folder.count})",
            10.5 * scale,
            rw - 14.0 * scale - folder.depth * 10.0 * scale,
        )
        studio_draw._text(
            label,
            rx + 4.0 * scale + folder.depth * 10.0 * scale,
            rbottom + 4.0 * scale,
            10.5 * scale,
            theme.PANEL_HEADING if selected else theme.PANEL_TEXT,
        )
    if "flat" in layout["buttons"]:
        bx, by, bw, bh = layout["buttons"]["flat"]
        bbottom = height - by - bh
        studio_draw._rect(
            bx,
            bbottom,
            bw,
            bh,
            theme.INSPECTOR_BUTTON if state.flat else theme.INSPECTOR_ROW_BACKGROUND,
        )
        studio_draw._text(
            "Flat list" if state.flat else "Folders",
            bx + 6.0 * scale,
            bbottom + 5.0 * scale,
            10.5 * scale,
            theme.PANEL_TEXT,
        )
    slx, sly, slw, slh = layout["slider"]
    slbottom = height - sly - slh
    studio_draw._rect(slx, slbottom, slw, slh, theme.INSPECTOR_ROW_BACKGROUND)
    fraction = max(0.0, min(1.0, float(state.size)))
    studio_draw._rect(slx, slbottom, max(2.0, slw * fraction), slh, theme.INSPECTOR_SLIDER_FILL)
    lx, ly, lw, lh = layout["size_label"]
    studio_draw._text(
        f"Size {library.thumbnail_px()}px",
        lx,
        height - ly - lh + 5.0 * scale,
        10.5 * scale,
        theme.PANEL_TEXT,
    )
    if "save" in layout["buttons"]:
        svx, svy, svw, svh = layout["buttons"]["save"]
        svbottom = height - svy - svh
        studio_draw._rect(svx, svbottom, svw, svh, theme.INSPECTOR_BUTTON)
        studio_draw._rect(svx, svbottom, svw, 1.0, theme.INSPECTOR_BUTTON_BORDER)
        studio_draw._rect(svx, svbottom + svh - 1.0, svw, 1.0, theme.INSPECTOR_BUTTON_BORDER)
        studio_draw._text(
            "Save to My Finishes",
            svx + 8.0 * scale,
            svbottom + 6.0 * scale,
            11.0 * scale,
            theme.PANEL_HEADING,
        )
    grid = layout["grid"]
    if grid is not None:
        gx, gy, gw, gh = grid
        studio_draw._rect(
            gx - 4.0 * scale, height - gy - gh, gw + 8.0 * scale, 1.0, theme.PANEL_BORDER
        )
    info = layout["grid_info"]
    if info["assets"] == 0 and grid is not None:
        gx, gy, gw, gh = grid
        lighting_tab = state.tab == library.library_core.TAB_LIGHTING
        filtered = bool(state.search.strip() or state.catalog or state.favourites_only)
        if lighting_tab:
            message = "No presets match" if filtered else "No studio presets found"
        else:
            message = "No assets match" if filtered else "No material assets found"
        studio_draw._text(
            message, gx + 4.0 * scale, height - gy - 20.0 * scale, 11.0 * scale, theme.PANEL_MUTED
        )
    for thumb in layout["thumbs"]:
        asset = thumb["asset"]
        tx, ty, tw, th = thumb["rect"]
        ix, iy, iw, ih = thumb["thumb_rect"]
        bottom = height - iy - ih
        if thumb["selected"]:
            studio_draw._rect(
                tx - 2.0 * scale, height - ty - th, tw + 4.0 * scale, th, theme.PANEL_ROW_BACKGROUND
            )
        texture = _texture_for(asset.key)
        drawn = False
        if texture is not None:
            drawn = _draw_texture(texture, ix, bottom, iw, ih, width, height)
        if not drawn:
            _draw_swatch(ix, bottom, iw, ih, asset.swatch)
        border = theme.PANEL_TAB_UNDERLINE if thumb["selected"] else theme.INSPECTOR_SWATCH_BORDER
        studio_draw._rect(ix, bottom, iw, 1.0, border)
        studio_draw._rect(ix, bottom + ih - 1.0, iw, 1.0, border)
        studio_draw._rect(ix, bottom, 1.0, ih, border)
        studio_draw._rect(ix + iw - 1.0, bottom, 1.0, ih, border)
        if thumb["favourite"]:
            stx, sty, stw, sth = thumb["star_rect"]
            studio_draw._text(
                "\u2605",
                stx + 2.0 * scale,
                height - sty - sth + 1.0 * scale,
                12.0 * scale,
                (1.0, 0.82, 0.25, 1.0),
            )
        else:
            stx, sty, stw, sth = thumb["star_rect"]
            studio_draw._text(
                "\u2606",
                stx + 2.0 * scale,
                height - sty - sth + 1.0 * scale,
                12.0 * scale,
                theme.PANEL_MUTED,
            )
        name = studio_draw._fit_text(asset.name, 9.5 * scale, tw)
        studio_draw._text(
            name, tx, height - thumb["name_y"] - 10.0 * scale, 9.5 * scale, theme.PANEL_TEXT
        )


def _draw_tree(context, layout, width: float, height: float, scale: float) -> None:
    from . import studio_draw

    pad = float(layout["pad"])
    tree_top = float(layout["tree_top"])
    studio_draw._rect(pad, height - tree_top, width - 2.0 * pad, 1.0, theme.PANEL_BORDER)
    studio_draw._text(
        "Scene tree", pad, height - tree_top - 18.0 * scale, 12.5 * scale, theme.PANEL_HEADING
    )
    if not layout["tree"]:
        studio_draw._text(
            "No objects in the scene",
            pad,
            height - layout["tree_area"][1] - 6.0 * scale,
            11.0 * scale,
            theme.PANEL_MUTED,
        )
        return
    for entry in layout["tree"]:
        row = entry["row"]
        rx, ry, rw, rh = entry["rect"]
        rbottom = height - ry - rh
        if row.isolated:
            studio_draw._rect(
                rx - 4.0 * scale, rbottom, rw + 8.0 * scale, rh, theme.PANEL_TAB_ACTIVE
            )
        indent = rx + 4.0 * scale + row.depth * 8.0 * scale
        swatch = 10.0 * scale
        if row.swatch:
            _draw_swatch(indent, rbottom + 4.0 * scale, swatch, swatch, row.swatch)
            studio_draw._rect(
                indent, rbottom + 4.0 * scale, swatch, 1.0, theme.INSPECTOR_SWATCH_BORDER
            )
            studio_draw._rect(
                indent,
                rbottom + 4.0 * scale + swatch - 1.0,
                swatch,
                1.0,
                theme.INSPECTOR_SWATCH_BORDER,
            )
        label = studio_draw._fit_text(row.name, 10.5 * scale, rw - (indent - rx) - 18.0 * scale)
        colour = theme.PANEL_TEXT if row.visible else theme.PANEL_MUTED
        studio_draw._text(
            label, indent + swatch + 4.0 * scale, rbottom + 4.0 * scale, 10.5 * scale, colour
        )
        ex, ey, ew, eh = entry["eye_rect"]
        studio_draw._text(
            "\u25c9" if not row.hidden else "\u25cb",
            ex + 1.0 * scale,
            height - ey - eh + 1.0 * scale,
            11.0 * scale,
            theme.PANEL_TEXT if not row.hidden else theme.PANEL_MUTED,
        )
        ix, iy, iw, ih = entry["isolate_rect"]
        studio_draw._text(
            "\u25a3",
            ix + 1.0 * scale,
            height - iy - ih + 1.0 * scale,
            11.0 * scale,
            theme.PANEL_HEADING if row.isolated else theme.PANEL_MUTED,
        )


def _draw_drag_label(context, width: float, height: float, scale: float) -> None:
    from . import studio_draw

    asset = library.asset_by_key(str((_DRAG or {}).get("key", "")))
    if asset is None:
        return
    try:
        window = context.window
        mx = context.region.width - 120.0 * scale
        my = 24.0 * scale
        _ = window
    except Exception:  # noqa: BLE001
        mx, my = 16.0 * scale, 24.0 * scale
    text = (
        f"Drop {asset.name} to apply the studio preset"
        if asset.kind == library.library_core.KIND_PRESET
        else f"Drag {asset.name} onto a part"
    )
    text_size = 11.0 * scale
    box_w = studio_draw._text_width(text, text_size) + 16.0 * scale
    studio_draw._rect(mx, my, box_w, 24.0 * scale, theme.HUD_BACKGROUND)
    studio_draw._text(text, mx + 8.0 * scale, my + 6.0 * scale, text_size, theme.HUD_TEXT)


def _draw_toast(context, width: float, height: float, scale: float) -> None:
    from . import studio_draw

    toast = library.active_toast()
    if not toast:
        return
    text_size = 11.0 * scale
    box_w = min(width - 20.0 * scale, studio_draw._text_width(toast, text_size) + 20.0 * scale)
    box_h = 26.0 * scale
    x = (width - box_w) * 0.5
    y = 14.0 * scale
    studio_draw._rect(x, y, box_w, box_h, theme.HUD_BACKGROUND)
    studio_draw._rect(x, y, box_w, 1.0 * scale, theme.PANEL_TAB_UNDERLINE)
    studio_draw._text(
        studio_draw._fit_text(toast, text_size, box_w - 16.0 * scale),
        x + 10.0 * scale,
        y + 7.0 * scale,
        text_size,
        theme.HUD_TEXT,
    )


# ---------------------------------------------------------------------------
# Mouse / keyboard input (routed from plinth.inspector_input)


def _set_size_from_x(layout: dict[str, Any], x: float) -> None:
    slider = layout.get("slider")
    if slider is None:
        return
    sx, _sy, sw, _sh = slider
    fraction = max(0.0, min(1.0, (float(x) - sx) / max(1.0, sw)))
    library.state().size = fraction


def _op(operator: str, **properties: Any):
    try:
        return getattr(bpy.ops.plinth, operator)("EXEC_DEFAULT", **properties)
    except Exception as exc:  # noqa: BLE001 - missing context in a modal handler must not crash
        library.show_toast(str(exc), seconds=2.0)
        return None


def _drop_from_panel(context, event, key: str) -> None:
    from . import drops

    asset = library.asset_by_key(key)
    if asset is None:
        return
    if asset.kind == library.library_core.KIND_PRESET:
        if asset.preset_id:
            _op("apply_studio_preset", preset_id=asset.preset_id)
            library.show_toast(f"Applied {asset.name} studio preset", seconds=2.0)
        return
    hit = drops._hit_under_mouse(context, event)
    if hit is None or getattr(hit["object"], "type", "") != "MESH":
        library.show_toast("Drop a finish onto a part", seconds=2.0)
        return
    reference = asset.finish_id or asset.asset_reference
    mode = drops_core.modifier_mode(shift=bool(event.shift), alt=bool(event.alt))
    _op(
        "drop_finish",
        asset=reference,
        object_name=str(hit["object"].name),
        face_index=int(hit["face_index"]),
        use_hit_location=True,
        hit_location=tuple(float(v) for v in hit["location"]),
        mode=mode,
    )


def tag_redraw(context) -> None:
    """Ask every Studio viewport to redraw after a Library panel state change."""
    try:
        window = getattr(context, "window", None) or bpy.context.window
        for area in window.screen.areas:
            area.tag_redraw()
    except Exception:  # noqa: BLE001 - a missing window must never break input handling
        pass


def handle_event(context, event) -> bool:
    """Handle one modal event over the Library panel; True when consumed.

    The panel is drawn by our own GPU draw handler, so any consumed event (typing in the
    search box, a tab click, a slider drag, ...) must also tag the viewports for redraw;
    otherwise the change would only appear on the next unrelated redraw.
    """
    handled = _handle_event(context, event)
    if handled:
        tag_redraw(context)
    return handled


def _handle_event(context, event) -> bool:
    """Handle one modal event over the Library panel; True when consumed."""
    global _DRAG
    state = library.state()
    # Keyboard text input for the search box works wherever the pointer is.
    if state.search_focus:
        if event.type == "TEXTINPUT":
            text = "".join(
                ch for ch in str(getattr(event, "unicode", "") or "") if ch.isprintable()
            )
            if text and len(state.search) < 48:
                state.search += text
                state.grid_scroll = 0.0
            return True
        if event.type == "BACK_SPACE":
            state.search = state.search[:-1]
            state.grid_scroll = 0.0
            return True
        if event.type in {"RET", "NUMPAD_ENTER", "ESC"}:
            state.search_focus = False
            return True
    if state.size_drag:
        region = panel_region(context, event.mouse_x, event.mouse_y)
        if region is not None:
            layout = compute_layout(context, region["width"], region["height"], _scale_for(context))
            _set_size_from_x(layout, region["x"])
        if event.type == "LEFTMOUSE" and event.value == "RELEASE":
            state.size_drag = False
        return event.type in {"MOUSEMOVE", "LEFTMOUSE"}
    region = panel_region(context, event.mouse_x, event.mouse_y)
    if region is None:
        return _event_outside(context, event)
    scale = _scale_for(context)
    layout = compute_layout(context, region["width"], region["height"], scale)
    x = region["x"]
    y = region["y_top"]
    if event.type == "MOUSEMOVE":
        if _DRAG is not None:
            if abs(event.mouse_x - _DRAG["x0"]) > 4 or abs(event.mouse_y - _DRAG["y0"]) > 4:
                _DRAG["moved"] = True
                state.drag_key = str(_DRAG["key"])
            return True
        return False
    if event.type in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
        grid = layout.get("grid")
        if grid is not None and _hit(grid, x, y):
            step = 48.0 * scale
            direction = -1.0 if event.type == "WHEELUPMOUSE" else 1.0
            state.grid_scroll = max(
                0.0, min(float(layout["scroll_max"]), state.grid_scroll + direction * step)
            )
            return True
        tree_area = layout.get("tree_area")
        if tree_area is not None and _hit(tree_area, x, y):
            step = 20.0 * scale
            direction = -1.0 if event.type == "WHEELUPMOUSE" else 1.0
            state.tree_scroll = max(
                0.0,
                min(float(layout["tree_scroll_max"]), state.tree_scroll + direction * step),
            )
            return True
        return False
    if event.type == "ESC":
        _DRAG = None
        state.drag_key = ""
        return False
    if event.type == "LEFTMOUSE" and event.value == "RELEASE":
        drag = _DRAG
        _DRAG = None
        state.drag_key = ""
        if drag is not None and not drag.get("moved"):
            asset = library.asset_by_key(str(drag.get("key", "")))
            if (
                asset is not None
                and asset.kind == library.library_core.KIND_PRESET
                and asset.preset_id
            ):
                _op("apply_studio_preset", preset_id=asset.preset_id)
                library.show_toast(f"Applied {asset.name} studio preset", seconds=2.0)
        return True
    if event.type != "LEFTMOUSE" or event.value != "PRESS":
        return False
    if _hit(layout["buttons"]["refresh"], x, y):
        _op("library_refresh")
        return True
    for tab in layout["tabs"]:
        if _hit(tab["rect"], x, y):
            state.tab = tab["label"]
            state.grid_scroll = 0.0
            state.catalog = ""
            state.search_focus = False
            state.selected_key = ""
            return True
    if layout["placeholder"]:
        state.search_focus = False
        return True
    if layout.get("search") is not None and _hit(layout["search"], x, y):
        state.search_focus = True
        return True
    if "favourites" in layout["buttons"] and _hit(layout["buttons"]["favourites"], x, y):
        state.favourites_only = not state.favourites_only
        state.grid_scroll = 0.0
        return True
    for entry in layout["folders"]:
        if _hit(entry["rect"], x, y):
            path = str(entry["folder"].path or "")
            state.catalog = "" if state.catalog == path else path
            state.grid_scroll = 0.0
            return True
    if "flat" in layout["buttons"] and _hit(layout["buttons"]["flat"], x, y):
        state.flat = not state.flat
        return True
    slider = layout.get("slider")
    if slider is not None and _hit(
        (slider[0], slider[1] - 4.0 * scale, slider[2], slider[3] + 8.0 * scale), x, y
    ):
        state.size_drag = True
        _set_size_from_x(layout, x)
        return True
    if "save" in layout["buttons"] and _hit(layout["buttons"]["save"], x, y):
        _op("library_save_finish")
        return True
    for thumb in layout["thumbs"]:
        asset = thumb["asset"]
        if _hit(thumb["star_rect"], x, y):
            _op("library_toggle_favourite", asset_key=asset.key)
            return True
        if _hit(thumb["rect"], x, y):
            state.selected_key = asset.key
            state.search_focus = False
            _DRAG = {
                "key": asset.key,
                "x0": float(event.mouse_x),
                "y0": float(event.mouse_y),
                "moved": False,
            }
            return True
    for entry in layout["tree"]:
        row = entry["row"]
        if _hit(entry["eye_rect"], x, y):
            # The eye toggles the row: a visible row becomes hidden and vice versa.
            show = bool(row.hidden)
            if show:
                state.tree_hidden.discard(row.name)
            else:
                state.tree_hidden.add(row.name)
            _op("scene_tree_hide", name=row.name, visible=show)
            return True
        if _hit(entry["isolate_rect"], x, y):
            _op("scene_tree_isolate", name=row.name)
            return True
        if _hit(entry["rect"], x, y):
            _op("scene_tree_select", name=row.name, additive=bool(event.shift))
            return True
    state.search_focus = False
    return True


def _event_outside(context, event) -> bool:
    """Events over the rest of the window while a thumbnail drag may be in progress."""
    global _DRAG
    state = library.state()
    if _DRAG is None:
        return False
    if event.type == "MOUSEMOVE":
        if abs(event.mouse_x - _DRAG["x0"]) > 4 or abs(event.mouse_y - _DRAG["y0"]) > 4:
            _DRAG["moved"] = True
            state.drag_key = str(_DRAG["key"])
        return True
    if event.type == "LEFTMOUSE" and event.value == "RELEASE":
        drag = _DRAG
        _DRAG = None
        state.drag_key = ""
        if drag.get("moved"):
            _drop_from_panel(context, event, str(drag["key"]))
            return True
        return False
    if event.type in {"ESC", "RIGHTMOUSE"}:
        _DRAG = None
        state.drag_key = ""
        return True
    return False


def _scale_for(context) -> float:
    try:
        from . import studio_draw

        return studio_draw.ui_scale(context)
    except Exception:  # noqa: BLE001
        return 1.0

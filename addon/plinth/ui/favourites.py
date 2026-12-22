# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Favourites: an asset library of the user's own that holds a copy of each marked asset.

Blender's Asset Browser has no favourites and cannot show a hand-picked list, and other
libraries' files are not Plinth's to change. So marking an asset saves a copy of that one asset
as a small ``.blend`` in the user's "Plinth Favourites" library, and the Favourites button
shows that library. The files are the record: there is nothing else to keep in step, they
survive a Plinth update and they work in Blender without Plinth.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from zlib import crc32

import bpy

from . import draw_hooks, library

LIBRARY_NAME = library.FAVOURITES_LIBRARY_NAME
ICON_ON = "SOLO_ON"
ICON_OFF = "SOLO_OFF"

# The folder changed while the Asset Browser showed another library.
_STALE = False


def folder() -> Path:
    return library.favourites_dir()


def _collection_name(asset: Any) -> str:
    """The ``bpy.data`` collection of the asset's type, e.g. ``materials``."""
    names = {
        "MATERIAL": "materials",
        "WORLD": "worlds",
        "OBJECT": "objects",
        "COLLECTION": "collections",
        "NODETREE": "node_groups",
        "ACTION": "actions",
        "BRUSH": "brushes",
        "SCENE": "scenes",
    }
    return names.get(str(asset.id_type), "")


def file_for(asset: Any) -> Path:
    """Where the copy of ``asset`` is, or would be. A favourite's own file is itself."""
    source = Path(asset.full_library_path or bpy.data.filepath or "unsaved.blend")
    if source.parent == folder():
        return source
    identity = f"{source.parent.name}/{source.name}/{asset.id_type}/{asset.name}"
    readable = re.sub(r"[^\w\- ]+", "", asset.name).strip()[:40] or "Asset"
    return folder() / f"{readable} {crc32(identity.encode()):08x}.blend"


def is_favourite(asset: Any) -> bool:
    return file_for(asset).is_file()


def _add_catalog(asset: Any) -> None:
    """List the asset's catalog, and the ones above it, so the Favourites folders match."""
    source = library.read_catalogs(asset.full_library_path) if asset.full_library_path else {}
    path = source.get(str(asset.metadata.catalog_id), "")
    known = library.read_catalogs(folder())
    wanted = [
        f"{key}:{above}:{above.replace('/', '-')}\n"
        for key, above in sorted(source.items(), key=lambda item: item[1])
        if key not in known and f"{path}/".startswith(f"{above}/")
    ]
    if not wanted:
        return
    target = folder() / library.CATALOG_FILE
    text = target.read_text(encoding="utf-8") if target.is_file() else "VERSION 1\n\n"
    target.write_text(text + "".join(wanted), encoding="utf-8")


def add(asset: Any) -> Path:
    """Save a copy of ``asset`` into the Favourites library."""
    global _STALE
    target = file_for(asset)
    if asset.local_id is not None:
        bpy.data.libraries.write(str(target), {asset.local_id}, fake_user=True, compress=True)
    else:
        name = _collection_name(asset)
        if not name:
            raise library.LibraryError(f"{asset.name} is not something Plinth can copy")
        # A separate, temporary file in memory: nothing passes through the user's scene.
        with bpy.data.temp_data() as data:
            with data.libraries.load(asset.full_library_path) as (_have, get):
                setattr(get, name, [asset.name])
            block = getattr(get, name)[0]
            if block is None:
                raise library.LibraryError(f"{asset.name} is no longer in its library")
            data.libraries.write(str(target), {block}, fake_user=True, compress=True)
    _add_catalog(asset)
    _STALE = True
    return target


def remove(asset: Any) -> None:
    """Take ``asset`` out of the Favourites library. The original stays where it is."""
    global _STALE
    file_for(asset).unlink(missing_ok=True)
    _STALE = True


def refresh_if_stale(context: Any) -> None:
    """Make the Asset Browser in ``context`` read the Favourites folder again."""
    global _STALE
    if _STALE and bpy.ops.asset.library_refresh.poll():
        _STALE = False
        bpy.ops.asset.library_refresh()


def _shows_favourites(context: Any) -> bool:
    params = getattr(context.space_data, "params", None)
    return str(getattr(params, "asset_library_reference", "")) in (LIBRARY_NAME, "ALL")


class PLINTH_OT_library_favourite(bpy.types.Operator):
    """Add the selected asset to Favourites, or take it out."""

    bl_idname = "plinth.library_favourite"
    bl_label = "Favourite"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        if getattr(context, "asset", None) is None:
            cls.poll_message_set("Click something in the Library first")
            return False
        return True

    @classmethod
    def description(cls, context: Any, _properties: Any) -> str:
        asset = getattr(context, "asset", None)
        if asset is not None and is_favourite(asset):
            return "Take the selected asset out of Favourites"
        return "Keep a copy of the selected asset under Favourites"

    def execute(self, context: Any):
        assets = list(getattr(context, "selected_assets", None) or []) or [context.asset]
        # Everything that is selected goes the way of the asset that was clicked last.
        adding = not is_favourite(context.asset)
        changed = [asset for asset in assets if is_favourite(asset) != adding]
        names = [asset.name for asset in changed]
        for asset in changed:
            try:
                (add if adding else remove)(asset)
            except (OSError, RuntimeError) as error:
                self.report({"ERROR"}, f"{asset.name}: {error}")
                return {"CANCELLED"}
        what = names[0] if len(names) == 1 else f"{len(names)} assets"
        self.report(
            {"INFO"}, f"{what} added to Favourites" if adding else f"{what} is no longer a favourite"
        )
        if _shows_favourites(context):
            refresh_if_stale(context)
        context.area.tag_redraw()
        return {"FINISHED"}


def draw_button(layout: Any, context: Any) -> None:
    """The star button: says what it will do to the selected asset."""
    asset = getattr(context, "asset", None)
    marked = asset is not None and is_favourite(asset)
    layout.operator(
        PLINTH_OT_library_favourite.bl_idname,
        text="Remove from Favourites" if marked else "Add to Favourites",
        icon=ICON_ON if marked else ICON_OFF,
    )


def _draw_context_menu(self: Any, context: Any) -> None:
    from . import asset_browser

    if asset_browser.is_plinth_asset_browser(context) and getattr(context, "asset", None):
        draw_button(self.layout, context)
        self.layout.separator()


def register() -> None:
    draw_hooks.prepend_draw(bpy.types.ASSETBROWSER_MT_context_menu, _draw_context_menu)


def unregister() -> None:
    draw_hooks.remove_draw(bpy.types.ASSETBROWSER_MT_context_menu, _draw_context_menu)


favourites_operator_classes: tuple[type[Any], ...] = (PLINTH_OT_library_favourite,)

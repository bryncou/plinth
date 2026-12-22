# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Plinth icon map: every built-in Blender icon name used by the Studio UI.

Layout-spec §2.4 / §3 rule 4: icons are Blender's own built-ins, referenced through this
one module so the icon audit (criterion 10) has a single place to check. Stage 01b Step C
adds the six Project tab icons and the icons used by the Scene, Material and Camera tabs.
"""

from __future__ import annotations

# The six Project tabs (layout-spec §2.4 table, "Tab (icon)" column).
TAB_SCENE = "SCENE_DATA"
TAB_MATERIAL = "MATERIAL"
TAB_CAMERA = "CAMERA_DATA"
TAB_ENVIRONMENT = "WORLD"
TAB_LIGHTING = "LIGHT"
TAB_IMAGE = "IMAGE_DATA"

# Scene tab.
PART = "MESH_DATA"
FINISH = "MATERIAL"
MATERIAL = "MATERIAL"
EDIT = "GREASEPENCIL"
UNLINK = "UNLINKED"
LINKED = "LINKED"
INFO = "INFO"
SCENE_INFO = "SCENE_DATA"

# Material tab.
SAVE_TO_LIBRARY = "ASSET_MANAGER"
OPEN_GRAPH = "NODETREE"
MAKE_UNIQUE = "DUPLICATE"
IN_THIS_SCENE = "MATERIAL"
USE_MATERIAL = "CHECKMARK"

# Camera tab.
FREE_CAMERA = "CAMERA_DATA"
ADD = "ADD"
FROM_VIEW = "VIEW_CAMERA"
LOCK = "LOCKED"
POSITION = "ORIENTATION_GLOBAL"

# Environment tab.
WORLD = "WORLD"
DUPLICATE = "DUPLICATE"
REMOVE = "REMOVE"
OPEN_FILE = "FILEBROWSER"
RELOAD = "FILE_REFRESH"
UNLOCKED = "UNLOCKED"
LIGHT_PIN = "LIGHT_POINT"
PIN_ON = "HIDE_OFF"
PIN_OFF = "HIDE_ON"
WARNING = "ERROR"

# Lighting tab.
APPLY = "CHECKMARK"
LIGHT_AREA = "LIGHT_AREA"
PLACE_HIGHLIGHT = "LIGHT"

# Image tab.
REGION_DRAW = "BORDERMOVE"
CLEAR = "X"

# Lists and rows shared by several tabs.
DELETE = "TRASH"
RESET = "LOOP_BACK"
SAVE = "FILE_TICK"
UNLOCKED = "UNLOCKED"
SET_TARGET = "PIVOT_CURSOR"
SHOW_LIST = "LONGDISPLAY"
SHOW_GRID = "IMGDISPLAY"
TEXTURE = "TEXTURE"
MULTI_MATERIAL = "COLOR"
MODEL_SET = "OUTLINER_COLLECTION"
GROUP = "EMPTY_AXIS"
SHOWN = "HIDE_OFF"
HIDDEN = "HIDE_ON"
PINNED = "PINNED"
UNPINNED = "UNPINNED"
ISOLATE = "SOLO_ON"
RENDER = "RENDER_STILL"
SNAP_GROUND = "TRIA_DOWN_BAR"
CENTRE = "PIVOT_BOUNDBOX"
SELECT = "RESTRICT_SELECT_OFF"
IMAGE_STYLE = "IMAGE_DATA"
SEARCH = "VIEWZOOM"

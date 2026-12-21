# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python Studio shell rules: template identity, headings, HUD and layout roles."""

from __future__ import annotations

from collections.abc import Sequence

from .compat import BLENDER_OBJECT_LABEL

TEMPLATE_ID = "plinth_studio"
TEMPLATE_VERSION = "1.0.2"
STUDIO_NAME = "Studio"

LIBRARY_TABS: tuple[str, ...] = ("Finishes", "Lighting", "Backdrops", "Textures")
EMPTY_STATE_TEXT = "Nothing here yet"
SHOTS_TITLE = "Shots"
VARIANTS_TITLE = "Variants"

# Live render defaults (see requirement 4 of Stage 01).
ENGINE = "CYCLES"
DENOISER = "OPENIMAGEDENOISE"
VIEW_TRANSFORM = "Khronos PBR Neutral"
EXPOSURE = 0.0
PREVIEW_SAMPLES = 1024
UNIT_SYSTEM = "METRIC"
UNIT_SCALE = 1.0
LENGTH_UNIT = "MILLIMETERS"
BACKDROP_FILE = "studiolights/world/studio.exr"

# Render/view role labels.
ROLE_CENTER = "center"
ROLE_LEFT = "left"
ROLE_RIGHT = "right"
ROLE_BOTTOM = "bottom"


def inspector_heading(object_name: str | None, object_type: str | None) -> str:
    """Return the Inspector heading for the active selection.

    ``None`` (or an empty name) means nothing is selected. Meshes are product parts and lights
    get their own heading; other object types fall back to a neutral object heading.
    """
    if not object_name or not object_type:
        return "Scene"
    if object_type == "MESH":
        return f"Part: {object_name}"
    if object_type == "LIGHT":
        return f"Light: {object_name}"
    return BLENDER_OBJECT_LABEL


def format_ev(exposure: float) -> str:
    """Format a view exposure in photographic EV notation (e.g. ``EV 0.0``)."""
    return f"EV {exposure:.1f}"


def hud_text(ev: float, sample_current: int, sample_max: int, device: str) -> str:
    """Return the single-line viewport HUD: EV, samples and render device."""
    current = max(0, min(int(sample_current), int(sample_max)))
    return f"{format_ev(ev)}  ·  Sample {current}/{int(sample_max)}  ·  {device}"


def hud_status_text(ev: float, device: str) -> str:
    """Return the GPU-drawn part of the HUD (sample progress is Blender's engine info line)."""
    return f"{format_ev(ev)}  ·  {device}"


def version_tuple(version: str) -> tuple[int, ...]:
    """Parse a dotted numeric version. Non-numeric suffixes are ignored."""
    parts: list[int] = []
    for token in version.strip().split("."):
        digits = ""
        for char in token:
            if char.isdigit():
                digits += char
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def should_update_template(
    installed_version: str | None,
    bundled_version: str,
    *,
    required_files_present: bool,
) -> bool:
    """True when the installed template is missing, incomplete or older than the bundle."""
    if installed_version is None or not required_files_present:
        return True
    return version_tuple(bundled_version) > version_tuple(installed_version)


def assign_viewport_roles(rects: Sequence[tuple[float, float, float, float]]) -> list[str | None]:
    """Classify Studio screen areas as centre, left, right, bottom from their rectangles.

    ``rects`` is ``(x, y, width, height)`` in any consistent coordinate system. The Studio
    layout has four areas: a short bottom strip and three tall areas (left, centre, right).
    If a user has changed the layout to something else every role is ``None``.
    """
    if len(rects) != 4:
        return [None] * len(rects)
    heights = [rect[3] for rect in rects]
    widths = [rect[2] for rect in rects]
    bottom_index = min(range(4), key=lambda index: heights[index])
    tall = [index for index in range(4) if index != bottom_index]
    tall.sort(key=lambda index: rects[index][0])
    left_index, center_index, right_index = tall
    # Sanity check: the bottom strip should span the width and the centre should be the widest.
    widest = max(widths[left_index], widths[center_index], widths[right_index])
    if widths[bottom_index] + 1.0 < widest:
        return [None] * len(rects)
    if widths[center_index] < max(widths[left_index], widths[right_index]):
        return [None] * len(rects)
    roles: list[str | None] = [None] * 4
    roles[left_index] = ROLE_LEFT
    roles[center_index] = ROLE_CENTER
    roles[right_index] = ROLE_RIGHT
    roles[bottom_index] = ROLE_BOTTOM
    return roles


# --- Stage 01b task workspaces (requirement 10) ----------------------------------------

STUDIO_TASK = "studio"

# (workspace name, task key) in the order the workspace dropdown lists them.
TASK_WORKSPACES: tuple[tuple[str, str], ...] = (
    ("Set up", "setup"),
    ("Finishes", "finishes"),
    ("Lighting", "lighting"),
    ("Shots & Output", "shots"),
    ("Graph", "graph"),
)
TASK_KEYS: tuple[str, ...] = tuple(key for _name, key in TASK_WORKSPACES)
SHOTS_PLACEHOLDER = "Coming in Stage 06"


def task_for_workspace_name(name: str | None) -> str:
    """Return the Plinth task key for a workspace name (``studio`` for Studio/others)."""
    for workspace_name, key in TASK_WORKSPACES:
        if workspace_name == name:
            return key
    return STUDIO_TASK


def workspace_name_for_task(task: str) -> str | None:
    """Return the Plinth workspace name for a task key, or ``None``."""
    for workspace_name, key in TASK_WORKSPACES:
        if key == task:
            return workspace_name
    return None


# --- Customisable toolbar strip (requirement 11) --------------------------------------

# (tool key, label, operator bl_idname, icon concept). Only tools that exist today.
TOOLBAR_TOOLS: tuple[tuple[str, str, str, str], ...] = (
    ("import", "Import", "plinth.import_cad", "import"),
    ("add_light", "Add light", "plinth.apply_studio_preset", "add_light"),
    ("place_highlight", "Place highlight", "plinth.place_highlight", "place_highlight"),
    ("frame", "Frame product", "plinth.frame_all", "frame_all"),
    ("apply_preset", "Apply preset", "plinth.apply_studio_preset", "apply_preset"),
    ("open_graph", "Open graph", "plinth.open_graph", "open_graph"),
)
TOOLBAR_TOOL_KEYS: tuple[str, ...] = tuple(tool[0] for tool in TOOLBAR_TOOLS)

# Per-workspace default buttons (task key -> tool keys in display order).
DEFAULT_TOOLBAR: dict[str, tuple[str, ...]] = {
    STUDIO_TASK: ("import", "place_highlight", "frame", "open_graph"),
    "setup": ("import", "frame"),
    "finishes": ("open_graph", "frame"),
    "lighting": ("add_light", "place_highlight", "apply_preset"),
    "shots": ("frame", "import"),
    "graph": ("open_graph", "frame"),
}


def toolbar_tool(tool_key: str) -> tuple[str, str, str, str] | None:
    """Return ``(key, label, operator, icon concept)`` for a toolbar tool key."""
    for tool in TOOLBAR_TOOLS:
        if tool[0] == tool_key:
            return tool
    return None


def toolbar_from_string(text: str) -> list[str]:
    """Parse the comma-separated toolbar preference into known tool keys, in display order."""
    chosen = {part.strip() for part in str(text or "").split(",") if part.strip()}
    return [key for key in TOOLBAR_TOOL_KEYS if key in chosen]


def toolbar_to_string(keys: Sequence[str]) -> str:
    """Serialise tool keys into the comma-separated preference string."""
    chosen = set(keys)
    return ",".join(key for key in TOOLBAR_TOOL_KEYS if key in chosen)


def default_toolbar_string(task: str) -> str:
    """The default toolbar preference string for a task key."""
    return toolbar_to_string(DEFAULT_TOOLBAR.get(task, DEFAULT_TOOLBAR[STUDIO_TASK]))


def toggle_toolbar_tool(text: str, tool_key: str) -> str:
    """Return the preference string with ``tool_key`` ticked or unticked."""
    keys = toolbar_from_string(text)
    if tool_key in keys:
        keys.remove(tool_key)
    elif tool_key in TOOLBAR_TOOL_KEYS:
        keys.append(tool_key)
    return toolbar_to_string(keys)

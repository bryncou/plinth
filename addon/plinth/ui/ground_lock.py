# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep the Ground out of the user's pick while the Studio is on.

The Ground is three mesh planes, so a click on the background picked one of them as if it were
a part, and a finish dropped beside the product landed on it. In the Studio the planes use
Blender's own "Disable Selection" switch. They become selectable again on leaving the Studio
and in every saved file, so plain Blender opens a Ground that can be clicked as usual.

A plane the user unlocks with the arrow in the Scene tree stays unlocked.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import lighting as core

_ACTIVE = False
# Session ids, which survive undo: planes locked here, and planes the user unlocked since.
_LOCKED: set[int] = set()
_USER_UNLOCKED: set[int] = set()


def _planes() -> list[Any]:
    return [obj for obj in bpy.data.objects if obj.get(core.KEY_GROUND) and obj.library is None]


def _note_user_unlocks() -> None:
    for obj in _planes():
        if obj.session_uid in _LOCKED and not obj.hide_select:
            _LOCKED.discard(obj.session_uid)
            _USER_UNLOCKED.add(obj.session_uid)


def _lock() -> None:
    for obj in _planes():
        if not obj.hide_select and obj.session_uid not in _USER_UNLOCKED:
            obj.hide_select = True
            _LOCKED.add(obj.session_uid)


def _unlock() -> None:
    for obj in _planes():
        if obj.session_uid in _LOCKED:
            obj.hide_select = False


def refresh() -> None:
    """Lock planes that are new, for example after a lighting preset built its own Ground."""
    if _ACTIVE:
        _note_user_unlocks()
        _lock()


@bpy.app.handlers.persistent
def _on_save_pre(*_args) -> None:
    _note_user_unlocks()
    _unlock()


@bpy.app.handlers.persistent
def _on_save_post(*_args) -> None:
    _lock()


@bpy.app.handlers.persistent
def _on_undo_pre(*_args) -> None:
    _note_user_unlocks()


@bpy.app.handlers.persistent
def _on_undo_post(*_args) -> None:
    # An undo can bring back a plane as it was before it was locked.
    _lock()


_HANDLERS = (
    ("save_pre", _on_save_pre),
    ("save_post", _on_save_post),
    ("save_post_fail", _on_save_post),
    ("undo_pre", _on_undo_pre),
    ("undo_post", _on_undo_post),
    ("redo_pre", _on_undo_pre),
    ("redo_post", _on_undo_post),
)


def enter() -> None:
    """Start locking the Ground (idempotent; also run after each file load)."""
    global _ACTIVE
    _ACTIVE = True
    for name, function in _HANDLERS:
        handlers = getattr(bpy.app.handlers, name)
        if function not in handlers:
            handlers.append(function)
    refresh()


def leave() -> None:
    """Hand the planes back as they were (idempotent)."""
    global _ACTIVE
    if not _ACTIVE:
        return
    _ACTIVE = False
    for name, function in _HANDLERS:
        handlers = getattr(bpy.app.handlers, name)
        if function in handlers:
            handlers.remove(function)
    _note_user_unlocks()
    _unlock()
    _LOCKED.clear()
    _USER_UNLOCKED.clear()

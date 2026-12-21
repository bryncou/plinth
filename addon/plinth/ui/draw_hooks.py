# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Idempotent header and menu draw hooks.

Every ``append``/``prepend`` on a Blender header or menu goes through this module. A
callback is attached once (calling the helper twice still draws it once) and removed on
teardown, so repeated Open in Blender / Back to Studio cycles never double Plinth's UI.
"""

from __future__ import annotations

from typing import Any

_REGISTERED: list[tuple[Any, Any]] = []


def is_attached(owner, func) -> bool:
    """Return whether ``func`` is currently in ``owner``'s attached draw callbacks."""
    try:
        funcs = getattr(owner.draw, "_draw_funcs", None)
    except Exception:  # noqa: BLE001
        return False
    if not funcs:
        return False
    return any(item is func for item in funcs)


def attach_draw(owner, func, *, prepend: bool = False) -> bool:
    """Attach ``func`` to the draw list of ``owner`` once; return whether it was added."""
    if is_attached(owner, func):
        return False
    try:
        method = owner.prepend if prepend else owner.append
        method(func)
    except Exception:  # noqa: BLE001
        return False
    _REGISTERED.append((owner, func))
    return True


def append_draw(owner, func) -> bool:
    """Append ``func`` to ``owner`` (menu or header) exactly once."""
    return attach_draw(owner, func, prepend=False)


def prepend_draw(owner, func) -> bool:
    """Prepend ``func`` to ``owner`` (menu or header) exactly once."""
    return attach_draw(owner, func, prepend=True)


def remove_draw(owner, func) -> bool:
    """Detach ``func`` from ``owner`` (idempotent)."""
    removed = False
    for _ in range(8):
        if not is_attached(owner, func):
            break
        try:
            owner.remove(func)
        except Exception:  # noqa: BLE001
            break
        removed = True
    _REGISTERED[:] = [
        entry for entry in _REGISTERED if not (entry[0] is owner and entry[1] is func)
    ]
    return removed


def detach_all() -> None:
    """Remove every callback attached through this module (idempotent)."""
    for owner, func in reversed(list(_REGISTERED)):
        remove_draw(owner, func)
    _REGISTERED.clear()

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Material slots of one part, also when several parts share one mesh.

A repeated CAD part (four identical clamps, twelve screws) is imported as several objects on
one mesh. Blender keeps materials on the mesh by default, so writing ``obj.data.materials``
changes every repeat at once. Blender's own answer is the slot's **Link** setting: a slot
linked to ``OBJECT`` belongs to that object alone. It is ordinary ``.blend`` data, so stock
Blender shows and renders it the same, and Blender's native material drop follows it.

Every Plinth read or write of a part's finish goes through this module.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

LINK_OBJECT = "OBJECT"


def slot_materials(obj: Any) -> list[Any]:
    """Return the material in every slot of ``obj`` (``None`` for an empty slot)."""
    return [slot.material for slot in obj.material_slots]


def shares_mesh(obj: Any) -> bool:
    """Whether another object uses the same mesh as ``obj``."""
    data = getattr(obj, "data", None)
    if data is None:
        return False
    return int(data.users) - int(bool(data.use_fake_user)) > 1


def ensure_slot(obj: Any) -> bool:
    """Give a part without material slots its first one; returns whether it was added."""
    if len(obj.material_slots) > 0:
        return False
    obj.data.materials.append(None)
    return True


def _own_slot(slot: Any) -> None:
    material = slot.material
    slot.link = LINK_OBJECT
    slot.material = material


def assign(obj: Any, index: int, material: Any) -> None:
    """Put ``material`` in one slot of this part only, never in the parts sharing its mesh."""
    slot = obj.material_slots[index]
    if slot.link != LINK_OBJECT and shares_mesh(obj):
        slot.link = LINK_OBJECT
    slot.material = material


def own_slots(objects: Iterable[Any]) -> int:
    """Link the slots of every part that shares its mesh to the object; returns the count.

    Run after an import, so Blender's native material drop also changes one repeat only.
    """
    changed = 0
    for obj in objects:
        if getattr(obj, "type", "") != "MESH" or not shares_mesh(obj):
            continue
        for slot in obj.material_slots:
            if slot.link != LINK_OBJECT:
                _own_slot(slot)
                changed += 1
    return changed

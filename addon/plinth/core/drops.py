# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure drag-and-drop and copy/paste finish rules (Stage 04).

Blender already drops a material asset onto an object. Plinth extends the drop with three
semantics, computed here from the part/slot state so the decisions are unit-tested without
Blender:

``replace``
    Drop on a part replaces the finish on the slot under the cursor only.
``linked`` (Shift-drop)
    Replace the finish on *every* slot of every part currently using the same finish as the
    slot under the cursor.
``unique`` (Alt-drop)
    Give that one slot its own unique copy of the dropped material.

Every drop reuses existing materials (a Plinth finish by ``plinth_finish_id``; any other
Blender material asset by library + asset name) so dropping the same finish repeatedly never
adds ``.001`` duplicates.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

MODE_REPLACE = "replace"
MODE_LINKED = "linked"
MODE_UNIQUE = "unique"
MODES: tuple[str, ...] = (MODE_REPLACE, MODE_LINKED, MODE_UNIQUE)

MODE_LABELS = {
    MODE_REPLACE: "Replace on part",
    MODE_LINKED: "Replace everywhere it is used",
    MODE_UNIQUE: "Make unique",
}


class DropError(ValueError):
    """Raised when a drop cannot be planned (missing part, slot or source)."""


@dataclass(frozen=True)
class SlotState:
    """One material slot of a part: its index and its material identity key."""

    index: int
    material_key: str = ""


@dataclass(frozen=True)
class PartState:
    """A mesh part and its material slots, in slot order."""

    name: str
    slots: tuple[SlotState, ...] = ()


def part_state(name: str, material_keys: Iterable[str]) -> PartState:
    return PartState(
        name=name,
        slots=tuple(SlotState(index, str(key or "")) for index, key in enumerate(material_keys)),
    )


@dataclass(frozen=True)
class DropSource:
    """What is being dropped: a Plinth finish, a material asset, or a plain material."""

    finish_id: str = ""
    asset_library: str = ""
    asset_name: str = ""
    material_name: str = ""
    label: str = ""

    @property
    def is_empty(self) -> bool:
        return not (
            self.finish_id or (self.asset_library and self.asset_name) or self.material_name
        )

    @property
    def is_asset(self) -> bool:
        return bool(self.asset_library and self.asset_name)

    def key(self) -> str:
        """Identity key of the material this source resolves to (mirrors material_key)."""
        if self.finish_id:
            return finish_key(self.finish_id)
        if self.is_asset:
            return asset_key(self.asset_library, self.asset_name)
        return material_ref_key(self.material_name)

    def reference(self) -> str:
        """Rule-style reference used for clipboard and reporting."""
        if self.finish_id:
            return self.finish_id
        if self.is_asset:
            return f"asset:{self.asset_library}/{self.asset_name}"
        return f"material:{self.material_name}"


def finish_key(finish_id: str) -> str:
    return f"finish:{finish_id}"


def asset_key(library: str, asset_name: str) -> str:
    return f"asset:{library}/{asset_name}"


def material_ref_key(material_name: str) -> str:
    return f"material:{material_name}"


def material_key(
    *,
    finish_id: str = "",
    asset_library: str = "",
    asset_name: str = "",
    material_name: str = "",
) -> str:
    """Return the identity key used to decide whether two slots use the same finish."""
    if finish_id:
        return finish_key(finish_id)
    if asset_library and asset_name:
        return asset_key(asset_library, asset_name)
    if material_name:
        return material_ref_key(material_name)
    return ""


@dataclass(frozen=True)
class SlotChange:
    """One slot a drop changes; ``unique`` asks for a private copy of the source material."""

    part: str
    slot: int
    unique: bool = False


@dataclass(frozen=True)
class DropPlan:
    """What a drop does: the slots it changes and the finish it replaces for linked drops."""

    mode: str
    source: DropSource
    target_part: str
    target_slot: int
    replaced_key: str
    changes: tuple[SlotChange, ...]


def modifier_mode(*, shift: bool = False, alt: bool = False) -> str:
    """Map Shift/Alt modifiers to a drop mode (Alt wins when both are held)."""
    if alt:
        return MODE_UNIQUE
    if shift:
        return MODE_LINKED
    return MODE_REPLACE


def _find_part(parts: Iterable[PartState], name: str) -> PartState | None:
    for part in parts:
        if part.name == name:
            return part
    return None


def find_slot(part: PartState, slot: int) -> SlotState | None:
    for state in part.slots:
        if state.index == slot:
            return state
    return None


def plan_drop(
    parts: Iterable[PartState],
    *,
    target_part: str,
    target_slot: int,
    source: DropSource,
    mode: str = MODE_REPLACE,
) -> DropPlan:
    """Plan one finish drop onto a part slot; raises :class:`DropError` when impossible."""
    if mode not in MODES:
        raise DropError(f"unknown drop mode {mode!r}; expected one of {MODES}")
    if source.is_empty:
        raise DropError("nothing to drop: no finish id, asset or material")
    part_states = list(parts)
    target = _find_part(part_states, target_part)
    if target is None:
        raise DropError(f"no part named {target_part!r}")
    slot = find_slot(target, int(target_slot))
    if slot is None:
        raise DropError(f"part {target_part!r} has no material slot {target_slot}")
    replaced_key = slot.material_key
    changes: tuple[SlotChange, ...]
    if mode == MODE_REPLACE:
        changes = (SlotChange(target.name, slot.index, False),)
    elif mode == MODE_UNIQUE:
        changes = (SlotChange(target.name, slot.index, True),)
    else:  # MODE_LINKED
        if not replaced_key:
            changes = (SlotChange(target.name, slot.index, False),)
        else:
            linked: list[SlotChange] = []
            for part in part_states:
                for state in part.slots:
                    if state.material_key == replaced_key:
                        linked.append(SlotChange(part.name, state.index, False))
            changes = tuple(linked) or (SlotChange(target.name, slot.index, False),)
    return DropPlan(
        mode=mode,
        source=source,
        target_part=target.name,
        target_slot=slot.index,
        replaced_key=replaced_key,
        changes=changes,
    )


def slot_under_cursor(face_material_index: int, slot_count: int) -> int:
    """Return the material slot index for the face hit by the drop raycast."""
    count = int(slot_count)
    if count <= 0:
        return 0
    return max(0, min(count - 1, int(face_material_index)))


# ---------------------------------------------------------------------------
# Copy/paste finish (eyedropper)


@dataclass(frozen=True)
class ClipboardEntry:
    """The finish picked up by Shift-click; pasted by the next Shift-click."""

    finish_id: str = ""
    asset_library: str = ""
    asset_name: str = ""
    material_name: str = ""
    label: str = ""

    def source(self) -> DropSource:
        return DropSource(
            finish_id=self.finish_id,
            asset_library=self.asset_library,
            asset_name=self.asset_name,
            material_name=self.material_name,
            label=self.label,
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "plinth_finish_id": self.finish_id,
            "plinth_asset_library": self.asset_library,
            "plinth_asset_name": self.asset_name,
            "plinth_material_name": self.material_name,
            "plinth_label": self.label,
        }

    @classmethod
    def from_dict(cls, data: dict[str, str]) -> ClipboardEntry:
        return cls(
            finish_id=str(data.get("plinth_finish_id", "")),
            asset_library=str(data.get("plinth_asset_library", "")),
            asset_name=str(data.get("plinth_asset_name", "")),
            material_name=str(data.get("plinth_material_name", "")),
            label=str(data.get("plinth_label", "")),
        )


def toast_text(action: str, label: str) -> str:
    """Return the HUD toast text for pick/paste/drop feedback."""
    return f"{action}: {label}" if label else action


# ---------------------------------------------------------------------------
# Names of recoloured finishes

# Colour words the library's finish names use, so "White Satin Plastic" can become
# "Teal Satin Plastic".
FINISH_COLOUR_WORDS: tuple[str, ...] = (
    "Black",
    "White",
    "Grey",
    "Red",
    "Blue",
    "Green",
    "Yellow",
    "Silver",
)


def recoloured_name(name: str, colour: str, previous_colour: str = "") -> str:
    """The name of finish ``name`` in ``colour``; ``previous_colour`` is one it was given before."""
    words = f" {name} "
    for old in (previous_colour, *FINISH_COLOUR_WORDS):
        if old and f" {old} " in words:
            return words.replace(f" {old} ", f" {colour} ", 1).strip()
    return f"{name}, {colour}"

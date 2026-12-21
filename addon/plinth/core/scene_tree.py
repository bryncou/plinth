# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure Scene tree model for the Studio left panel (Stage 04).

The tree shows every object in the scene (meshes, assemblies/empties and other objects) as a
parented list. Clicking a node selects its part(s) (a mesh selects itself; an assembly
selects its descendant meshes), each mesh row carries its finish swatch, and every row has a
hide/show toggle and an isolate toggle. Layout and selection logic live here so they are
unit-tested without Blender.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

KIND_MESH = "mesh"
KIND_EMPTY = "empty"
KIND_OTHER = "object"


def kind_for_type(object_type: str | None) -> str:
    """Map a Blender object type to a Scene tree kind."""
    if object_type == "MESH":
        return KIND_MESH
    if object_type == "EMPTY":
        return KIND_EMPTY
    return KIND_OTHER


@dataclass(frozen=True)
class TreeObject:
    """One scene object as the Scene tree sees it."""

    name: str
    kind: str = KIND_OTHER
    parent: str = ""
    hidden: bool = False
    swatch: str = ""
    finish_label: str = ""


@dataclass(frozen=True)
class SceneTreeRow:
    """One visible row of the Scene tree."""

    name: str
    kind: str
    depth: int
    hidden: bool = False
    visible: bool = True
    isolated: bool = False
    swatch: str = ""
    finish_label: str = ""
    select: tuple[str, ...] = ()
    expandable: bool = False
    child_count: int = 0


def _children_map(objects: Sequence[TreeObject]) -> dict[str, list[TreeObject]]:
    names = {obj.name for obj in objects}
    children: dict[str, list[TreeObject]] = {name: [] for name in names}
    roots: list[TreeObject] = []
    for obj in objects:
        if obj.parent and obj.parent in names and obj.parent != obj.name:
            children[obj.parent].append(obj)
        else:
            roots.append(obj)
    for items in children.values():
        items.sort(key=lambda item: item.name.lower())
    roots.sort(key=lambda item: item.name.lower())
    return {"__roots__": roots, **children}  # type: ignore[dict-item]


def _descendant_meshes(
    name: str, children: dict[str, list[TreeObject]], seen: set[str] | None = None
) -> list[str]:
    found: list[str] = []
    seen = seen if seen is not None else set()
    if name in seen:
        return found
    seen.add(name)
    for child in children.get(name, []):
        if child.kind == KIND_MESH:
            found.append(child.name)
        found.extend(_descendant_meshes(child.name, children, seen))
    return found


def build_rows(objects: Iterable[TreeObject], *, isolated: str = "") -> tuple[SceneTreeRow, ...]:
    """Flatten the scene objects into rows in depth-first, alphabetical order."""
    object_list = list(objects)
    by_name = {obj.name: obj for obj in object_list}
    roots = _children_map(object_list)["__roots__"]
    children_map = _children_map(object_list)
    rows: list[SceneTreeRow] = []

    def walk(obj: TreeObject, depth: int, parent_visible: bool, active: set[str]) -> None:
        if obj.name in active:
            return
        active = active | {obj.name}
        children = children_map.get(obj.name, [])
        visible = parent_visible and not obj.hidden
        if obj.kind == KIND_MESH:
            select: tuple[str, ...] = (obj.name,)
        else:
            select = tuple(_descendant_meshes(obj.name, children_map))
        rows.append(
            SceneTreeRow(
                name=obj.name,
                kind=obj.kind,
                depth=depth,
                hidden=bool(obj.hidden),
                visible=visible,
                isolated=bool(isolated) and obj.name == isolated,
                swatch=obj.swatch,
                finish_label=obj.finish_label,
                select=select,
                expandable=bool(children),
                child_count=len(children),
            )
        )
        for child in children:
            walk(child, depth + 1, visible, active)

    for root in roots:
        walk(root, 0, True, set())
    _ = by_name
    return tuple(rows)


def isolate_targets(objects: Iterable[TreeObject], target: str) -> set[str]:
    """Return the names kept visible when isolating ``target``: it and its descendants."""
    object_list = list(objects)
    children = _children_map(object_list)
    kept = {target}
    stack = [target]
    while stack:
        current = stack.pop()
        for child in children.get(current, []):
            if child.name not in kept:
                kept.add(child.name)
                stack.append(child.name)
    return kept


def hide_targets(objects: Iterable[TreeObject], target: str) -> set[str]:
    """Return the names hidden when isolating ``target`` (every other object)."""
    everything = {obj.name for obj in objects}
    return everything - isolate_targets(objects, target)


def assembly_path(parents: dict[str, str], name: str) -> str:
    """Return the layer/assembly path of a part, e.g. ``Assembly Colours/Housing/Face Plate``."""
    chain: list[str] = []
    current = name
    seen: set[str] = set()
    while current and current not in seen:
        seen.add(current)
        chain.append(current)
        current = str(parents.get(current, "") or "")
    chain.reverse()
    return "/".join(chain)

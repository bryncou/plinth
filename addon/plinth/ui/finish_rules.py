# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Finish Rules UI: applying rules to scene parts, locks, presets and the Scene panel.

A rule set is an ordered list of :class:`plinth.core.rules.Rule` that maps CAD colours, part
names and assembly paths to a Plinth finish id or a Blender material asset
(``asset:<library>/<material name>``). The active rule set and its JSON are stored as
``plinth`` metadata on the scene (``plinth_rules_set`` / ``plinth_rules_json``) so a plain
``.blend`` keeps them; presets are JSON files in the user config dir.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import bl_operators.presets
import bpy

from ..core import drops as drops_core
from ..core import rules as rules_core
from . import icons

PRESET_SUBDIR = rules_core.PRESET_FOLDER
SCENE_RULE_SET_KEY = "plinth_rules_set"
SCENE_RULES_JSON_KEY = "plinth_rules_json"
SCENE_REPORT_KEY = "plinth_rules_report"
LOCK_KEY = "plinth_finish_locked"
CAD_COLOURS_KEY = "plinth_cad_colours"
DEFAULT_NAME = rules_core.DEFAULT_RULE_SET_NAME

_CAD_COLOUR_RE = re.compile(r"^CAD\s*#([0-9A-Fa-f]{6})")


class RulesError(RuntimeError):
    """Raised when a rule set cannot be found or edited."""


# ---------------------------------------------------------------------------
# Presets folder and the active rule set


def presets_dir() -> Path:
    """User config folder holding Finish Rule preset JSON files."""
    from . import library

    return library.rules_config_dir()


def rule_sets() -> tuple[list[rules_core.RuleSet], list[str]]:
    return rules_core.load_rule_sets(presets_dir())


def rule_set_names() -> list[str]:
    sets, _warnings = rule_sets()
    return [rule_set.name for rule_set in sets]


def current_rule_set_name(scene) -> str:
    if scene is None:
        return DEFAULT_NAME
    try:
        name = str(scene.get(SCENE_RULE_SET_KEY, "") or "")
    except Exception:  # noqa: BLE001
        name = ""
    return name or DEFAULT_NAME


def stored_rule_set_json(scene) -> str:
    if scene is None:
        return ""
    try:
        return str(scene.get(SCENE_RULES_JSON_KEY, "") or "")
    except Exception:  # noqa: BLE001
        return ""


def current_rule_set(scene) -> rules_core.RuleSet:
    """Return the scene's active rule set (stored JSON first, then the preset, then Default)."""
    name = current_rule_set_name(scene)
    found = rules_core.resolve_rule_set(presets_dir(), name, scene_json=stored_rule_set_json(scene))
    if found is not None:
        return found
    return rules_core.default_rule_set()


def set_scene_rule_set(scene, name: str) -> rules_core.RuleSet:
    """Make ``name`` the scene's active rule set and store its JSON on the scene."""
    if scene is None:
        raise RulesError("no scene")
    name = str(name or "").strip() or DEFAULT_NAME
    found = rules_core.resolve_rule_set(presets_dir(), name)
    if found is None:
        raise RulesError(f"Finish Rules preset {name!r} was not found")
    store_rule_set(scene, found)
    return found


def store_rule_set(scene, rule_set: rules_core.RuleSet) -> None:
    """Write ``rule_set`` to the scene as ``plinth`` metadata."""
    from . import plinth_props

    scene[SCENE_RULE_SET_KEY] = rule_set.name
    scene[SCENE_RULES_JSON_KEY] = rule_set.to_json(indent=None)
    try:
        plinth_props.ensure_scene_metadata(scene)
    except Exception:  # noqa: BLE001
        pass


def store_report(scene, summary: dict[str, Any]) -> None:
    if scene is None:
        return
    try:
        scene[SCENE_REPORT_KEY] = json.dumps(summary, sort_keys=True)
    except Exception:  # noqa: BLE001
        pass


def last_report(scene) -> dict[str, Any]:
    if scene is None:
        return {}
    try:
        raw = str(scene.get(SCENE_REPORT_KEY, "") or "")
        if raw:
            value = json.loads(raw)
            if isinstance(value, dict):
                return value
    except Exception:  # noqa: BLE001
        pass
    return {}


def rule_summary_text(summary: dict[str, Any]) -> str:
    """One-line summary of an applied rule set for reports and the HUD toast."""
    name = str(summary.get("rule_set") or DEFAULT_NAME)
    assigned = int(summary.get("assigned", 0) or 0)
    locked = len(summary.get("skipped_locked") or [])
    warnings = len(summary.get("warnings") or [])
    noun = "part" if assigned == 1 else "parts"
    text = f"Finish Rules {name}: {assigned} {noun} finished"
    if locked:
        text += f", {locked} locked skipped"
    if warnings:
        text += f", {warnings} warnings"
    return text


# ---------------------------------------------------------------------------
# Locks and part colours


def is_part_locked(obj) -> bool:
    """Whether the user manually overrode this part's finish (``plinth_finish_locked``)."""
    if obj is None:
        return False
    try:
        return bool(obj.get(LOCK_KEY, False))
    except Exception:  # noqa: BLE001
        return False


def set_part_locked(obj, value: bool = True) -> None:
    """Set or clear ``plinth_finish_locked`` on a part object."""
    if obj is None:
        return
    if value:
        obj[LOCK_KEY] = True
    elif LOCK_KEY in obj:
        try:
            del obj[LOCK_KEY]
        except Exception:  # noqa: BLE001
            obj[LOCK_KEY] = False


def material_colour_hex(material) -> str:
    """Return ``#RRGGBB`` for a material: CAD colour name, finish colour, else base colour."""
    if material is None:
        return ""
    try:
        match = _CAD_COLOUR_RE.match(str(material.name or ""))
    except Exception:  # noqa: BLE001
        match = None
    if match:
        return "#" + match.group(1).upper()
    from . import library

    return library.material_swatch_hex(material)


def record_cad_colours(objects) -> int:
    """Store each imported part's CAD colour per material slot as ``plinth_cad_colours``.

    Finish Rules match the CAD colours the part was imported with, even after a finish has
    replaced the ``CAD #RRGGBB`` material: a manual override can be forced back by rules.
    Returns the number of objects that carry at least one CAD colour.
    """
    recorded = 0
    for obj in objects:
        if getattr(obj, "type", "") != "MESH" or getattr(obj, "data", None) is None:
            continue
        colours: list[str] = []
        any_cad = False
        for material in obj.data.materials:
            name = str(getattr(material, "name", "") or "") if material is not None else ""
            match = _CAD_COLOUR_RE.match(name)
            if match:
                colours.append("#" + match.group(1).upper())
                any_cad = True
            else:
                colours.append("")
        if not any_cad:
            continue
        try:
            obj[CAD_COLOURS_KEY] = json.dumps(colours)
        except Exception:  # noqa: BLE001
            continue
        recorded += 1
    return recorded


def stored_cad_colours(obj) -> list[str]:
    """Return the recorded CAD colours of a part's slots (empty list when none recorded)."""
    if obj is None:
        return []
    try:
        raw = str(obj.get(CAD_COLOURS_KEY, "") or "")
    except Exception:  # noqa: BLE001
        return []
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(value, list):
        return []
    return [str(item or "") for item in value]


def _scene_objects(scene) -> list[Any]:
    if scene is None:
        return []
    try:
        return list(scene.objects)
    except Exception:  # noqa: BLE001
        return []


def _parents_map(scene) -> dict[str, str]:
    parents: dict[str, str] = {}
    for obj in _scene_objects(scene):
        parent = getattr(obj, "parent", None)
        if parent is not None:
            parents[str(obj.name)] = str(parent.name)
    return parents


def part_path(scene, obj) -> str:
    """Return the layer/assembly path of ``obj`` (parent chain, ``/``-separated)."""
    from ..core import scene_tree

    try:
        return scene_tree.assembly_path(_parents_map(scene), str(obj.name))
    except Exception:  # noqa: BLE001
        return str(getattr(obj, "name", "") or "")


def parts_from_objects(scene, objects) -> list[rules_core.RulePart]:
    """Turn scene objects into the per-slot :class:`RulePart` list rules match against."""
    parents = _parents_map(scene)
    from ..core import scene_tree

    parts: list[rules_core.RulePart] = []
    for obj in objects:
        if getattr(obj, "type", "") != "MESH" or getattr(obj, "data", None) is None:
            continue
        try:
            materials = list(obj.data.materials)
        except Exception:  # noqa: BLE001
            materials = []
        if not materials:
            continue
        name = str(obj.name)
        try:
            path = scene_tree.assembly_path(parents, name)
        except Exception:  # noqa: BLE001
            path = name
        locked = is_part_locked(obj)
        cad_colours = stored_cad_colours(obj)
        for index, material in enumerate(materials):
            colour = cad_colours[index] if index < len(cad_colours) else ""
            parts.append(
                rules_core.RulePart(
                    name=name,
                    path=path,
                    colour=colour or material_colour_hex(material),
                    locked=locked,
                    slot_index=index,
                )
            )
    return parts


# ---------------------------------------------------------------------------
# Applying rules


def apply_rules_to_objects(
    context,
    objects,
    rule_set: rules_core.RuleSet | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Apply ``rule_set`` (default: the scene's active set) to ``objects``; returns a summary."""
    from . import library

    scene = getattr(context, "scene", None) or bpy.context.scene
    active = rule_set if rule_set is not None else current_rule_set(scene)
    if scene is not None and not stored_rule_set_json(scene):
        # Make the file self-contained: remember which rule set finished its parts.
        try:
            store_rule_set(scene, active)
        except Exception:  # noqa: BLE001
            pass
    parts = parts_from_objects(scene, objects)
    try:
        known_ids = library.known_finish_ids()
    except Exception:  # noqa: BLE001
        known_ids = set()
    try:
        available_assets = library.available_asset_pairs()
    except Exception:  # noqa: BLE001
        available_assets = set()
    result = rules_core.apply_rules(
        parts,
        active,
        known_finish_ids=known_ids,
        available_assets=available_assets,
        force=bool(force),
    )
    applied: list[dict[str, Any]] = []
    unlocked: list[str] = []
    warnings = list(result.warnings)
    for assignment in result.assignments:
        obj = bpy.data.objects.get(assignment.name)
        if obj is None or getattr(obj, "type", "") != "MESH" or obj.data is None:
            warnings.append(f"Finish Rules: part {assignment.name!r} is gone; skipped")
            continue
        slot = int(assignment.slot_index)
        if slot < 0 or slot >= len(obj.data.materials):
            warnings.append(
                f"Finish Rules: part {assignment.name!r} has no material slot {slot}; skipped"
            )
            continue
        source = drops_core.DropSource(
            finish_id=assignment.finish_id,
            asset_library=assignment.asset_library,
            asset_name=assignment.asset_name,
        )
        try:
            material = library.ensure_source_material(source)
        except Exception as exc:  # noqa: BLE001 - a bad target never fails the import
            warnings.append(f"Finish Rules: {assignment.name}: {exc}")
            continue
        obj.data.materials[slot] = material
        if force and is_part_locked(obj):
            # A forced rule assignment makes the part rule-managed again.
            set_part_locked(obj, False)
            unlocked.append(str(obj.name))
        applied.append(
            {
                "part": assignment.name,
                "path": assignment.path,
                "slot": slot,
                "colour": assignment.colour,
                "rule": int(assignment.rule_index),
                "target": assignment.target,
                "finish_id": assignment.finish_id
                or str(material.get("plinth_finish_id", "") or ""),
                "material": str(material.name),
            }
        )
    summary: dict[str, Any] = {
        "rule_set": active.name,
        "assigned": len(applied),
        "assignments": applied,
        "skipped_locked": list(result.skipped_locked),
        "unlocked": unlocked,
        "unmatched": list(result.unmatched),
        "warnings": warnings,
    }
    store_report(scene, summary)
    return summary


def apply_rules_now(
    context,
    *,
    rule_set_name: str = "",
    force: bool = False,
    objects=None,
) -> dict[str, Any]:
    """Apply the active (or named) rule set to the scene (or ``objects``) on demand."""
    from . import library

    scene = getattr(context, "scene", None) or bpy.context.scene
    if rule_set_name:
        rule_set = rules_core.resolve_rule_set(presets_dir(), rule_set_name)
        if rule_set is None:
            raise RulesError(f"Finish Rules preset {rule_set_name!r} was not found")
    else:
        rule_set = current_rule_set(scene)
    targets = (
        list(objects)
        if objects is not None
        else [obj for obj in _scene_objects(scene) if getattr(obj, "type", "") == "MESH"]
    )
    summary = apply_rules_to_objects(context, targets, rule_set, force=force)
    library.show_toast(rule_summary_text(summary), seconds=3.0)
    return summary


def apply_rules_after_import(
    context,
    objects,
    *,
    rule_set_name: str = "",
    force: bool = False,
) -> dict[str, Any]:
    """Apply Finish Rules to freshly imported ``objects``; never raises."""
    from . import library

    scene = getattr(context, "scene", None) or bpy.context.scene
    try:
        name = str(rule_set_name or "") or current_rule_set_name(scene)
        rule_set = rules_core.resolve_rule_set(
            presets_dir(), name, scene_json=stored_rule_set_json(scene)
        )
        if rule_set is None:
            rule_set = rules_core.default_rule_set()
        summary = apply_rules_to_objects(context, objects, rule_set, force=bool(force))
        library.show_toast(rule_summary_text(summary), seconds=3.0)
        return summary
    except Exception as exc:  # noqa: BLE001 - rules must never fail an import
        summary = {
            "rule_set": DEFAULT_NAME,
            "assigned": 0,
            "assignments": [],
            "skipped_locked": [],
            "unlocked": [],
            "unmatched": [],
            "warnings": [f"Finish Rules could not run: {exc}"],
        }
        store_report(scene, summary)
        return summary


# ---------------------------------------------------------------------------
# Rule editing helpers


def _active_set(scene) -> rules_core.RuleSet:
    return current_rule_set(scene)


def add_rule_to_scene(scene, rule: rules_core.Rule) -> rules_core.RuleSet:
    rule.validate()
    updated = _active_set(scene).with_rule(rule)
    store_rule_set(scene, updated)
    return updated


def remove_rule_from_scene(scene, index: int) -> rules_core.RuleSet:
    updated = _active_set(scene).without_rule(int(index))
    store_rule_set(scene, updated)
    return updated


def toggle_rule_in_scene(scene, index: int) -> rules_core.RuleSet:
    active = _active_set(scene)
    rules = list(active.rules)
    if index < 0 or index >= len(rules):
        raise RulesError(f"no rule {index}")
    rule = rules[int(index)]
    rules[int(index)] = rules_core.Rule(
        match=rule.match,
        pattern=rule.pattern,
        target=rule.target,
        enabled=not rule.enabled,
    )
    updated = rules_core.RuleSet(name=active.name, rules=tuple(rules), builtin=False)
    store_rule_set(scene, updated)
    return updated


def toggle_lock_on_objects(objects, value: bool | None = None) -> tuple[list[str], list[str]]:
    """Lock or unlock part objects; returns ``(locked_names, unlocked_names)``."""
    targets = [obj for obj in objects if getattr(obj, "type", "") == "MESH"]
    if not targets:
        return [], []
    if value is None:
        value = not is_part_locked(targets[0])
    locked: list[str] = []
    unlocked: list[str] = []
    for obj in targets:
        set_part_locked(obj, bool(value))
        (locked if value else unlocked).append(str(obj.name))
    return locked, unlocked


# ---------------------------------------------------------------------------
# Operators


class PLINTH_OT_finish_rules_apply(bpy.types.Operator):
    """Apply the active Finish Rules to every unlocked part (or forced to all)."""

    bl_idname = "plinth.finish_rules_apply"
    bl_label = "Apply Rules Now"
    bl_description = (
        "Apply the active Finish Rule set to the scene; parts with plinth_finish_locked are "
        "kept unless Force is set"
    )
    bl_options = {"REGISTER", "UNDO"}

    rule_set: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Rule Set",
        description="Rule set name (empty = the scene's active rule set)",
        default="",
    )
    force: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Force",
        description="Also overwrite parts the user manually overrode (plinth_finish_locked)",
        default=False,
    )

    def execute(self, context):
        try:
            summary = apply_rules_now(
                context, rule_set_name=str(self.rule_set or ""), force=bool(self.force)
            )
        except rules_core.RuleError as exc:
            self.report({"ERROR"}, f"Finish Rules: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, rule_summary_text(summary))
        for warning in summary.get("warnings", [])[:4]:
            self.report({"WARNING"}, warning)
        return {"FINISHED"}


class PLINTH_OT_finish_rules_set(bpy.types.Operator):
    """Choose the scene's active Finish Rule set."""

    bl_idname = "plinth.finish_rules_set"
    bl_label = "Set Finish Rule Set"
    bl_description = "Make this Finish Rule set the scene's active rule set"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Name", default="")  # type: ignore[valid-type]

    def execute(self, context):
        scene = context.scene
        try:
            rule_set = set_scene_rule_set(scene, str(self.name or ""))
        except rules_core.RuleError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        from . import library

        library.show_toast(f"Finish Rules: {rules_core.rule_summary(rule_set)}", seconds=2.5)
        return {"FINISHED"}


class PLINTH_OT_finish_rules_add(bpy.types.Operator):
    """Add a rule to the active Finish Rule set."""

    bl_idname = "plinth.finish_rules_add"
    bl_label = "Add Finish Rule"
    bl_description = "Add a Finish Rule to the active rule set"
    bl_options = {"REGISTER", "UNDO"}

    match: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Match on",
        items=(
            (
                rules_core.MATCH_COLOUR,
                "CAD colour",
                "Colour pattern #RRGGBB with Delta E tolerance",
            ),
            (rules_core.MATCH_NAME, "Part name", "Glob or re: regex on the part name"),
            (
                rules_core.MATCH_PATH,
                "Assembly path",
                "Glob or re: regex on the layer/assembly path",
            ),
        ),
        default=rules_core.MATCH_NAME,
    )
    pattern: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Pattern",
        description="#1A1A1A+/-10, *screw*, or re:^M[0-9]+$",
        default="*part*",
    )
    target: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Target",
        description="Finish id (e.g. stainless_polished) or asset:<library>/<material name>",
        default="",
    )

    def execute(self, context):
        try:
            rule_set = add_rule_to_scene(
                context.scene,
                rules_core.Rule(
                    match=str(self.match), pattern=str(self.pattern), target=str(self.target)
                ),
            )
        except rules_core.RuleError as exc:
            self.report({"ERROR"}, f"Finish Rules: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Added rule to {rule_set.name}")
        return {"FINISHED"}


class PLINTH_OT_finish_rules_remove(bpy.types.Operator):
    """Remove a rule from the active Finish Rule set."""

    bl_idname = "plinth.finish_rules_remove"
    bl_label = "Remove Finish Rule"
    bl_description = "Remove this Finish Rule from the active rule set"
    bl_options = {"REGISTER", "UNDO"}

    index: bpy.props.IntProperty(name="Index", default=-1, min=-1)  # type: ignore[valid-type]

    def execute(self, context):
        try:
            remove_rule_from_scene(context.scene, int(self.index))
        except rules_core.RuleError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_OT_finish_rules_toggle(bpy.types.Operator):
    """Enable or disable a rule in the active Finish Rule set."""

    bl_idname = "plinth.finish_rules_toggle"
    bl_label = "Toggle Finish Rule"
    bl_description = "Enable or disable this Finish Rule"
    bl_options = {"REGISTER", "UNDO"}

    index: bpy.props.IntProperty(name="Index", default=0, min=0)  # type: ignore[valid-type]

    def execute(self, context):
        try:
            toggle_rule_in_scene(context.scene, int(self.index))
        except rules_core.RuleError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_OT_finish_rules_lock(bpy.types.Operator):
    """Lock or unlock the selected parts so Finish Rules leave them alone."""

    bl_idname = "plinth.finish_rules_lock"
    bl_label = "Lock Finish"
    bl_description = (
        "Mark the selected parts as manually overridden (plinth_finish_locked) so Finish Rules "
        "never change them unless forced"
    )
    bl_options = {"REGISTER", "UNDO"}

    mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Mode",
        items=(
            ("TOGGLE", "Toggle", "Toggle the lock on selected parts"),
            ("LOCK", "Lock", "Lock the selected parts"),
            ("UNLOCK", "Unlock", "Unlock the selected parts"),
        ),
        default="TOGGLE",
    )

    def execute(self, context):
        try:
            selected = list(context.selected_objects)
        except Exception:  # noqa: BLE001
            selected = []
        if not selected:
            selected = [obj for obj in context.scene.objects if obj.select_get()]
        value: bool | None = None
        if self.mode == "LOCK":
            value = True
        elif self.mode == "UNLOCK":
            value = False
        locked, unlocked = toggle_lock_on_objects(selected, value)
        if not locked and not unlocked:
            self.report({"WARNING"}, "Select a mesh part first")
            return {"CANCELLED"}
        if locked:
            self.report({"INFO"}, f"Locked {len(locked)} part(s) against Finish Rules")
        else:
            self.report({"INFO"}, f"Unlocked {len(unlocked)} part(s) for Finish Rules")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Presets (AddPresetBase subclass, JSON in the user config dir)


def _preset_name_for_save(operator) -> str:

    scene = getattr(bpy.context, "scene", None)
    name = str(getattr(operator, "name", "") or "").strip()
    if not name and scene is not None:
        name = current_rule_set_name(scene)
    return name or DEFAULT_NAME


class PLINTH_OT_finish_rules_preset_add(bl_operators.presets.AddPresetBase, bpy.types.Operator):
    """Save the active Finish Rule set as a JSON preset in the user config dir."""

    bl_idname = "plinth.finish_rules_preset_add"
    bl_label = "Save Finish Rules Preset"
    bl_description = "Save the active Finish Rule set as a preset (JSON in the user config folder)"
    preset_menu = "PLINTH_MT_finish_rules_presets"
    preset_subdir = PRESET_SUBDIR
    preset_values = ()

    def invoke(self, context, event):
        if not self.name and context.scene is not None:
            self.name = current_rule_set_name(context.scene)
        return context.window_manager.invoke_props_dialog(self, width=320)

    def draw(self, context):
        self.layout.prop(self, "name", text="Preset Name")

    def execute(self, context):
        from . import library

        scene = context.scene
        if self.remove_name or self.remove_active:
            name = str(self.name or "").strip() or current_rule_set_name(scene)
            removed = rules_core.delete_rule_preset(presets_dir(), name)
            if not removed:
                self.report({"WARNING"}, f"Finish Rules preset {name!r} was not found")
                return {"CANCELLED"}
            if current_rule_set_name(scene) == name and scene is not None:
                scene[SCENE_RULE_SET_KEY] = DEFAULT_NAME
                if SCENE_RULES_JSON_KEY in scene:
                    del scene[SCENE_RULES_JSON_KEY]
            self.report({"INFO"}, f"Deleted Finish Rules preset {name!r}")
            return {"FINISHED"}
        name = str(self.name or "").strip() or _preset_name_for_save(self)
        if not name:
            self.report({"WARNING"}, "Give the preset a name")
            return {"CANCELLED"}
        active = current_rule_set(scene)
        preset = rules_core.RuleSet(name=name, rules=tuple(active.rules), builtin=False)
        try:
            path = rules_core.save_rule_preset(presets_dir(), preset)
            store_rule_set(scene, preset)
        except (rules_core.RuleError, OSError) as exc:
            self.report({"ERROR"}, f"Could not save Finish Rules preset: {exc}")
            return {"CANCELLED"}
        library.show_toast(f"Finish Rules preset saved: {name}", seconds=2.5)
        self.report({"INFO"}, f"Saved Finish Rules preset {name!r} ({Path(path).name})")
        return {"FINISHED"}


class PLINTH_OT_finish_rules_preset_load(bpy.types.Operator):
    """Load a Finish Rule set as the scene's active rule set."""

    bl_idname = "plinth.finish_rules_preset_load"
    bl_label = "Load Finish Rules Preset"
    bl_description = "Make this Finish Rules preset the scene's active rule set"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Name", default="")  # type: ignore[valid-type]

    def execute(self, context):
        try:
            set_scene_rule_set(context.scene, str(self.name or ""))
        except rules_core.RuleError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_OT_finish_rules_preset_remove(bpy.types.Operator):
    """Delete a Finish Rules preset from the user config dir."""

    bl_idname = "plinth.finish_rules_preset_remove"
    bl_label = "Delete Finish Rules Preset"
    bl_description = "Delete this Finish Rules preset file"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Name", default="")  # type: ignore[valid-type]

    def execute(self, context):
        name = str(self.name or "").strip() or current_rule_set_name(context.scene)
        if not rules_core.delete_rule_preset(presets_dir(), name):
            self.report({"WARNING"}, f"Finish Rules preset {name!r} was not found")
            return {"CANCELLED"}
        scene = context.scene
        if current_rule_set_name(scene) == name:
            scene[SCENE_RULE_SET_KEY] = DEFAULT_NAME
            if SCENE_RULES_JSON_KEY in scene:
                del scene[SCENE_RULES_JSON_KEY]
        self.report({"INFO"}, f"Deleted Finish Rules preset {name!r}")
        return {"FINISHED"}


class PLINTH_OT_finish_rules_export(bpy.types.Operator):
    """Export the active Finish Rule set as a JSON file for sharing."""

    bl_idname = "plinth.finish_rules_export"
    bl_label = "Export Finish Rules"
    bl_description = "Export the active Finish Rule set as a JSON file"
    bl_options = {"REGISTER"}

    filepath: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="File Path", subtype="FILE_PATH", default=""
    )
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})  # type: ignore[valid-type]
    rule_set: bpy.props.StringProperty(name="Rule Set", default="")  # type: ignore[valid-type]

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        target = str(self.filepath or "").strip()
        if not target:
            self.report({"ERROR"}, "No file path given")
            return {"CANCELLED"}
        if not target.lower().endswith(".json"):
            target += ".json"
        scene = context.scene
        active = current_rule_set(scene)
        try:
            path = rules_core.export_rule_preset_file(active, target)
        except (rules_core.RuleError, OSError) as exc:
            self.report({"ERROR"}, f"Could not export Finish Rules: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Exported Finish Rules to {Path(path).name}")
        return {"FINISHED"}


class PLINTH_OT_finish_rules_import(bpy.types.Operator):
    """Import a Finish Rule set from a JSON file into the presets folder."""

    bl_idname = "plinth.finish_rules_import"
    bl_label = "Import Finish Rules"
    bl_description = "Import a shared Finish Rule set JSON file and make it active"
    bl_options = {"REGISTER", "UNDO"}

    filepath: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="File Path", subtype="FILE_PATH", default=""
    )
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})  # type: ignore[valid-type]

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        source = str(self.filepath or "").strip()
        if not source:
            self.report({"ERROR"}, "No file path given")
            return {"CANCELLED"}
        try:
            rule_set = rules_core.import_rule_preset_file(presets_dir(), source)
            store_rule_set(context.scene, rule_set)
        except (rules_core.RuleError, OSError) as exc:
            self.report({"ERROR"}, f"Could not import Finish Rules: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Imported Finish Rules preset {rule_set.name!r}")
        return {"FINISHED"}


class PLINTH_MT_finish_rules_presets(bpy.types.Menu):
    """Finish Rules preset menu (used by Save Preset and the Scene panel)."""

    bl_idname = "PLINTH_MT_finish_rules_presets"
    bl_label = "Finish Rules Presets"

    def draw(self, context):
        layout = self.layout
        sets, warnings = rule_sets()
        active = current_rule_set_name(context.scene) if context.scene is not None else DEFAULT_NAME
        for rule_set in sets:
            op = layout.operator(
                PLINTH_OT_finish_rules_preset_load.bl_idname,
                text=rules_core.rule_summary(rule_set),
                icon=icons.icon("rule_set_active")
                if rule_set.name == active
                else icons.icon("rule_set_inactive"),
            )
            op.name = rule_set.name
        for warning in warnings:
            layout.label(text=warning, icon=icons.icon("warning"))
        layout.separator()
        layout.operator(
            PLINTH_OT_finish_rules_preset_add.bl_idname,
            text="Save Preset\u2026",
            icon=icons.icon("preset_new"),
        )
        layout.operator(
            PLINTH_OT_finish_rules_export.bl_idname, text="Export\u2026", icon=icons.icon("export")
        )
        layout.operator(
            PLINTH_OT_finish_rules_import.bl_idname, text="Import\u2026", icon=icons.icon("import")
        )


class PLINTH_PT_finish_rules(bpy.types.Panel):
    """Scene properties panel: Finish Rules (rule set, rules, Apply Rules Now, lock)."""

    bl_idname = "PLINTH_PT_finish_rules"
    bl_label = "Finish Rules"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "scene"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        active = current_rule_set(scene)
        row = layout.row(align=True)
        row.prop(scene, "plinth_rule_set", text="Rule Set")
        row.menu(PLINTH_MT_finish_rules_presets.bl_idname, text="", icon=icons.icon("preset"))
        box = layout.box()
        if not active.rules:
            box.label(text="No rules in this set", icon=icons.icon("info"))
        for index, rule in enumerate(active.rules):
            line = box.row(align=True)
            op = line.operator(
                PLINTH_OT_finish_rules_toggle.bl_idname,
                text="",
                icon=icons.icon("rule_enabled") if rule.enabled else icons.icon("rule_disabled"),
                emboss=False,
            )
            op.index = index
            line.label(text=f"{rule.pattern} \u2192 {rule.target}")
            remove = line.operator(
                PLINTH_OT_finish_rules_remove.bl_idname,
                text="",
                icon=icons.icon("remove"),
                emboss=False,
            )
            remove.index = index
        row = layout.row(align=True)
        row.operator(PLINTH_OT_finish_rules_add.bl_idname, text="Add Rule", icon=icons.icon("add"))
        row.operator(
            PLINTH_OT_finish_rules_apply.bl_idname,
            text="Apply Rules Now",
            icon=icons.icon("apply_rules"),
        )
        row = layout.row(align=True)
        force = row.operator(
            PLINTH_OT_finish_rules_apply.bl_idname,
            text="Force Apply (Locked Too)",
            icon=icons.icon("unlocked"),
        )
        force.force = True
        row = layout.row(align=True)
        lock = row.operator(
            PLINTH_OT_finish_rules_lock.bl_idname, text="Lock Selected", icon=icons.icon("locked")
        )
        lock.mode = "LOCK"
        unlock = row.operator(
            PLINTH_OT_finish_rules_lock.bl_idname,
            text="Unlock Selected",
            icon=icons.icon("unlocked"),
        )
        unlock.mode = "UNLOCK"
        report = last_report(scene)
        if report:
            layout.label(text=rule_summary_text(report), icon=icons.icon("info"))
            for warning in list(report.get("warnings") or [])[:3]:
                layout.label(text=warning, icon=icons.icon("warning"))


# ---------------------------------------------------------------------------
# Registration


def _rule_set_enum_names() -> list[str]:
    names = rule_set_names()
    return names or [DEFAULT_NAME]


def _rule_set_enum_items(self, context):
    return [(name, name, f"Finish Rule set {name}") for name in _rule_set_enum_names()]


def _get_rule_set_enum(self):
    # Blender's RNA enum getters return an integer index into the items callback.
    try:
        name = current_rule_set_name(self)
    except Exception:  # noqa: BLE001
        return 0
    names = _rule_set_enum_names()
    return names.index(name) if name in names else 0


def _set_rule_set_enum(self, value):
    try:
        names = _rule_set_enum_names()
        if isinstance(value, int):
            name = names[value] if 0 <= value < len(names) else DEFAULT_NAME
        else:
            name = str(value)
        set_scene_rule_set(self, name)
    except (RulesError, rules_core.RuleError):
        pass


def register() -> None:
    """Register the runtime scene property used by the Finish Rules panel (idempotent)."""
    if not hasattr(bpy.types.Scene, "plinth_rule_set"):
        bpy.types.Scene.plinth_rule_set = bpy.props.EnumProperty(  # type: ignore[attr-defined]
            name="Finish Rules",
            description="Active Finish Rule set (stored as plinth metadata)",
            items=_rule_set_enum_items,
            get=_get_rule_set_enum,
            set=_set_rule_set_enum,
        )


def unregister() -> None:
    if hasattr(bpy.types.Scene, "plinth_rule_set"):
        try:
            del bpy.types.Scene.plinth_rule_set  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


finish_rules_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_finish_rules_apply,
    PLINTH_OT_finish_rules_set,
    PLINTH_OT_finish_rules_add,
    PLINTH_OT_finish_rules_remove,
    PLINTH_OT_finish_rules_toggle,
    PLINTH_OT_finish_rules_lock,
    PLINTH_OT_finish_rules_preset_add,
    PLINTH_OT_finish_rules_preset_load,
    PLINTH_OT_finish_rules_preset_remove,
    PLINTH_OT_finish_rules_export,
    PLINTH_OT_finish_rules_import,
    PLINTH_MT_finish_rules_presets,
    PLINTH_PT_finish_rules,
)

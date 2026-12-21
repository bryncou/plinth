# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Finish Rules: auto-assign Finishes from CAD colours, part names and paths (Stage 04).

A :class:`RuleSet` is an ordered list of :class:`Rule` objects. Each rule matches a part on
its CAD colour (a hex pattern with a delta E tolerance such as ``#1A1A1A±10``), on its name
(glob or ``re:`` regex) or on its layer/assembly path, and points at a *target*: either a
Plinth ``plinth_finish_id`` or any Blender material asset written as
``asset:<library>/<material name>``. The first matching rule with a resolvable target wins; a
rule whose target is missing is skipped with a warning and never fails an import. Parts with
``plinth_finish_locked=True`` are left alone unless forced.

Rule sets are saved and shared as JSON presets in the user config dir (``finish_rules``
folder); the shipped default rule set is built in and never written to disk. Everything in
this module is pure Python (no ``bpy``) and unit-tested without Blender.
"""

from __future__ import annotations

import fnmatch
import json
import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from . import colour as colour_core

# JSON format version and metadata keys (everything Plinth stores is plinth_* prefixed).
SCHEMA_VERSION = 1
KEY_SCHEMA = "plinth_schema"
KEY_NAME = "plinth_name"
KEY_RULES = "plinth_rules"
KEY_MATCH = "plinth_match"
KEY_PATTERN = "plinth_pattern"
KEY_TARGET = "plinth_target"
KEY_ENABLED = "plinth_enabled"

# Rule kinds.
MATCH_COLOUR = "colour"
MATCH_NAME = "name"
MATCH_PATH = "path"
MATCH_TYPES = (MATCH_COLOUR, MATCH_NAME, MATCH_PATH)

# Target notation.
TARGET_ASSET_PREFIX = "asset:"
KIND_FINISH = "finish"
KIND_ASSET = "asset"

# Pattern notation.
REGEX_PREFIX = "re:"
COLOUR_TOLERANCE_SIGNS = ("\u00b1", "+/-", "+-")
DEFAULT_COLOUR_TOLERANCE = 10.0
DEFAULT_DELTA_E_METHOD = colour_core.DEFAULT_DELTA_E_METHOD

DEFAULT_RULE_SET_NAME = "Default"
PRESET_FOLDER = "finish_rules"
PRESET_SUFFIX = ".json"

# The rule set Plinth ships. Order matters: the first matching rule wins. Colour rules come
# first, then the fastener name rules (see handback/STAGE-04.md).
DEFAULT_RULES: tuple[tuple[str, str, str], ...] = (
    # Near-black CAD colours -> matte black plastic.
    ("colour", "#1A1A1A\u00b110", "plastic_black_matte"),
    # Near-white CAD colours -> gloss white plastic.
    ("colour", "#FFFFFF\u00b110", "plastic_white_gloss"),
    # Grey metallic CAD colours -> bead-blasted aluminium.
    ("colour", "#808080\u00b18", "aluminium_bead_blast"),
    ("colour", "#7F8C8D\u00b18", "aluminium_bead_blast"),
    ("colour", "#95A5A6\u00b18", "aluminium_bead_blast"),
    ("colour", "#BDC3C7\u00b18", "aluminium_bead_blast"),
    # Fastener names -> polished stainless.
    ("name", "*screw*", "stainless_polished"),
    ("name", "*bolt*", "stainless_polished"),
    ("name", "*nut*", "stainless_polished"),
    ("name", "*washer*", "stainless_polished"),
)


class RuleError(ValueError):
    """Raised for a malformed rule, pattern, target or rule-set document."""


@dataclass(frozen=True)
class Rule:
    """One Finish Rule: match a part on ``pattern`` and target a Finish or material asset."""

    match: str
    pattern: str
    target: str
    enabled: bool = True

    def validate(self) -> None:
        if self.match not in MATCH_TYPES:
            raise RuleError(f"unknown match type {self.match!r}; expected one of {MATCH_TYPES}")
        if not str(self.pattern).strip():
            raise RuleError("rule pattern must not be empty")
        if not str(self.target).strip():
            raise RuleError("rule target must not be empty")
        if self.match == MATCH_COLOUR:
            parse_colour_pattern(self.pattern)
        else:
            _compile_text_pattern(self.pattern)
        parse_target(self.target)

    def to_dict(self) -> dict[str, Any]:
        return {
            KEY_MATCH: self.match,
            KEY_PATTERN: self.pattern,
            KEY_TARGET: self.target,
            KEY_ENABLED: bool(self.enabled),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Rule:
        rule = cls(
            match=str(data.get(KEY_MATCH, "")),
            pattern=str(data.get(KEY_PATTERN, "")),
            target=str(data.get(KEY_TARGET, "")),
            enabled=bool(data.get(KEY_ENABLED, True)),
        )
        rule.validate()
        return rule


@dataclass(frozen=True)
class RuleSet:
    """An ordered Finish Rule set; the first matching rule with a valid target wins."""

    name: str = DEFAULT_RULE_SET_NAME
    rules: tuple[Rule, ...] = ()
    builtin: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            KEY_SCHEMA: SCHEMA_VERSION,
            KEY_NAME: self.name,
            KEY_RULES: [rule.to_dict() for rule in self.rules],
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        if indent is None:
            return json.dumps(self.to_dict(), ensure_ascii=False)
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False) + "\n"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RuleSet:
        if not isinstance(data, dict):
            raise RuleError("a Finish Rule set must be a JSON object")
        schema = data.get(KEY_SCHEMA, SCHEMA_VERSION)
        try:
            schema_version = int(schema)
        except (TypeError, ValueError) as exc:
            raise RuleError(f"invalid {KEY_SCHEMA}: {schema!r}") from exc
        if schema_version > SCHEMA_VERSION:
            raise RuleError(
                f"Finish Rule set schema {schema_version} is newer than supported "
                f"({SCHEMA_VERSION})"
            )
        raw_rules = data.get(KEY_RULES, [])
        if not isinstance(raw_rules, list):
            raise RuleError(f"{KEY_RULES} must be a list")
        rules = tuple(Rule.from_dict(item) for item in raw_rules)
        name = str(data.get(KEY_NAME, "") or DEFAULT_RULE_SET_NAME).strip()
        return cls(name=name, rules=rules)

    @classmethod
    def from_json(cls, text: str) -> RuleSet:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuleError(f"invalid Finish Rule set JSON: {exc}") from exc
        return cls.from_dict(data)

    def with_rule(self, rule: Rule, *, index: int = -1) -> RuleSet:
        """Return a copy with ``rule`` appended or replacing the rule at ``index``."""
        rule.validate()
        rules = list(self.rules)
        if index is None or index < 0 or index >= len(rules):
            rules.append(rule)
        else:
            rules[index] = rule
        return replace(self, rules=tuple(rules), builtin=False)

    def without_rule(self, index: int) -> RuleSet:
        rules = list(self.rules)
        if index < 0 or index >= len(rules):
            raise RuleError(f"rule index {index} is out of range")
        del rules[index]
        return replace(self, rules=tuple(rules), builtin=False)


def _make_default_rule_set() -> RuleSet:
    rules = tuple(Rule(match, pattern, target) for match, pattern, target in DEFAULT_RULES)
    return RuleSet(name=DEFAULT_RULE_SET_NAME, rules=rules, builtin=True)


DEFAULT_RULE_SET: RuleSet = _make_default_rule_set()


# ---------------------------------------------------------------------------
# Pattern parsing


@dataclass(frozen=True)
class ColourPattern:
    """A parsed colour rule pattern: target hex colour plus delta E tolerance."""

    colour: str
    tolerance: float
    method: str = DEFAULT_DELTA_E_METHOD


def parse_colour_pattern(pattern: str, *, method: str = DEFAULT_DELTA_E_METHOD) -> ColourPattern:
    """Parse ``#1A1A1A±10`` (delta E tolerance) into a normalised hex plus tolerance."""
    text = str(pattern or "").strip()
    if not text:
        raise RuleError("colour pattern must not be empty")
    tolerance_text = ""
    hex_part = text
    for sign in COLOUR_TOLERANCE_SIGNS:
        if sign in text:
            hex_part, _, tolerance_text = text.partition(sign)
            break
    try:
        red, green, blue = colour_core.hex_to_rgb(hex_part.strip())
    except ValueError as exc:
        raise RuleError(f"invalid colour pattern {pattern!r}: {exc}") from exc
    tolerance = DEFAULT_COLOUR_TOLERANCE
    if tolerance_text:
        try:
            tolerance = float(tolerance_text.strip())
        except ValueError as exc:
            raise RuleError(f"invalid colour tolerance in {pattern!r}") from exc
        if tolerance < 0.0:
            raise RuleError(f"colour tolerance must not be negative in {pattern!r}")
    return ColourPattern(
        colour=colour_core.rgb_to_hex((red, green, blue)),
        tolerance=tolerance,
        method=method,
    )


def _compile_text_pattern(pattern: str) -> re.Pattern[str]:
    text = str(pattern or "")
    if text.startswith(REGEX_PREFIX):
        expression = text[len(REGEX_PREFIX) :]
        try:
            return re.compile(expression, re.IGNORECASE)
        except re.error as exc:
            raise RuleError(f"invalid regular expression {pattern!r}: {exc}") from exc
    return re.compile(fnmatch.translate(text), re.IGNORECASE)


def text_pattern_matches(pattern: str, value: str) -> bool:
    """Match a part name or path against a glob (default) or ``re:`` regular expression."""
    return _compile_text_pattern(pattern).match(str(value or "")) is not None


# ---------------------------------------------------------------------------
# Target parsing


@dataclass(frozen=True)
class RuleTarget:
    """A parsed rule target: a Plinth finish id or an ``asset:library/name`` reference."""

    kind: str
    finish_id: str = ""
    library: str = ""
    asset_name: str = ""

    @property
    def reference(self) -> str:
        if self.kind == KIND_ASSET:
            return f"{TARGET_ASSET_PREFIX}{self.library}/{self.asset_name}"
        return self.finish_id


def parse_target(target: str) -> RuleTarget:
    """Parse ``finish-id`` or ``asset:<library>/<material name>``."""
    text = str(target or "").strip()
    if not text:
        raise RuleError("rule target must not be empty")
    if text.startswith(TARGET_ASSET_PREFIX):
        remainder = text[len(TARGET_ASSET_PREFIX) :]
        library, separator, name = remainder.partition("/")
        if not separator or not library.strip() or not name.strip():
            raise RuleError(
                f"invalid asset target {target!r}; expected asset:<library>/<material name>"
            )
        return RuleTarget(kind=KIND_ASSET, library=library.strip(), asset_name=name.strip())
    return RuleTarget(kind=KIND_FINISH, finish_id=text)


def asset_target(library: str, material_name: str) -> str:
    """Return the ``asset:`` target string for a material asset in ``library``."""
    return f"{TARGET_ASSET_PREFIX}{library}/{material_name}"


# ---------------------------------------------------------------------------
# Matching and applying


@dataclass(frozen=True)
class RulePart:
    """One material slot of one part as Finish Rules see it."""

    name: str
    path: str = ""
    colour: str = ""
    locked: bool = False
    slot_index: int = 0


@dataclass(frozen=True)
class RuleAssignment:
    """A Finish or asset assignment produced by a rule for one part slot."""

    name: str
    path: str
    slot_index: int
    colour: str
    rule_index: int
    target: str
    kind: str
    finish_id: str = ""
    asset_library: str = ""
    asset_name: str = ""


@dataclass(frozen=True)
class RuleResult:
    """The outcome of applying a rule set: assignments, skipped locks and warnings."""

    assignments: tuple[RuleAssignment, ...] = ()
    skipped_locked: tuple[str, ...] = ()
    unmatched: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


def rule_matches(rule: Rule, part: RulePart) -> bool:
    """Whether ``rule`` matches one part slot's colour, name or path."""
    if not rule.enabled:
        return False
    if rule.match == MATCH_COLOUR:
        if not part.colour:
            return False
        pattern = parse_colour_pattern(rule.pattern)
        try:
            return colour_core.colours_match_hex(
                pattern.colour, part.colour, pattern.tolerance, method=pattern.method
            )
        except ValueError:
            return False
    if rule.match == MATCH_NAME:
        return text_pattern_matches(rule.pattern, part.name)
    if rule.match == MATCH_PATH:
        return bool(part.path) and text_pattern_matches(rule.pattern, part.path)
    return False


def _target_available(
    target: RuleTarget,
    known_finish_ids: Collection[str],
    available_assets: Collection[tuple[str, str]],
) -> bool:
    if target.kind == KIND_FINISH:
        return target.finish_id in known_finish_ids
    return (target.library, target.asset_name) in available_assets


def apply_rules(
    parts: Iterable[RulePart],
    rule_set: RuleSet,
    *,
    known_finish_ids: Collection[str],
    available_assets: Collection[tuple[str, str]] = (),
    force: bool = False,
) -> RuleResult:
    """Apply ``rule_set`` to ``parts``; first matching rule with a valid target wins.

    Locked parts (``RulePart.locked``) are skipped unless ``force`` is true. A matching rule
    whose target is a missing finish id or material asset is skipped with a warning; later
    rules still get a chance so a bad asset reference never blocks an import.
    """
    assignments: list[RuleAssignment] = []
    skipped_locked: list[str] = []
    unmatched: list[str] = []
    warnings: list[str] = []
    warned: set[tuple[int, str]] = set()
    for part in parts:
        if part.locked and not force:
            skipped_locked.append(part.name)
            continue
        chosen: RuleAssignment | None = None
        matched_any = False
        for index, rule in enumerate(rule_set.rules):
            if not rule_matches(rule, part):
                continue
            matched_any = True
            target = parse_target(rule.target)
            if not _target_available(target, known_finish_ids, available_assets):
                marker = (index, rule.target)
                if marker not in warned:
                    warned.add(marker)
                    warnings.append(
                        f"Finish Rules: rule {index + 1} ({rule.match} {rule.pattern}) targets "
                        f"missing {rule.target}; skipped"
                    )
                continue
            chosen = RuleAssignment(
                name=part.name,
                path=part.path,
                slot_index=int(part.slot_index),
                colour=part.colour,
                rule_index=index,
                target=rule.target,
                kind=target.kind,
                finish_id=target.finish_id,
                asset_library=target.library,
                asset_name=target.asset_name,
            )
            break
        if chosen is not None:
            assignments.append(chosen)
        elif not matched_any:
            unmatched.append(part.name)
    return RuleResult(
        assignments=tuple(assignments),
        skipped_locked=tuple(skipped_locked),
        unmatched=tuple(unmatched),
        warnings=tuple(warnings),
    )


# ---------------------------------------------------------------------------
# Presets: JSON rule sets in the user config dir


def preset_filename(name: str) -> str:
    """Return a filesystem-safe preset file stem for a rule set name."""
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", str(name).strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ._-")
    return cleaned or "rules"


def preset_path(directory: str | Path, name: str) -> Path:
    return Path(directory) / f"{preset_filename(name)}{PRESET_SUFFIX}"


def builtin_rule_sets() -> tuple[RuleSet, ...]:
    return (DEFAULT_RULE_SET,)


def load_rule_sets(directory: str | Path) -> tuple[list[RuleSet], list[str]]:
    """Return the built-in rule set plus every JSON preset, and any load warnings."""
    rule_sets: list[RuleSet] = list(builtin_rule_sets())
    warnings: list[str] = []
    folder = Path(directory)
    if not folder.is_dir():
        return rule_sets, warnings
    seen = {rule_set.name for rule_set in rule_sets}
    for path in sorted(folder.glob(f"*{PRESET_SUFFIX}")):
        try:
            rule_set = RuleSet.from_json(path.read_text(encoding="utf-8"))
        except (OSError, RuleError) as exc:
            warnings.append(f"Finish Rules preset {path.name}: {exc}")
            continue
        if rule_set.name in seen:
            warnings.append(
                f"Finish Rules preset {path.name}: duplicate name {rule_set.name!r} ignored"
            )
            continue
        seen.add(rule_set.name)
        rule_sets.append(rule_set)
    return rule_sets, warnings


def rule_set_names(directory: str | Path) -> list[str]:
    rule_sets, _warnings = load_rule_sets(directory)
    return [rule_set.name for rule_set in rule_sets]


def load_rule_set(directory: str | Path, name: str) -> RuleSet | None:
    """Return the rule set called ``name`` (built-in or preset), or ``None``."""
    for rule_set in load_rule_sets(directory)[0]:
        if rule_set.name == name:
            return rule_set
    return None


def save_rule_preset(directory: str | Path, rule_set: RuleSet) -> Path:
    """Write ``rule_set`` as a JSON preset in ``directory``; returns the file path."""
    name = str(rule_set.name or "").strip()
    if not name:
        raise RuleError("a Finish Rule preset needs a name")
    if name == DEFAULT_RULE_SET_NAME:
        raise RuleError("the built-in Default Finish Rule set is read-only")
    stored = RuleSet(name=name, rules=rule_set.rules, builtin=False)
    for rule in stored.rules:
        rule.validate()
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    path = preset_path(folder, name)
    # Removing a stale file that holds the same name under a different file stem keeps one
    # preset per name.
    for other in folder.glob(f"*{PRESET_SUFFIX}"):
        if other == path:
            continue
        try:
            existing = RuleSet.from_json(other.read_text(encoding="utf-8"))
        except (OSError, RuleError):
            continue
        if existing.name == name:
            other.unlink()
    path.write_text(stored.to_json(), encoding="utf-8")
    return path


def delete_rule_preset(directory: str | Path, name: str) -> bool:
    """Delete the preset called ``name``; returns whether a file was removed."""
    if name == DEFAULT_RULE_SET_NAME:
        return False
    folder = Path(directory)
    removed = False
    if not folder.is_dir():
        return False
    for path in folder.glob(f"*{PRESET_SUFFIX}"):
        try:
            existing = RuleSet.from_json(path.read_text(encoding="utf-8"))
        except (OSError, RuleError):
            continue
        if existing.name == name:
            path.unlink()
            removed = True
    return removed


def import_rule_preset_file(
    directory: str | Path, source: str | Path, *, name: str = ""
) -> RuleSet:
    """Copy a shared JSON rule-set file into the preset folder; returns the stored set."""
    text = Path(source).read_text(encoding="utf-8")
    rule_set = RuleSet.from_json(text)
    if name:
        rule_set = RuleSet(name=name, rules=rule_set.rules)
    save_rule_preset(directory, rule_set)
    return RuleSet(name=rule_set.name, rules=rule_set.rules)


def export_rule_preset_file(rule_set: RuleSet, target: str | Path) -> Path:
    """Write ``rule_set`` as a shareable JSON file; returns the path."""
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(RuleSet(name=rule_set.name, rules=rule_set.rules).to_json(), encoding="utf-8")
    return path


def rule_set_to_json(rule_set: RuleSet) -> str:
    """Serialise a rule set to store it in scene ``plinth`` metadata."""
    return rule_set.to_json(indent=None)


def rule_set_from_json(text: str) -> RuleSet:
    """Parse a rule set stored in scene ``plinth`` metadata."""
    return RuleSet.from_json(text)


def default_rule_set() -> RuleSet:
    """Return the shipped default Finish Rule set."""
    return DEFAULT_RULE_SET


def resolve_rule_set(directory: str | Path, name: str, *, scene_json: str = "") -> RuleSet | None:
    """Return a rule set by name, preferring ``scene_json`` when the names match.

    ``scene_json`` is the rule set stored in the file's ``plinth`` metadata; it keeps a
    project self-contained even when the preset that created it is not installed.
    """
    if scene_json:
        try:
            stored = RuleSet.from_json(scene_json)
        except RuleError:
            stored = None
        if stored is not None and (not name or stored.name == name):
            return stored
    return load_rule_set(directory, name)


def rule_summary(rule_set: RuleSet) -> str:
    """Return a one-line summary of a rule set for reports and HUD text."""
    count = len(rule_set.rules)
    noun = "rule" if count == 1 else "rules"
    return f"{rule_set.name} ({count} {noun})"

# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the length unit declared by a STEP or IGES file.

OCCT converts geometry to metres because the worker creates its XCAF document in
metres before reading; this module records the file's declared unit for the
sidecar and diagnostics. STEP files declare units in the data section's
``GLOBAL_UNIT_ASSIGNED_CONTEXT``; IGES files declare them in the global section
(parameter 14, units flag). The common SI, conversion-based and IGES spellings
are recognised without a second OCCT parse.
"""

from __future__ import annotations

import re
from pathlib import Path

# name -> millimetres per unit
UNIT_MM: dict[str, float] = {
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "inch": 25.4,
    "foot": 304.8,
    "micron": 0.001,
    "mil": 0.0254,
}


_SI_PREFIX_MM: dict[str, float] = {
    "MILLI": 1.0,
    "CENTI": 10.0,
    "DECI": 100.0,
    "": 1000.0,
    "MICRO": 0.001,
    "KILO": 1_000_000.0,
}

# IGES global section parameter 14 (units flag) -> (name, millimetres per unit).
_IGES_UNIT_FLAGS: dict[int, tuple[str, float]] = {
    1: ("inch", 25.4),
    2: ("mm", 1.0),
    4: ("foot", 304.8),
    5: ("mile", 1_609_344.0),
    6: ("m", 1000.0),
    7: ("km", 1_000_000.0),
    8: ("mil", 0.0254),
    9: ("micron", 0.001),
    10: ("cm", 10.0),
    11: ("microinch", 0.0000254),
}
_IGES_UNIT_NAMES: dict[str, tuple[str, float]] = {
    "IN": ("inch", 25.4),
    "INCH": ("inch", 25.4),
    "INCHES": ("inch", 25.4),
    "MM": ("mm", 1.0),
    "MILLIMETER": ("mm", 1.0),
    "MILLIMETERS": ("mm", 1.0),
    "CM": ("cm", 10.0),
    "M": ("m", 1000.0),
    "METRE": ("m", 1000.0),
    "METER": ("m", 1000.0),
    "FT": ("foot", 304.8),
    "FOOT": ("foot", 304.8),
    "FEET": ("foot", 304.8),
    "MIL": ("mil", 0.0254),
    "UM": ("micron", 0.001),
    "MICRON": ("micron", 0.001),
}


def _base_unit_mm(text: str, entity: str | None) -> float:
    """Return mm per base unit for a conversion-based STEP length unit."""
    region = text
    if entity:
        match = re.search(rf"#{re.escape(entity)}\s*=\s*([^;]+);", text)
        if match:
            region = match.group(1)
    si = re.search(r"SI_UNIT\s*\(\s*(?:\.([A-Z]+)\.|\$)\s*,\s*\.METRE\.", region)
    if not si:
        return 1.0
    prefix = si.group(1) or ""
    return _SI_PREFIX_MM.get(prefix, 1.0)


def _from_text(text: str) -> tuple[str, float] | None:
    upper = text.upper()
    conversion = re.search(
        r"CONVERSION_BASED_UNIT\s*\(\s*'([^']+)'\s*,\s*(?:#(\d+)|[^)]*LENGTH_MEASURE_WITH_UNIT\s*\(\s*"
        r"LENGTH_MEASURE\s*\(\s*([0-9.Ee+-]+))",
        upper,
    )
    if conversion:
        raw_name = conversion.group(1).strip().lower()
        entity = conversion.group(2)
        inline_factor = conversion.group(3)
        if inline_factor is not None:
            factor = float(inline_factor)
        else:
            measure = re.search(
                rf"#{re.escape(entity)}\s*=\s*LENGTH_MEASURE_WITH_UNIT\s*\(\s*"
                r"(?:LENGTH_MEASURE\s*\(\s*)?([0-9.Ee+-]+)",
                upper,
            )
            if measure is None:
                measure = re.search(
                    r"LENGTH_MEASURE_WITH_UNIT\s*\(\s*(?:LENGTH_MEASURE\s*\(\s*)?([0-9.Ee+-]+)",
                    upper,
                )
            if measure is None:
                return None
            base_entity_match = re.search(
                rf"#{re.escape(entity)}\s*=\s*LENGTH_MEASURE_WITH_UNIT\s*\([^)]*#(\d+)",
                upper,
            )
            base_entity = base_entity_match.group(1) if base_entity_match else None
            factor = float(measure.group(1)) * _base_unit_mm(upper, base_entity)
        name = {
            "inch": "inch",
            "in": "inch",
            "foot": "foot",
            "ft": "foot",
            "mil": "mil",
        }.get(raw_name)
        if name is None:
            # An unknown conversion name: preserve the raw name and its mm-per-unit
            # factor from the STEP file's measure.
            return raw_name, factor
        return name, factor
    if re.search(r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)", upper):
        return "mm", UNIT_MM["mm"]
    if re.search(r"SI_UNIT\s*\(\s*\.CENTI\.\s*,\s*\.METRE\.\s*\)", upper):
        return "cm", UNIT_MM["cm"]
    if re.search(r"SI_UNIT\s*\(\s*\.MICRO\.\s*,\s*\.METRE\.\s*\)", upper):
        return "micron", UNIT_MM["micron"]
    plain_metre = r"SI_UNIT\s*\(\s*\$\s*,\s*\.METRE\.\s*\)"
    if re.search(plain_metre, upper):
        return "m", UNIT_MM["m"]
    if "LENGTH_UNIT" in upper and "METRE" in upper:
        return "m", UNIT_MM["m"]
    return None


def _iges_global_section(text: str) -> str:
    parts: list[str] = []
    for line in text.splitlines():
        if len(line) >= 73 and line[72].upper() == "G":
            content = line[:72]
            parts.append(content)
            if ";" in content:
                break
    if not parts:
        return ""
    section = "".join(parts)
    return section.split(";", 1)[0]


def _split_iges_fields(section: str) -> list[str]:
    """Split an IGES global section respecting Hollerith (``nH...``) strings."""
    fields: list[str] = []
    current: list[str] = []
    index = 0
    length = len(section)
    while index < length:
        char = section[index]
        if char == ",":
            fields.append("".join(current).strip())
            current = []
            index += 1
            continue
        if char.isdigit():
            end = index
            while end < length and section[end].isdigit():
                end += 1
            if end < length and section[end] in "Hh":
                count = int(section[index:end])
                start = end + 1
                fields.append(section[start : start + count])
                index = start + count
                if index < length and section[index] == ",":
                    index += 1
                continue
        current.append(char)
        index += 1
    if current or section.endswith(","):
        fields.append("".join(current).strip())
    return fields


def _from_iges_text(text: str) -> tuple[str, float] | None:
    section = _iges_global_section(text)
    if not section:
        return None
    fields = _split_iges_fields(section)
    if len(fields) < 15:
        return None
    flag_text = fields[13].strip()
    unit_name = fields[14].strip().upper()
    try:
        flag = int(float(flag_text))
    except ValueError:
        flag = -1
    if flag in _IGES_UNIT_FLAGS:
        return _IGES_UNIT_FLAGS[flag]
    for key, value in _IGES_UNIT_NAMES.items():
        if unit_name == key or unit_name.startswith(key + " "):
            return value
    return None


def read_step_units(path: str | Path) -> dict[str, object]:
    """Return ``{"name": ..., "mm_per_unit": ...}`` for a STEP or IGES file.

    Falls back to millimetres when a header cannot be parsed because OCCT's
    XCAF document length unit is metres in either case.
    """
    file_path = Path(path)
    try:
        with file_path.open("rb") as handle:
            data = handle.read()
    except OSError:
        return {"name": "unknown", "mm_per_unit": UNIT_MM["mm"], "source_text": ""}
    text = data.decode("latin-1", errors="ignore")
    if file_path.suffix.lower() in {".igs", ".iges"} or _iges_global_section(text):
        found = _from_iges_text(text)
    else:
        found = _from_text(text)
    if found is None:
        return {"name": "unknown", "mm_per_unit": UNIT_MM["mm"], "source_text": ""}
    name, mm_per_unit = found
    return {"name": name, "mm_per_unit": float(mm_per_unit), "source_text": name}

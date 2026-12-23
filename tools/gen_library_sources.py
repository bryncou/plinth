#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Write ``addon/plinth/assets/LIBRARY_SOURCES.md``: who made each Library item, and its licence.

Usage:
    python tools/gen_library_sources.py            # write the file
    python tools/gen_library_sources.py --check    # exit non-zero if it is out of date
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import library_content as content  # noqa: E402

OUTPUT = Path(__file__).resolve().parents[1] / "addon/plinth/assets/LIBRARY_SOURCES.md"

INTRO = """\
<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: CC0-1.0 -->

# Where the Library's content comes from

Written by `tools/gen_library_sources.py` from `tools/library_content.py`. Do not edit it here.

Everything listed is CC0: use it for anything, no credit needed. The finishes on the models are
Plinth's own, from the Materials section. Nothing comes from another renderer's library.
"""


def _section(title: str, items: Sequence[content.Item]) -> str:
    lines = [f"\n## {title} ({len(items)})\n", "| Name | Folder | Source | Author | Licence |"]
    lines.append("|---|---|---|---|---|")
    lines += [
        f"| {item.name} | {item.family} | {item.source} | {item.author} | {item.licence} |"
        for item in items
    ]
    return "\n".join(lines) + "\n"


def text() -> str:
    return INTRO + "".join(
        _section(title, items)
        for title, items in (
            ("Environments", content.ENVIRONMENTS),
            ("Backplates", content.BACKPLATES),
            ("Models", content.MODELS),
            ("Colours", content.COLOURS),
        )
    )


def main() -> int:
    if "--check" not in sys.argv:
        OUTPUT.write_text(text(), encoding="utf-8")
        return 0
    if OUTPUT.is_file() and OUTPUT.read_text(encoding="utf-8") == text():
        return 0
    print(f"{OUTPUT} is out of date. Run: python tools/gen_library_sources.py", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

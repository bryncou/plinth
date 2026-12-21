# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Hook for licensed colour books (Pantone/RAL) — interface only (Stage 03).

Pantone and RAL books are **out of scope** for Stage 03: their data is licensed and cannot
be bundled. This module defines the interface a later, licensed data pack plugs into, so
the Inspector and the Finish metadata (``plinth_codes``) can already carry colour codes.

A colour book is a read-only catalogue of entries:

    {
        "book": "ral",              # short book id used in plinth_codes ("ral:9016")
        "name": "RAL Classic",      # display name
        "license": "licensed",      # never "CC0" for Pantone/RAL
        "entries": [
            {"code": "9016", "name": "Traffic White", "hex": "#F1F0EA"},
            ...
        ],
    }

No book is registered by default, so the UI shows no book picker and the lookup helpers
return empty results. Registering a book never changes any Blender data; a chosen code is
stored as optional ``plinth_codes`` metadata on the Finish.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ColourBookEntry:
    """One colour in a book: a stable code, a display name and an sRGB hex value."""

    code: str
    name: str
    hex: str


@dataclass(frozen=True)
class ColourBook:
    """A named collection of colour entries supplied by a licensed data pack."""

    book: str
    name: str
    license: str
    entries: tuple[ColourBookEntry, ...] = field(default_factory=tuple)

    def code(self, entry: ColourBookEntry) -> str:
        return format_code(self.book, entry.code)


_BOOKS: dict[str, ColourBook] = {}


def format_code(book: str, code: str) -> str:
    """Return the canonical ``<book>:<code>`` form stored in ``plinth_codes``."""
    return f"{str(book).strip().lower()}:{str(code).strip()}"


def parse_code(value: str) -> tuple[str, str]:
    """Split ``<book>:<code>``; returns ``("", "")`` for anything else."""
    text = str(value or "")
    if ":" not in text:
        return ("", "")
    book, code = text.split(":", 1)
    return (book.strip().lower(), code.strip())


def register_book(book: ColourBook) -> None:
    """Register a colour book, replacing any earlier book with the same id."""
    if not book.book or not book.entries:
        raise ValueError("a colour book needs an id and at least one entry")
    _BOOKS[book.book.lower()] = book


def unregister_book(book_id: str) -> None:
    _BOOKS.pop(str(book_id).strip().lower(), None)


def clear_books() -> None:
    _BOOKS.clear()


def books() -> tuple[ColourBook, ...]:
    """Return every registered book in registration-independent (sorted) order."""
    return tuple(_BOOKS[key] for key in sorted(_BOOKS))


def has_books() -> bool:
    """Whether any licensed colour book is installed (False in the open distribution)."""
    return bool(_BOOKS)


def lookup(code: str) -> dict[str, Any] | None:
    """Return ``{book, code, name, hex}`` for a ``<book>:<code>`` string, else ``None``."""
    book_id, entry_code = parse_code(code)
    book = _BOOKS.get(book_id)
    if book is None:
        return None
    for entry in book.entries:
        if entry.code.lower() == entry_code.lower():
            return {
                "book": book.book,
                "code": entry.code,
                "name": entry.name,
                "hex": entry.hex,
            }
    return None


def search(book_id: str, text: str = "") -> tuple[ColourBookEntry, ...]:
    """Search one book by code or name substring (case-insensitive)."""
    book = _BOOKS.get(str(book_id).strip().lower())
    if book is None:
        return ()
    needle = str(text or "").strip().lower()
    if not needle:
        return book.entries
    return tuple(
        entry
        for entry in book.entries
        if needle in entry.code.lower() or needle in entry.name.lower()
    )

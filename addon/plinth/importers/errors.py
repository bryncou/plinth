# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Friendly, testable error presentation data for worker failures (Stage 02)."""

from __future__ import annotations

from typing import Any

MESSAGES = {
    "worker_not_installed": (
        "The CAD importer worker is not installed yet.",
        "Open Preferences > Add-ons > Plinth and click Install / Repair worker.",
    ),
    "consent_required": (
        "Installing the CAD importer worker needs permission.",
        "Allow the one-time download from PyPI, or place wheels in the extension wheels folder.",
    ),
    "python_missing": (
        "Python 3.12 is required for the CAD importer worker.",
        "Install CPython 3.12 and retry from Preferences > Add-ons > Plinth.",
    ),
    "import_failed": (
        "Plinth could not read this CAD file.",
        "Check that the file is a valid STEP or IGES model and try again.",
    ),
    "not_found": (
        "The CAD file could not be found.",
        "Check the path and try importing again.",
    ),
    "bad_request": (
        "The CAD import request was not valid.",
        "Check the import settings and try again.",
    ),
    "worker_crashed": (
        "The CAD importer worker stopped unexpectedly.",
        "The CAD kernel crashed or was killed; Blender is unaffected. "
        "Try a simpler file or lower quality.",
    ),
    "out_of_memory": (
        "The CAD import ran out of memory.",
        "Raise the worker memory limit in Plinth preferences or import at a lower quality.",
    ),
    "timeout": (
        "The CAD import took too long and was stopped.",
        "Try a lower quality or increase the timeout if the model is very large.",
    ),
    "worker_start_failed": (
        "The CAD importer worker could not be started.",
        "Repair the worker in Plinth preferences.",
    ),
    "bad_response": (
        "The CAD importer worker returned an invalid response.",
        "Repair the worker in Plinth preferences and try again.",
    ),
}


def error_code(exc: BaseException) -> str:
    return str(getattr(exc, "code", "") or "worker_error")


def error_details_text(exc: BaseException) -> str:
    method = getattr(exc, "details_text", None)
    if callable(method):
        try:
            return str(method())
        except Exception:  # noqa: BLE001
            pass
    code = error_code(exc)
    return f"code: {code}\nmessage: {exc}"


def friendly_error(exc: BaseException) -> dict[str, Any]:
    """Build title/message/button/details data for the friendly error popup."""
    code = error_code(exc)
    title, hint = MESSAGES.get(
        code, ("The CAD import failed.", "See the details below and try again.")
    )
    response = getattr(exc, "response", None) or {}
    server_message = ""
    if isinstance(response, dict):
        error = response.get("error") or {}
        if isinstance(error, dict):
            server_message = str(error.get("message") or "")
    message = f"{title}\n{hint}"
    if server_message and code not in {"import_failed"}:
        message += f"\n\n{server_message}"
    elif server_message and len(server_message) < 240:
        message += f"\n\n{server_message}"
    return {
        "title": title,
        "message": message,
        "code": code,
        "hint": hint,
        "details": error_details_text(exc),
        "copy_button": "Copy details",
        "close_button": "Close",
    }

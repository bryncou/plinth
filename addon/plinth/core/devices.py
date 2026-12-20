# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python Cycles GPU backend selection order (Stage 01c fix-up)."""

from __future__ import annotations

# Preferred order: Apple Metal first, then NVIDIA OptiX/CUDA, AMD HIP and Intel oneAPI.
BACKEND_ORDER: tuple[str, ...] = ("METAL", "OPTIX", "CUDA", "HIP", "ONEAPI")


def choose_backend(available: dict[str, int]) -> str | None:
    """Return the first backend in preference order with at least one device.

    ``available`` maps backend names to non-CPU device counts. Returns ``None`` when no
    preferred backend has a device (``count > 0``).
    """
    if not available:
        return None
    for backend in BACKEND_ORDER:
        try:
            count = int(available.get(backend, 0) or 0)
        except (TypeError, ValueError):
            count = 0
        if count > 0:
            return backend
    return None

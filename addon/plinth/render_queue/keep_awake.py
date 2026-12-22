# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep the computer awake while the render queue runs.

This is a favour, not a need: where the system offers no way to do it, the queue simply runs
without it. Every way used here ends by itself when Blender quits or crashes.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from typing import Any

from ..importers import process_limit

_ES_SYSTEM_REQUIRED = 0x00000001
_ES_CONTINUOUS = 0x80000000

_active = False
_helper: subprocess.Popen[bytes] | None = None


def helper_command(platform: str, blender_pid: int) -> list[str]:
    """The program that keeps this kind of computer awake; empty when none is needed."""
    if platform == "darwin":
        return ["caffeinate", "-i", "-w", str(blender_pid)]
    if platform.startswith("linux"):
        # ``cat`` waits on a pipe from Blender, so it ends together with Blender.
        return [
            "systemd-inhibit",
            "--what=idle:sleep",
            "--who=Plinth",
            "--why=Rendering images",
            "cat",
        ]
    return []


def _set_windows_state(state: int) -> None:
    windll: Any = getattr(ctypes, "WinDLL", None)
    if windll is not None:
        set_state = windll("kernel32").SetThreadExecutionState
        set_state.argtypes = [ctypes.c_uint]
        set_state(state)


def start() -> None:
    """Keep the computer awake until :func:`stop`. Does nothing when it is already kept awake."""
    global _active, _helper
    if _active:
        return
    # Set first: a system that refuses is asked once for each run, not twice a second.
    _active = True
    if os.name == "nt":
        _set_windows_state(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)
        return
    command = helper_command(sys.platform, os.getpid())
    if not command:
        return
    try:
        _helper = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        _helper = None  # Not installed here.


def stop() -> None:
    """Let the computer sleep again. Does nothing when it was not kept awake."""
    global _active, _helper
    if not _active:
        return
    _active = False
    if os.name == "nt":
        _set_windows_state(_ES_CONTINUOUS)
    helper, _helper = _helper, None
    if helper is not None:
        process_limit.kill_process_tree(helper)
        if helper.stdin is not None:
            helper.stdin.close()

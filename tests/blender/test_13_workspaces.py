# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b: task workspaces, workspace dropdown and toolbar strip (criterion 7)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from bl_helpers import blender_binary, extension_module, scripts_dir


def _run(
    script: str, *args: str, factory_startup: bool = True, timeout: float = 240.0
) -> subprocess.CompletedProcess[str]:
    command = [blender_binary(), "-b"]
    if factory_startup:
        command.append("--factory-startup")
    command += [
        "--python-exit-code",
        "1",
        "--python",
        str(scripts_dir() / script),
        "--",
        extension_module(),
        *args,
    ]
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def test_workspaces_dropdown_toolbar_and_restart() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="plinth-workspaces-test-"))
    try:
        blend_path = str(tmp_dir / "plinth_workspaces.blend")
        result = _run("probe_workspaces.py", blend_path)
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert result.returncode == 0, f"workspaces probe exited {result.returncode}\n{output}"
        assert "WORKSPACES_PROBE_OK" in output, output
        assert "Traceback" not in output, output
        assert Path(blend_path).is_file(), "workspaces probe did not save the project file"
        # A fresh Blender process loads the saved user preferences (toolbar ticks) and the
        # saved project file (the custom layout workspace).
        restart = _run("probe_workspaces_restart.py", blend_path, factory_startup=False)
        restart_output = (restart.stdout or "") + "\n" + (restart.stderr or "")
        assert restart.returncode == 0, (
            f"restart probe exited {restart.returncode}\n{restart_output}"
        )
        assert "WORKSPACES_RESTART_OK" in restart_output, restart_output
        assert "Traceback" not in restart_output, restart_output
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

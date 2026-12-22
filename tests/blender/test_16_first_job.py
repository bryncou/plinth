# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""A first real job in the Studio: import, finish repeated parts, mix lights, grade, leave."""

from __future__ import annotations

from bl_helpers import extension_module, repo_root, run_blender_script, scripts_dir


def test_first_job_keeps_every_step_the_user_made() -> None:
    script = scripts_dir() / "probe_first_job.py"
    result = run_blender_script(script, extension_module(), str(repo_root()), timeout=240)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"first job probe exited {result.returncode}\n{output}"
    for marker in (
        "FIRST_JOB_IMPORT_OK",
        "FIRST_JOB_REPEATED_PARTS_OK",
        "FIRST_JOB_LIGHTMIX_OK",
        "FIRST_JOB_IMAGE_TAB_OK",
        "FIRST_JOB_CAMERA_OK",
        "FIRST_JOB_GROUND_LOCK_OK",
        "FIRST_JOB_PRESET_DROP_OK",
        "FIRST_JOB_PLACE_HIGHLIGHT_OK",
        "FIRST_JOB_HIDDEN_PARTS_OK",
        "FIRST_JOB_SHORTCUTS_OK",
        "FIRST_JOB_LEAVE_STUDIO_OK",
        "FIRST_JOB_SAVE_OK",
        "FIRST_JOB_PRESET_UNDO_OK",
        "FIRST_JOB_SUBSCRIPTIONS_OK",
    ):
        assert marker in output, output
    assert "Traceback" not in output, output

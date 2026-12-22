# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender version pin, extension installed from the repo, registration lifecycle."""

from __future__ import annotations

import importlib
import os
import re
from pathlib import Path

from bl_helpers import extension_module, repo_root, run_blender_script, scripts_dir


def test_blender_version_matches_tools_pin() -> None:
    import bpy

    pinned = (repo_root() / "tools" / "BLENDER_VERSION").read_text(encoding="utf-8").strip()
    assert pinned == "5.2.6"
    assert bpy.app.version_string.split()[0] == pinned, (
        f"Blender {bpy.app.version_string} does not match tools/BLENDER_VERSION {pinned}"
    )
    assert tuple(bpy.app.version[:2]) >= (5, 2)


def test_extension_is_installed_in_temporary_user_folder() -> None:
    module_name = extension_module()
    module = importlib.import_module(module_name)
    module_file = Path(module.__file__).resolve()
    parts = module_file.parts
    assert "extensions" in parts and "user_default" in parts and "plinth" in parts
    temp_resources = os.environ.get("BLENDER_USER_RESOURCES")
    assert temp_resources, "harness must set BLENDER_USER_RESOURCES to a temporary folder"
    assert str(module_file).startswith(str(Path(temp_resources).resolve()))
    # The installed package includes the app template shipped inside the extension.
    assert (module_file.parent / "app_template" / "plinth_studio" / "startup.blend").is_file()


def test_extension_registers_operator_and_panel() -> None:
    import bpy

    module_name = extension_module()
    assert module_name in bpy.context.preferences.addons
    assert hasattr(bpy.types, "PLINTH_OT_hello")
    assert hasattr(bpy.ops.plinth, "hello")
    # Stage 01b removed the placeholder "Plinth" N-panel tab.
    assert not hasattr(bpy.types, "PLINTH_PT_hello")


def test_register_and_unregister_are_idempotent() -> None:
    import bpy

    module = importlib.import_module(extension_module())
    assert hasattr(bpy.types, "PLINTH_OT_hello")
    assert hasattr(bpy.ops.plinth, "hello")

    module.register()
    module.register()
    assert hasattr(bpy.types, "PLINTH_OT_hello") and hasattr(bpy.ops.plinth, "hello")

    module.unregister()
    module.unregister()
    assert not hasattr(bpy.types, "PLINTH_OT_hello")

    # Restore the enabled state for the remaining tests in this process.
    module.register()
    assert hasattr(bpy.types, "PLINTH_OT_hello") and hasattr(bpy.ops.plinth, "hello")
    assert extension_module() in bpy.context.preferences.addons


def test_enable_disable_enable_has_no_console_errors_or_warnings() -> None:
    script = scripts_dir() / "enable_cycle.py"
    result = run_blender_script(script, extension_module(), timeout=120)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"enable cycle exited {result.returncode}\n{output}"
    assert "CYCLE_OK" in output, output
    for phase in ("enable-1", "disable", "enable-2"):
        assert f"PHASE {phase} ['FINISHED']" in output, f"missing phase {phase}\n{output}"
    forbidden = re.search(
        r"(?im)^\s*(error|warning)\b|traceback|runtimeerror|add-on not loaded|failed to register",
        output,
    )
    assert forbidden is None, f"console contained errors/warnings:\n{output}"

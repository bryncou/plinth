# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build tooling, Makefile, CI matrix and importer service skeleton."""

from __future__ import annotations

from helpers import EXTENSION_DIR, IMPORTER_ROOT, REPO_ROOT, load_toml, load_tool

package_extension = load_tool("plinth_package_extension", "package_extension.py")
make_startup = load_tool("plinth_make_startup", "make_startup.py")


def test_makefile_has_required_targets_and_commands() -> None:
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    for target in (
        "test-unit:",
        "test-blender:",
        "test:",
        "lint:",
        "reuse:",
        "notices:",
        "notices-check:",
        "startup:",
        "package:",
        "clean:",
    ):
        assert target in makefile, f"Makefile missing target {target}"
    assert "pytest tests/unit" in makefile
    assert "-b --factory-startup --python tests/blender/run.py" in makefile
    assert "ruff check addon importer_service" in makefile
    assert "mypy addon importer_service" in makefile
    assert "reuse lint" in makefile
    assert "gen_notices.py --check" in makefile


def test_ci_workflow_matrix_cache_and_commands() -> None:
    workflows = REPO_ROOT / ".github" / "workflows"
    ci = (workflows / "ci.yml").read_text(encoding="utf-8")
    mac = (workflows / "mac.yml").read_text(encoding="utf-8")
    shared = "uses: ./.github/workflows/tests.yml"
    assert "os: [ubuntu-latest, windows-latest]" in ci and shared in ci
    # macOS has its own workflow, so a missing GitHub Mac cannot fail pull requests.
    assert "os: macos-15" in mac and shared in mac
    for trigger in ("branches: [main]", "schedule:", "workflow_dispatch:"):
        assert trigger in mac, f"mac.yml missing {trigger!r}"
    workflow = (workflows / "tests.yml").read_text(encoding="utf-8")
    for needle in (
        "actions/cache",
        "~/.cache/plinth/blender",
        "make lint",
        "make test",
        "reuse lint",
        "CPU rendering only",
        "tools/BLENDER_VERSION",
        "importer_service/requirements.lock",
        "--require-hashes",
        "PLINTH_WORKER_PYTHON",
        "PLINTH_REQUIRE_OCP",
    ):
        assert needle in workflow, f"tests.yml missing {needle!r}"
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "PLINTH_WORKER_PYTHON" in makefile
    assert '"$(UNIT_PYTHON)" -m pytest tests/unit' in makefile


def test_importer_service_skeleton() -> None:
    service = load_toml(IMPORTER_ROOT / "pyproject.toml")["project"]
    assert service["name"] == "plinth-importer"
    assert service["license"] == "GPL-3.0-or-later"
    assert service["requires-python"] == ">=3.11"
    readme = (IMPORTER_ROOT / "README.md").read_text(encoding="utf-8")
    assert "Stage 02" in readme
    assert "OCCT" in readme and "LGPL" in readme

    import plinth_importer

    assert "out of process" in (plinth_importer.__doc__ or "").lower()
    assert not hasattr(plinth_importer, "bpy")


def test_package_extension_tool() -> None:
    assert package_extension.package_name() == "plinth-0.0.1"
    assert package_extension.find_blender("/custom/blender") == "/custom/blender"
    source = (REPO_ROOT / "tools" / "package_extension.py").read_text(encoding="utf-8")
    assert "extension" in source and "validate" in source


def test_make_startup_tool_defaults_and_args() -> None:
    assert make_startup.TEMPLATE_NAME == "Studio"
    assert make_startup.ADDON_TEMPLATE_DIR.name == "plinth_studio"
    assert make_startup.MIRROR_TEMPLATE_DIR.name == "plinth_studio"
    assert make_startup.ADDON_TEMPLATE_DIR != make_startup.MIRROR_TEMPLATE_DIR
    assert make_startup.script_args(["--output", "x.blend"]) == ["--output", "x.blend"]
    source = (REPO_ROOT / "tools" / "make_startup.py").read_text(encoding="utf-8")
    assert "startup_seed.blend" in source
    assert "open_mainfile" in source
    assert "show_fullscreen" in source
    assert "save_version = 0" in source
    assert "apply_studio_defaults" in source
    assert "SAMPLE_BODY_SIZE" in source
    assert "bpy.ops.screen.area_split" in source
    assert "screen.screen_full_area" not in source
    assert "bpy.ops.screen.area_close" not in source
    assert "bpy.ops.screen.area_join" not in source
    assert "apply_studio_defaults" in source
    assert make_startup.SEED_FILE.is_file()
    assert (make_startup.ADDON_TEMPLATE_DIR / "VERSION").is_file()


def test_studio_shell_tests_are_wired() -> None:
    studio_ops = (EXTENSION_DIR / "ui" / "studio_ops.py").read_text(encoding="utf-8")
    for op in (
        "plinth.open_studio",
        "plinth.open_in_blender",
        "plinth.back_to_studio",
        "plinth.studio_defaults",
        "plinth.show_warnings",
        "plinth.select",
        "plinth.move",
        "plinth.studio_locked",
        "plinth.place_highlight",
        "plinth.frame_all",
        "plinth.frame_selected",
        "plinth.zoom_in",
        "plinth.zoom_out",
    ):
        assert op in studio_ops, f"studio_ops.py missing {op}"
    shell = (EXTENSION_DIR / "ui" / "studio_shell.py").read_text(encoding="utf-8")
    assert "from bl_app_override.helpers import AppOverrideState" in shell
    assert "class_filter" in shell
    # Step D: Blender's own navigation gizmo, not Plinth's painted buttons.
    assert "GIZMO_GT_button_2d" not in shell
    draw = (EXTENSION_DIR / "ui" / "studio_draw.py").read_text(encoding="utf-8")
    assert "blf" not in draw and "gpu" not in draw
    assert not (EXTENSION_DIR / "ui" / "theme.py").exists()
    assert not (EXTENSION_DIR / "ui" / "library_panel.py").exists()

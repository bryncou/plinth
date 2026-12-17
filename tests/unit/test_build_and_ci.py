# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build tooling, Makefile, CI matrix and importer service skeleton."""

from __future__ import annotations

from helpers import IMPORTER_ROOT, REPO_ROOT, load_toml, load_tool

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
    workflow = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for needle in (
        "ubuntu-latest",
        "windows-latest",
        "macos-15",
        "actions/cache",
        "~/.cache/plinth/blender",
        "make lint",
        "make test",
        "reuse lint",
        "CPU rendering only",
        "tools/BLENDER_VERSION",
    ):
        assert needle in workflow, f"ci.yml missing {needle!r}"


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
    assert make_startup.TEMPLATE_NAME == "Plinth"
    assert make_startup.ADDON_TEMPLATE_DIR.name == "plinth_studio"
    assert make_startup.MIRROR_TEMPLATE_DIR.name == "plinth_studio"
    assert make_startup.ADDON_TEMPLATE_DIR != make_startup.MIRROR_TEMPLATE_DIR
    assert make_startup.script_args(["--output", "x.blend"]) == ["--output", "x.blend"]
    source = (REPO_ROOT / "tools" / "make_startup.py").read_text(encoding="utf-8")
    assert "startup_seed.blend" in source
    assert "open_mainfile" in source
    assert "show_fullscreen" in source
    assert "save_version = 0" in source
    assert "MILLIMETERS" in source
    assert "CYCLES" in source
    assert make_startup.SEED_FILE.is_file()

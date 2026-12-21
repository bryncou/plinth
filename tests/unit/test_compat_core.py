# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python file-compatibility rules: schema migrations, drivers, labels, paths."""

from __future__ import annotations

from helpers import REPO_ROOT


def test_migrations_classify_and_upgrade() -> None:
    from plinth.core import migrations

    assert migrations.CURRENT_SCHEMA_VERSION == 2
    assert migrations.STAGE05C_SCHEMA_VERSION == 2
    assert migrations.classify_schema(0, has_metadata=False) == migrations.SCHEMA_NONE
    assert migrations.classify_schema(0, has_metadata=True) == migrations.SCHEMA_OLDER
    assert migrations.classify_schema(1, has_metadata=True) == migrations.SCHEMA_OLDER
    assert migrations.classify_schema(2, has_metadata=True) == migrations.SCHEMA_CURRENT
    newer = migrations.CURRENT_SCHEMA_VERSION + 1
    assert migrations.classify_schema(newer, has_metadata=True) == migrations.SCHEMA_NEWER
    assert migrations.is_read_only(newer)
    assert not migrations.is_read_only(migrations.CURRENT_SCHEMA_VERSION)
    assert migrations.needs_migration(0)
    assert migrations.needs_migration(1)
    assert not migrations.needs_migration(2)
    migrated = migrations.migrate_metadata({"schema_version": 0, "plinth_keep": "yes"})
    assert migrated["schema_version"] == migrations.CURRENT_SCHEMA_VERSION
    assert migrated["plinth_keep"] == "yes"
    # Stage 05c metadata step: version 1 -> 2 keeps unknown keys.
    stage05 = migrations.migrate_metadata({"schema_version": 1, "plinth_keep": "yes"})
    assert stage05["schema_version"] == 2
    assert stage05["plinth_keep"] == "yes"
    assert migrations.migrate_metadata(None)["schema_version"] == migrations.CURRENT_SCHEMA_VERSION


def test_python_driver_and_path_helpers() -> None:
    from plinth.core import compat

    assert not compat.is_python_driver("SCRIPTED", "sin(frame)*0.1", True)
    assert compat.is_python_driver("SCRIPTED", 'len("ab")', False)
    assert compat.is_python_driver("SCRIPTED", "x * 2", False)
    assert compat.is_python_driver("AVERAGE", "#expr", True)
    assert not compat.is_python_driver("AVERAGE", "var", False)
    assert not compat.is_python_driver("SUM", "", False)
    assert compat.warning_button_label(1) == "⚠ 1 file warning"
    assert compat.warning_button_label(2) == "⚠ 2 file warnings"
    assert compat.warning_button_label(0) == ""
    assert "flagged, not removed" in compat.python_driver_warning(
        [{"id": "Cube", "data_path": "location", "expression": 'len("ab")'}]
    )
    assert compat.is_relative_blend_path("//labels/a.png")
    assert compat.is_relative_blend_path("labels/a.png")
    assert not compat.is_relative_blend_path("/tmp/a.png")
    assert not compat.is_relative_blend_path("C:/tmp/a.png")
    assert compat.missing_external_paths([("a.png", False), ("b.png", True), ("a.png", False)]) == [
        "a.png"
    ]
    assert compat.finish_display_label(is_plinth_finish=False) == "Custom finish → Open graph"
    assert compat.finish_display_label(is_plinth_finish=True, finish_name="Brushed") == "Brushed"


def test_file_compatibility_docs_and_fixture_exist() -> None:
    docs = REPO_ROOT / "docs"
    brief = (docs / "BRIEF.md").read_text(encoding="utf-8")
    conventions = (docs / "CONVENTIONS.md").read_text(encoding="utf-8")
    user_doc = (docs / "FILE_COMPATIBILITY.md").read_text(encoding="utf-8")
    rule = "A Plinth project is a plain .blend file."
    assert rule in brief and "File compatibility (principle 8)" in brief
    assert rule in conventions and "## 12. File compatibility (hard rule)" in conventions
    assert "Layout" in user_doc and "Open .blend…" in user_doc
    assert "Save as package" in user_doc and "Switch to Cycles" in user_doc
    never_rewrite = (
        "Plinth never deletes or rewrites your data on save. "
        "Python drivers are flagged, not removed."
    )
    assert never_rewrite in conventions and never_rewrite in user_doc
    poll_rule = (
        "Every operator that writes Plinth metadata must check "
        "`scene.plinth.read_only` in `poll()`"
    )
    assert poll_rule in conventions
    assert "say why it is disabled" in conventions
    assert "cycles.device" in user_doc and "GPU" in user_doc
    assert (REPO_ROOT / "tests" / "compat" / "fixtures" / "stock_scene.blend").is_file()
    assert (REPO_ROOT / "tests" / "compat" / "harness.py").is_file()
    assert (REPO_ROOT / "addon" / "plinth" / "assets" / "factory_layout.blend").is_file()


def test_device_backend_choice_order() -> None:
    from plinth.core import devices

    assert devices.choose_backend({"METAL": 1}) == "METAL"
    assert devices.choose_backend({"CUDA": 1, "OPTIX": 1}) == "OPTIX"
    assert devices.choose_backend({"CUDA": 0, "HIP": 1}) == "HIP"
    assert devices.choose_backend({}) is None
    assert devices.choose_backend({"CUDA": 0}) is None
    assert devices.choose_backend({"ONEAPI": 2, "METAL": 0}) == "ONEAPI"

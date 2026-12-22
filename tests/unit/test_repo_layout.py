# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The repository tree matches the Stage 00 specification (section 1)."""

from __future__ import annotations

from helpers import ADDON_TEMPLATE_DIR, EXTENSION_DIR, MIRROR_TEMPLATE_DIR, REPO_ROOT

REQUIRED_DIRS = [
    "addon/plinth",
    "addon/plinth/core",
    "addon/plinth/ui",
    "addon/plinth/importers",
    "addon/plinth/assets",
    "addon/plinth/_vendor",
    "addon/plinth/assets/third_party",
    "addon/plinth/app_template/plinth_studio",
    "app_template/plinth_studio",
    "importer_service",
    "tests/unit",
    "tests/blender",
    "tests/compat",
    "tests/compat/fixtures",
    "tests/compat/scripts",
    "tests/data",
    "tools",
    "docs",
    "handback",
    ".github/workflows",
    "LICENSES",
]

REQUIRED_FILES = [
    "addon/plinth/blender_manifest.toml",
    "addon/plinth/__init__.py",
    "addon/plinth/core/__init__.py",
    "addon/plinth/core/units.py",
    "addon/plinth/core/migrations.py",
    "addon/plinth/core/compat.py",
    "addon/plinth/ui/__init__.py",
    "addon/plinth/ui/file_compat.py",
    "addon/plinth/ui/file_ops.py",
    "addon/plinth/ui/plinth_props.py",
    "addon/plinth/assets/factory_layout.blend",
    "addon/plinth/importers/__init__.py",
    "addon/plinth/assets/LICENSES.md",
    "addon/plinth/assets/third_party/README.md",
    "addon/plinth/_vendor/README.md",
    "addon/plinth/app_template/plinth_studio/__init__.py",
    "addon/plinth/app_template/plinth_studio/startup.blend",
    "app_template/plinth_studio/__init__.py",
    "app_template/plinth_studio/startup.blend",
    "importer_service/pyproject.toml",
    "importer_service/plinth_importer/__init__.py",
    "tests/blender/run.py",
    "tests/blender/suite.py",
    "tests/compat/harness.py",
    "tests/compat/make_stock_scene.py",
    "tests/compat/fixtures/stock_scene.blend",
    "tools/fetch_blender.py",
    "tools/make_startup.py",
    "tools/package_extension.py",
    "tools/gen_notices.py",
    "tools/BLENDER_VERSION",
    "tools/blender-5.2.6.sha256",
    "docs/BRIEF.md",
    "docs/CONVENTIONS.md",
    "docs/ARCHITECTURE.md",
    "docs/REUSE.md",
    "docs/FILE_COMPATIBILITY.md",
    "docs/HANDBACK_TEMPLATE.md",
    "handback/STAGE-00.md",
    "LICENSE",
    "LICENSES/GPL-3.0-or-later.txt",
    "LICENSES/CC0-1.0.txt",
    "REUSE.toml",
    "THIRD_PARTY_NOTICES.md",
    "Makefile",
    "pyproject.toml",
    "README.md",
    "requirements-dev.txt",
    ".github/workflows/ci.yml",
    ".github/workflows/mac.yml",
    ".github/workflows/tests.yml",
    ".gitignore",
]


def test_required_directories_exist() -> None:
    missing = [rel for rel in REQUIRED_DIRS if not (REPO_ROOT / rel).is_dir()]
    assert missing == []


def test_required_files_exist() -> None:
    missing = [rel for rel in REQUIRED_FILES if not (REPO_ROOT / rel).is_file()]
    assert missing == []


def test_template_mirror_is_in_sync() -> None:
    assert not (REPO_ROOT / "app_template").is_symlink()
    assert not (REPO_ROOT / "app_template" / "plinth_studio").is_symlink()
    for name in ("__init__.py", "startup.blend", "VERSION"):
        canonical = (ADDON_TEMPLATE_DIR / name).read_bytes()
        mirror = (MIRROR_TEMPLATE_DIR / name).read_bytes()
        assert canonical == mirror, f"app_template/plinth_studio/{name} is out of sync"
    assert (EXTENSION_DIR / "app_template" / "plinth_studio" / "__init__.py").exists()
    assert (ADDON_TEMPLATE_DIR / "VERSION").read_text(encoding="utf-8").strip() == "1.0.6"


def test_generated_blend_is_not_hand_edited_text() -> None:
    data = (ADDON_TEMPLATE_DIR / "startup.blend").read_bytes()
    assert len(data) > 1000
    assert not data.startswith(b"#")
    # Blender files are compressed or start with the BLENDER magic header.
    magic = (b"BLENDER", b"\x28\xb5\x2f\xfd", b"\x1f\x8b")
    assert data.startswith(magic) or b"BLENDER" in data[:64]


def test_no_stray_backup_blend_files() -> None:
    backups = list(REPO_ROOT.rglob("*.blend1"))
    assert backups == []

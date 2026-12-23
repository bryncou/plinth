# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Licence files, manifest match and REUSE compliance (Stage 00 sections 7 and 8)."""

from __future__ import annotations

import subprocess
import sys

from helpers import REPO_ROOT, load_toml


def test_license_is_gpl3() -> None:
    text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007")
    assert "GNU GENERAL PUBLIC LICENSE" in text
    assert "TERMS AND CONDITIONS" in text
    assert "GNU General Public License" in text


def test_licenses_folder_has_required_spdx_texts() -> None:
    licenses = REPO_ROOT / "LICENSES"
    gpl = (licenses / "GPL-3.0-or-later.txt").read_text(encoding="utf-8")
    cc0 = (licenses / "CC0-1.0.txt").read_text(encoding="utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in gpl and "Version 3" in gpl
    assert "Creative Commons Legal Code" in cc0 and "CC0 1.0 Universal" in cc0


def test_manifest_licence_matches_license_and_pyprojects() -> None:
    manifest = load_toml(REPO_ROOT / "addon" / "plinth" / "blender_manifest.toml")
    assert manifest["license"] == ["SPDX:GPL-3.0-or-later"]
    root_pyproject = load_toml(REPO_ROOT / "pyproject.toml")
    assert root_pyproject["project"]["license"] == "GPL-3.0-or-later"
    service = load_toml(REPO_ROOT / "importer_service" / "pyproject.toml")
    assert service["project"]["license"] == "GPL-3.0-or-later"


def test_reuse_toml_annotates_verbatim_and_generated_files() -> None:
    data = load_toml(REPO_ROOT / "REUSE.toml")
    assert data["version"] == 1
    annotated: set[str] = set()
    for annotation in data["annotations"]:
        paths = annotation["path"]
        # Only the Library content that ends up in users' pictures is CC0.
        library = all(str(path).startswith("addon/plinth/assets/") for path in paths)
        allowed = ("CC0-1.0", "CC0-1.0 AND GPL-3.0-or-later") if library else ()
        assert annotation["SPDX-License-Identifier"] in ("GPL-3.0-or-later", *allowed)
        assert annotation["SPDX-FileCopyrightText"]
        annotated.update([paths] if isinstance(paths, str) else paths)
    for required in (
        "LICENSE",
        "docs/BRIEF.md",
        "docs/REUSE.md",
        "THIRD_PARTY_NOTICES.md",
        "addon/plinth/app_template/plinth_studio/startup.blend",
        "app_template/plinth_studio/startup.blend",
    ):
        assert required in annotated


def test_reuse_lint_passes() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "reuse", "lint"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"reuse lint failed:\n{result.stdout}\n{result.stderr}"

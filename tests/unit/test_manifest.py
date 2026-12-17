# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Extension manifest requirements (Stage 00 section 2)."""

from __future__ import annotations

import re

from helpers import EXTENSION_DIR, load_toml

MANIFEST_PATH = EXTENSION_DIR / "blender_manifest.toml"


def test_manifest_identity_and_version() -> None:
    manifest = load_toml(MANIFEST_PATH)
    assert manifest["schema_version"] == "1.0.0"
    assert manifest["id"] == "plinth"
    assert manifest["type"] == "add-on"
    assert manifest["name"] == "Plinth"
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert manifest["blender_version_min"] == "5.2.0"
    assert manifest["tagline"]
    assert manifest["maintainer"]
    assert manifest["tags"]


def test_manifest_licence_matches_gpl() -> None:
    manifest = load_toml(MANIFEST_PATH)
    assert manifest["license"] == ["SPDX:GPL-3.0-or-later"]
    assert manifest["copyright"]
    assert "GPL-3.0-or-later" in MANIFEST_PATH.read_text(encoding="utf-8")


def test_manifest_permissions_files_and_network() -> None:
    manifest = load_toml(MANIFEST_PATH)
    permissions = manifest["permissions"]
    assert "files" in permissions and permissions["files"].strip()
    assert "network" in permissions and permissions["network"].strip()
    text = MANIFEST_PATH.read_text(encoding="utf-8")
    # The network permission is declared now because Stage 11 needs it; that must be explained.
    assert re.search(r"#.*Stage 11", text)
    network_line = next(line for line in text.splitlines() if line.strip().startswith("network"))
    assert "LiveLinks" in network_line or "link server" in permissions["network"]


def test_manifest_excludes_cruft_from_package() -> None:
    manifest = load_toml(MANIFEST_PATH)
    patterns = manifest["build"]["paths_exclude_pattern"]
    assert "__pycache__/" in patterns
    assert "*.pyc" in patterns

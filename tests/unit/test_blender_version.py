# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender version pin and checksum assertions (Stage 00 section 7)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from helpers import EXTENSION_DIR, REPO_ROOT, load_toml, load_tool

fetch_blender = load_tool("plinth_fetch_blender", "fetch_blender.py")


def test_version_is_pinned_in_tools_file() -> None:
    version = (REPO_ROOT / "tools" / "BLENDER_VERSION").read_text(encoding="utf-8").strip()
    assert version == "5.2.6"
    assert re.fullmatch(r"5\.2\.\d+", version)
    assert fetch_blender.VERSION == version
    assert fetch_blender.SERIES == "5.2"


def test_version_satisfies_manifest_minimum() -> None:
    manifest = load_toml(EXTENSION_DIR / "blender_manifest.toml")
    pinned = tuple(int(part) for part in fetch_blender.VERSION.split("."))
    minimum = tuple(int(part) for part in manifest["blender_version_min"].split("."))
    assert pinned >= minimum
    assert pinned[:2] == minimum[:2]


def test_checksum_file_covers_all_platforms() -> None:
    sums = REPO_ROOT / "tools" / f"blender-{fetch_blender.VERSION}.sha256"
    lines = [line.split() for line in sums.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) >= 8
    files = {parts[1]: parts[0] for parts in lines}
    for expected in (
        "blender-5.2.6-macos-arm64.dmg",
        "blender-5.2.6-linux-x64.tar.xz",
        "blender-5.2.6-windows-x64.zip",
        "blender-5.2.6-windows-arm64.zip",
    ):
        assert expected in files
    for digest in files.values():
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert fetch_blender.expected_sha("blender-5.2.6-macos-arm64.dmg") == (
        "443a85db32d012141f7420a656f6eea6199a93e29fa32d306de087bb4b48abde"
    )


def test_expected_sha_rejects_unknown_file() -> None:
    with pytest.raises(SystemExit):
        fetch_blender.expected_sha("blender-5.2.6-does-not-exist.zip")


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("Darwin", "arm64", ("macos-arm64", ".dmg")),
        ("Windows", "AMD64", ("windows-x64", ".zip")),
        ("Windows", "ARM64", ("windows-arm64", ".zip")),
        ("Linux", "x86_64", ("linux-x64", ".tar.xz")),
    ],
)
def test_platform_tag(monkeypatch, system, machine, expected) -> None:
    monkeypatch.setattr(fetch_blender.platform, "system", lambda: system)
    monkeypatch.setattr(fetch_blender.platform, "machine", lambda: machine)
    assert fetch_blender.platform_tag() == expected


def test_platform_tag_rejects_unsupported(monkeypatch) -> None:
    monkeypatch.setattr(fetch_blender.platform, "system", lambda: "Linux")
    monkeypatch.setattr(fetch_blender.platform, "machine", lambda: "aarch64")
    with pytest.raises(SystemExit):
        fetch_blender.platform_tag()


def test_executable_detects_macos_app_layout(tmp_path: Path) -> None:
    root = tmp_path / "blender"
    exe = root / "Blender.app" / "Contents" / "MacOS" / "Blender"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    assert fetch_blender.executable(root) == exe


def test_fetch_script_uses_official_download_origin() -> None:
    source = (REPO_ROOT / "tools" / "fetch_blender.py").read_text(encoding="utf-8")
    assert "https://download.blender.org/release" in source
    assert "sha256" in source
    assert sys.version_info >= (3, 9)

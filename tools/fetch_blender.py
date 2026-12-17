#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Download, verify and cache the pinned official Blender build for this OS.

Usage: python tools/fetch_blender.py
Prints the path of the Blender executable as the last line of stdout, then exits 0.
The expected SHA-256 comes from tools/blender-<version>.sha256 (committed, copied
from download.blender.org), so a mirror or interrupted download cannot substitute
a different file. Set PLINTH_CACHE to move the cache (default ~/.cache/plinth).
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
VERSION = (TOOLS / "BLENDER_VERSION").read_text(encoding="utf-8").strip()
SERIES = ".".join(VERSION.split(".")[:2])
# download.blender.org first; official mirrors as fallback (it sometimes rejects
# automated clients). The pinned hash makes the source irrelevant.
BASES = [
    "https://download.blender.org/release",
    "https://mirrors.ocf.berkeley.edu/blender/release",
    "https://ftp.nluug.nl/pub/graphics/blender/release",
    "https://mirror.clarkson.edu/blender/release",
]
CACHE = Path(os.environ.get("PLINTH_CACHE", Path.home() / ".cache" / "plinth")) / "blender"


def platform_tag() -> tuple[str, str]:
    system, machine = platform.system(), platform.machine().lower()
    arm = machine in ("arm64", "aarch64")
    if system == "Darwin":
        if not arm:
            sys.exit("Blender 5.x ships macOS builds for Apple Silicon only")
        return "macos-arm64", ".dmg"
    if system == "Windows":
        return ("windows-arm64" if arm else "windows-x64"), ".zip"
    if system == "Linux" and not arm:
        return "linux-x64", ".tar.xz"
    sys.exit(f"No official Blender build for {system}/{machine}")


def expected_sha(filename: str) -> str:
    sums = TOOLS / f"blender-{VERSION}.sha256"
    if not sums.exists():
        sys.exit(f"Missing {sums}: copy blender-{VERSION}.sha256 from download.blender.org")
    for line in sums.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == filename:
            return parts[0].lower()
    sys.exit(f"{filename} not listed in {sums.name}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(filename: str, dest: Path, want: str) -> None:
    """Download to dest, resuming a .part file across attempts/mirrors, then verify."""
    part = dest.with_suffix(dest.suffix + ".part")
    errors: list[str] = []
    for base in BASES:
        for _attempt in range(3):
            offset = part.stat().st_size if part.exists() else 0
            url = f"{base}/Blender{SERIES}/{filename}"
            headers = {"User-Agent": "plinth-fetch-blender/1"}
            if offset:
                headers["Range"] = f"bytes={offset}-"
            try:
                note = f" (resuming at {offset} bytes)" if offset else ""
                print(f"Downloading {url}{note}", file=sys.stderr, flush=True)
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=120) as response:
                    append = bool(offset) and response.status == 206
                    with part.open("ab" if append else "wb") as out:
                        shutil.copyfileobj(response, out, 1 << 20)
            except (OSError, urllib.error.URLError) as exc:
                errors.append(f"{url}: {exc}")
                continue
            got = sha256(part)
            if got != want:
                errors.append(f"{url}: checksum mismatch {got}")
                part.unlink(missing_ok=True)
                continue
            part.replace(dest)
            return
    sys.exit("Could not download Blender:\n  " + "\n  ".join(errors))


def extract(archive: Path, out: Path) -> None:
    tmp = Path(tempfile.mkdtemp(dir=out.parent))
    try:
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as zip_file:
                zip_file.extractall(tmp)
        elif archive.name.endswith(".tar.xz"):
            with tarfile.open(archive) as tar:
                if hasattr(tarfile, "data_filter"):
                    tar.extractall(tmp, filter="data")
                else:  # pragma: no cover - Python < 3.12
                    tar.extractall(tmp)
        else:  # .dmg
            mount = tmp / "mnt"
            mount.mkdir()
            subprocess.run(
                [
                    "hdiutil",
                    "attach",
                    "-nobrowse",
                    "-readonly",
                    "-mountpoint",
                    str(mount),
                    str(archive),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            try:
                subprocess.run(
                    ["ditto", str(mount / "Blender.app"), str(tmp / "Blender.app")],
                    check=True,
                )
            finally:
                subprocess.run(
                    ["hdiutil", "detach", str(mount)], check=False, stdout=subprocess.DEVNULL
                )
            mount.rmdir()
        tmp.replace(out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def executable(root: Path) -> Path:
    if (root / "Blender.app").exists():
        return root / "Blender.app" / "Contents" / "MacOS" / "Blender"
    (inner,) = [path for path in root.iterdir() if path.is_dir()]
    return inner / ("blender.exe" if os.name == "nt" else "blender")


def main() -> None:
    tag, ext = platform_tag()
    filename = f"blender-{VERSION}-{tag}{ext}"
    root = CACHE / f"blender-{VERSION}-{tag}"
    if not root.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        archive = CACHE / filename
        want = expected_sha(filename)
        if not archive.exists() or sha256(archive) != want:
            download(filename, archive, want)
        extract(archive, root)
        archive.unlink()
    exe = executable(root)
    if not exe.exists():
        sys.exit(f"Blender executable not found at {exe}; delete {root} and retry")
    print(exe.as_posix())


if __name__ == "__main__":
    main()


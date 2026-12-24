# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Create and locate the private OCP worker virtual environment (Stage 02).

The add-on never imports OCCT into Blender. On first use it creates a real
CPython 3.12 or 3.13 venv under Blender's extension user directory and installs
the hash-locked ``requirements.lock`` from bundled wheels (offline) or PyPI
(after explicit consent). The worker is always launched from that venv; we
never fall back to Blender's bundled Python or a random ``python3`` because
they do not contain OCP.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

ProgressCallback = Callable[[dict[str, Any]], None]
ConsentCallback = Callable[[], bool]

# Blender 5.2 bundles CPython 3.13; 3.12 stays supported for older Blender builds.
SUPPORTED_PYTHONS = ((3, 12), (3, 13))
DEFAULT_LOCK_NAME = "requirements.lock"
READY_MARKER_NAME = ".plinth-worker-ready"
# Existing installs made before the marker existed are verified once per path,
# never on every preferences redraw.
_READY_CHECKS: dict[str, bool] = {}


def _clean_env() -> dict[str, str]:
    """Return a copy of the environment without Python path overrides.

    A PYTHONHOME/PYTHONPATH inherited from a launcher would point the new venv,
    pip or the check command at another interpreter's standard library.
    """
    env = os.environ.copy()
    for key in ("PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    return env


class BootstrapError(RuntimeError):
    """Raised when the private worker environment cannot be created or verified."""

    def __init__(self, message: str, *, code: str = "bootstrap_failed") -> None:
        super().__init__(message)
        self.code = code


class ConsentRequired(BootstrapError):
    """Raised when a network install needs the user's explicit consent."""

    def __init__(self, message: str = "Installing the Plinth worker needs network access") -> None:
        super().__init__(message, code="consent_required")


def _safe_extension_path_user(package: str) -> Path | None:
    try:
        import bpy

        result = bpy.utils.extension_path_user(package, create=True)
        return Path(str(result)) if result else None
    except Exception:  # noqa: BLE001
        return None


def extension_root() -> Path:
    """Return the installed extension directory (or the repo add-on directory)."""
    override = os.environ.get("PLINTH_EXTENSION_ROOT", "").strip()
    if override:
        return Path(override).expanduser()
    package = str(__package__ or "")
    candidates: list[str] = []
    if package:
        candidates.append(package)
        if package.endswith(".importers"):
            candidates.append(package[: -len(".importers")])
        candidates.append(package.rsplit(".", 1)[0])
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        path = _safe_extension_path_user(candidate)
        if path is not None and (path / "importers" / "bootstrap.py").is_file():
            return path
        if path is not None and path.parent.name in {"user_default", "user", "system"}:
            installed = path.parent / path.name
            if (installed / "importers" / "bootstrap.py").is_file():
                return installed
    here = Path(__file__).resolve()
    for parent in (here.parents[2], here.parents[1], here.parents[0]):
        is_addon_root = (parent / "importers" / "bootstrap.py").is_file()
        if is_addon_root or (parent / "requirements.lock").is_file():
            return parent
    return here.parents[1]


def worker_venv_dir(venv_dir: str | Path | None = None) -> Path:
    """Return the private worker venv directory (without creating it)."""
    if venv_dir is not None:
        return Path(venv_dir).expanduser().resolve()
    override = os.environ.get("PLINTH_WORKER_VENV", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    try:
        import bpy

        package = str(__package__ or "")
        candidates = [package]
        if package.endswith(".importers"):
            candidates.insert(0, package[: -len(".importers")])
        for candidate in candidates:
            if not candidate:
                continue
            try:
                path = Path(str(bpy.utils.extension_path_user(candidate, create=True)))
                if str(path):
                    return path / "worker-venv"
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return extension_root() / "worker-venv"


def worker_venv_python(venv_dir: str | Path | None = None) -> Path:
    """Return the Python executable inside the private worker venv."""
    root = worker_venv_dir(venv_dir)
    if os.name == "nt":
        return root / "Scripts" / "python.exe"
    return root / "bin" / "python"


def _venv_ready(target: Path, python: Path) -> bool:
    """Return whether the venv is fully installed (Python plus marker)."""
    if not python.is_file():
        return False
    marker = target / READY_MARKER_NAME
    if marker.is_file():
        return True
    key = str(target)
    if key in _READY_CHECKS:
        return _READY_CHECKS[key]
    try:
        _verify_worker(python, verify=True)
    except BootstrapError:
        ready = False
    else:
        ready = True
        try:
            marker.write_text("ok\n", encoding="utf-8")
        except OSError:
            pass
    _READY_CHECKS[key] = ready
    return ready


def worker_venv_exists(venv_dir: str | Path | None = None) -> bool:
    return _venv_ready(worker_venv_dir(venv_dir), worker_venv_python(venv_dir))


def requirements_lock_path() -> Path:
    """Locate the hash-locked worker requirements file."""
    override = os.environ.get("PLINTH_REQUIREMENTS_LOCK", "").strip()
    if override:
        return Path(override).expanduser()
    root = extension_root()
    candidates = [
        root / DEFAULT_LOCK_NAME,
        root / "wheels" / DEFAULT_LOCK_NAME,
        root.parent / "importer_service" / DEFAULT_LOCK_NAME,
        Path(__file__).resolve().parents[3] / "importer_service" / DEFAULT_LOCK_NAME,
        Path.cwd() / "importer_service" / DEFAULT_LOCK_NAME,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return root / DEFAULT_LOCK_NAME


def wheels_dir() -> Path:
    """Return the bundled wheels directory (may not exist)."""
    override = os.environ.get("PLINTH_WORKER_WHEELS", "").strip()
    if override:
        return Path(override).expanduser()
    return extension_root() / "wheels"


def _bundled_wheels(path: Path) -> list[Path]:
    try:
        if not path.is_dir():
            return []
        return sorted(item for item in path.glob("*.whl") if item.is_file())
    except OSError:
        return []


def _python_version(executable: str | Path) -> tuple[int, int] | None:
    try:
        result = subprocess.run(
            [str(executable), "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            env=_clean_env(),
        )
        if result.returncode != 0:
            return None
        parts = result.stdout.strip().split()
        if len(parts) >= 2:
            return int(parts[0]), int(parts[1])
    except Exception:  # noqa: BLE001
        return None
    return None


def _venv_usable(executable: str | Path) -> bool:
    try:
        result = subprocess.run(
            [str(executable), "-c", "import venv, ensurepip; print('ok')"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=_clean_env(),
        )
        return result.returncode == 0 and "ok" in result.stdout
    except Exception:  # noqa: BLE001
        return False


def _blender_python_candidates() -> list[str]:
    candidates: list[str] = []
    roots: list[Path] = []

    def _add_root(root: Path) -> None:
        try:
            resolved = root.resolve()
        except OSError:
            return
        if resolved != resolved.parent and resolved not in roots:
            roots.append(resolved)

    try:
        import bpy

        raw_binary = str(getattr(bpy.app, "binary_path", "") or "")
        if raw_binary:
            binary = Path(raw_binary).resolve()
            _add_root(binary.parent.parent / "Resources")
            _add_root(binary.parent)
            _add_root(binary.parent.parent)
        resource_path = getattr(getattr(bpy, "utils", None), "resource_path", None)
        if callable(resource_path):
            try:
                local = Path(str(resource_path("LOCAL") or ""))
            except Exception:  # noqa: BLE001
                local = None
            if local is not None and str(local) not in {"", "."}:
                _add_root(local)
                _add_root(local.parent)
    except Exception:  # noqa: BLE001
        pass
    # Inside Blender sys.prefix is the bundled Python home, e.g.
    # Blender.app/Contents/Resources/5.2/python on macOS.
    prefix = Path(sys.prefix)
    _add_root(prefix)
    _add_root(prefix.parent)
    patterns = (
        "python/bin/python3*",
        "python/bin/python",
        "python*/bin/python*",
        "*/python/bin/python3*",
        "*/python/bin/python",
        "bin/python3*",
        "bin/python",
    )
    for root in roots:
        for pattern in patterns:
            try:
                matches = sorted(root.glob(pattern))
            except OSError:
                continue
            for candidate in matches:
                if candidate.name.endswith("-config"):
                    continue
                if candidate.is_file() and str(candidate) not in candidates:
                    candidates.append(str(candidate))
    return candidates


def find_worker_python_base(preferred: str | Path | None = None) -> str:
    """Find a real CPython 3.12 or 3.13 interpreter that can create a venv."""
    if preferred:
        value = str(preferred)
        if _python_version(value) in SUPPORTED_PYTHONS and _venv_usable(value):
            return value
        raise BootstrapError(
            f"Python 3.12 or 3.13 is required for the Plinth worker, but {value!r} is not usable",
            code="python_missing",
        )
    env_python = os.environ.get("PLINTH_PYTHON312", "").strip()
    candidates: list[str] = []
    # Blender's bundled Python needs no install and matches the running add-on.
    candidates.extend(_blender_python_candidates())
    if env_python:
        candidates.append(env_python)
    if sys.version_info[:2] in SUPPORTED_PYTHONS:
        candidates.append(sys.executable)
    for name in ("python3.13", "python3.12", "python3", "python"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        if _python_version(candidate) not in SUPPORTED_PYTHONS:
            continue
        if _venv_usable(candidate):
            return candidate
    raise BootstrapError(
        "Plinth's CAD worker needs CPython 3.12 or 3.13. Install Python 3.12 or 3.13 from "
        "https://www.python.org/downloads/ (or your package manager) and retry.",
        code="python_missing",
    )


# Kept as an alias because tests patch this name; bootstrap_worker calls it by
# this name so the patch still takes effect.
find_python312 = find_worker_python_base


def _report(progress: ProgressCallback | None, **payload: Any) -> None:
    if progress is None:
        return
    try:
        progress(payload)
    except Exception:  # noqa: BLE001
        pass


def _run_install(
    command: list[str],
    *,
    progress: ProgressCallback | None = None,
    cwd: Path | None = None,
) -> str:
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(cwd) if cwd is not None else None,
            env=_clean_env(),
        )
    except OSError as exc:
        raise BootstrapError(f"Could not run {command[0]}: {exc}", code="bootstrap_failed") from exc
    lines: list[str] = []
    assert process.stdout is not None
    for raw in process.stdout:
        line = raw.rstrip()
        if line:
            lines.append(line)
            if len(lines) > 300:
                del lines[:150]
            _report(progress, stage="install", message=line)
    returncode = process.wait()
    output = "\n".join(lines)
    if returncode != 0:
        tail = "\n".join(lines[-12:])
        raise BootstrapError(
            f"Worker dependency installation failed (exit {returncode}): {tail}",
            code="bootstrap_failed",
        )
    return output


def _create_venv(python312: str, target: Path, progress: ProgressCallback | None = None) -> None:
    _report(progress, stage="venv", message=f"Creating worker environment with {python312}")
    target.parent.mkdir(parents=True, exist_ok=True)
    _run_install([python312, "-m", "venv", str(target)], progress=progress)


def _pip_install(
    venv_python: Path,
    lock_path: Path,
    *,
    offline_wheels: Path | None = None,
    progress: ProgressCallback | None = None,
) -> None:
    if not lock_path.is_file():
        raise BootstrapError(
            f"Worker requirements lock not found: {lock_path}", code="bootstrap_failed"
        )
    command = [
        str(venv_python),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--require-hashes",
        "-r",
        str(lock_path),
    ]
    if offline_wheels is not None:
        command.extend(["--no-index", "--find-links", str(offline_wheels)])
    _report(progress, stage="install", message="Installing locked worker runtime")
    _run_install(command, progress=progress, cwd=lock_path.parent)


def _verify_worker(venv_python: Path, *, verify: bool = True) -> None:
    if not verify:
        return
    try:
        result = subprocess.run(
            [str(venv_python), "-c", "import OCP, numpy; print('OCP ready')"],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
            env=_clean_env(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BootstrapError(
            f"The worker venv could not be checked: {exc}", code="bootstrap_failed"
        ) from exc
    if result.returncode != 0 or "OCP ready" not in result.stdout:
        tail = (result.stderr or result.stdout or "").strip()[-600:]
        raise BootstrapError(
            f"The worker venv was created but OCP could not be imported: {tail}",
            code="bootstrap_failed",
        )


def _looks_like_venv(target: Path, python: Path) -> bool:
    """Return whether ``target`` holds a (possibly half-made) venv.

    A non-repair install must not delete a folder that merely happens to live at
    the venv path: only a directory that already holds our Python or a
    ``pyvenv.cfg`` is ours to replace.
    """
    try:
        return python.is_file() or (target / "pyvenv.cfg").is_file()
    except OSError:
        return False


def bootstrap_worker(
    *,
    venv_dir: str | Path | None = None,
    base_python: str | Path | None = None,
    wheels: str | Path | None = None,
    lock_path: str | Path | None = None,
    consent: bool | None = None,
    consent_cb: ConsentCallback | None = None,
    progress: ProgressCallback | None = None,
    repair: bool = False,
    verify: bool = True,
) -> Path:
    """Ensure the private worker venv exists; return its Python executable.

    ``consent``/``consent_cb`` are required for a network (PyPI) install unless
    a local wheel directory is available. The function is synchronous; UI
    callers run it from a worker thread driven by a modal timer.
    """
    target = worker_venv_dir(venv_dir)
    python = worker_venv_python(target)
    marker = target / READY_MARKER_NAME
    if not repair and python.is_file():
        if marker.is_file() or not verify or _venv_ready(target, python):
            return python
    if target.exists() and (repair or _looks_like_venv(target, python)):
        _report(progress, stage="remove", message="Removing existing worker environment")
        shutil.rmtree(target, ignore_errors=True)
        _READY_CHECKS.pop(str(target), None)

    wheel_dir = Path(wheels).expanduser() if wheels is not None else wheels_dir()
    local_wheels = _bundled_wheels(wheel_dir)
    offline = bool(local_wheels)
    if not offline:
        allowed = consent
        if allowed is None and consent_cb is not None:
            allowed = bool(consent_cb())
        if allowed is None:
            allowed = False
        if not allowed:
            raise ConsentRequired(
                "Installing the Plinth CAD worker requires downloading OCP from PyPI. "
                "Allow network access to continue (or place wheels in the extension wheels folder)."
            )
    _report(progress, stage="resolve", message="Preparing worker environment")
    python312 = find_python312(base_python)
    _create_venv(python312, target, progress)
    lock = Path(lock_path).expanduser() if lock_path is not None else requirements_lock_path()
    if offline:
        _report(progress, stage="install", message=f"Installing from bundled wheels in {wheel_dir}")
    _pip_install(
        python,
        lock,
        offline_wheels=wheel_dir if offline else None,
        progress=progress,
    )
    _verify_worker(python, verify=verify)
    try:
        marker.write_text("ok\n", encoding="utf-8")
    except OSError:
        pass
    _report(progress, stage="done", message="Worker environment ready")
    return python


def worker_status() -> dict[str, Any]:
    """Return status information for the preferences panel (never raises)."""
    try:
        venv = worker_venv_dir()
        python = worker_venv_python(venv)
        ready = worker_venv_exists(venv)
        return {
            "ready": ready,
            "venv": str(venv),
            "python": str(python),
            "message": "Worker ready" if ready else "Worker not installed",
        }
    except Exception as exc:  # noqa: BLE001
        return {"ready": False, "venv": "", "python": "", "message": str(exc)}


def run_bootstrap_in_thread(
    *,
    progress: ProgressCallback | None = None,
    consent: bool | None = None,
    consent_cb: ConsentCallback | None = None,
    repair: bool = False,
    verify: bool = True,
) -> tuple[threading.Thread, dict[str, Any]]:
    """Run :func:`bootstrap_worker` in a daemon thread; return ``(thread, state)``."""
    state: dict[str, Any] = {"done": False, "error": None, "python": ""}

    def _work() -> None:
        try:
            state["python"] = str(
                bootstrap_worker(
                    progress=progress,
                    consent=consent,
                    consent_cb=consent_cb,
                    repair=repair,
                    verify=verify,
                )
            )
        except Exception as exc:  # noqa: BLE001
            state["error"] = exc
        finally:
            state["done"] = True

    thread = threading.Thread(target=_work, name="plinth-worker-bootstrap", daemon=True)
    thread.start()
    return thread, state



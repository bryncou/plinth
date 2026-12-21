# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Worker process memory limits and cross-platform RSS watchdog (Stage 02).

Linux honours ``RLIMIT_AS`` directly; macOS does not reliably enforce it, and
Windows has no ``resource`` module, so a lightweight watchdog polls the child's
RSS and kills the whole process tree when it exceeds the configured budget.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

DEFAULT_MEMORY_LIMIT_MB = 8000


def memory_limit_mb() -> int:
    """Return the configured worker memory cap in megabytes."""
    env = os.environ.get("PLINTH_WORKER_MEMORY_MB", "").strip()
    if env:
        try:
            value = int(float(env))
            if value > 0:
                return value
        except ValueError:
            pass
    try:
        import bpy

        for module_name in list(bpy.context.preferences.addons.keys()):
            if module_name == "plinth" or module_name.endswith(".plinth"):
                addon = bpy.context.preferences.addons.get(module_name)
                prefs = getattr(addon, "preferences", None)
                prefs_value = getattr(prefs, "memory_limit_mb", None)
                if prefs_value:
                    return int(prefs_value)
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_MEMORY_LIMIT_MB


def _posix_preexec(limit_bytes: int):
    def _set_limits() -> None:
        try:
            resource: Any = __import__("resource")
            rlimit_as = getattr(resource, "RLIMIT_AS", None)
            if rlimit_as is None:
                return
            _soft, hard = resource.getrlimit(rlimit_as)
            target = limit_bytes
            infinite = getattr(resource, "RLIM_INFINITY", -1)
            if hard != infinite:
                target = min(target, hard)
            try:
                resource.setrlimit(rlimit_as, (target, hard))
            except (ValueError, OSError):
                pass
        except Exception:  # noqa: BLE001
            pass

    return _set_limits


def popen_memory_kwargs(limit_mb: int | None) -> dict[str, Any]:
    """Return Popen kwargs for the process limits on this platform."""
    if os.name == "nt":
        return {}
    kwargs: dict[str, Any] = {"start_new_session": True}
    if limit_mb is not None and limit_mb > 0 and sys.platform.startswith("linux"):
        # RLIMIT_AS is enforced on Linux; on macOS it is not reliably enforced,
        # so the RSS watchdog below handles the cap there.
        kwargs["preexec_fn"] = _posix_preexec(int(limit_mb) * 1024 * 1024)
    return kwargs


def kill_process_tree(process: subprocess.Popen[Any] | None) -> None:
    """Kill a worker process and all of its children; never raises."""
    if process is None:
        return
    try:
        if process.poll() is not None:
            return
    except Exception:  # noqa: BLE001
        pass
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                capture_output=True,
                timeout=10,
                check=False,
            )
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            killpg = getattr(os, "killpg", None)
            getpgid = getattr(os, "getpgid", None)
            sigkill = getattr(signal, "SIGKILL", signal.SIGTERM)
            if killpg is not None and getpgid is not None:
                killpg(getpgid(process.pid), sigkill)
        except Exception:  # noqa: BLE001
            pass
    try:
        process.kill()
    except Exception:  # noqa: BLE001
        pass
    try:
        process.wait(timeout=2.0)
    except Exception:  # noqa: BLE001
        pass


def _windows_rss_bytes(pid: int) -> int:
    try:
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        process_query_information = 0x0400
        process_query_limited_information = 0x1000
        process_vm_read = 0x0010
        windll_cls: Any = getattr(ctypes, "WinDLL", None)
        if windll_cls is None:
            return 0
        kernel32 = windll_cls("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        get_info: Any
        if hasattr(kernel32, "K32GetProcessMemoryInfo"):
            get_info = kernel32.K32GetProcessMemoryInfo
        else:
            psapi = windll_cls("psapi", use_last_error=True)
            get_info = psapi.GetProcessMemoryInfo
        get_info.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        get_info.restype = wintypes.BOOL
        access = (
            process_query_information
            | process_query_limited_information
            | process_vm_read
        )
        handle = kernel32.OpenProcess(access, False, int(pid))
        if not handle:
            handle = kernel32.OpenProcess(
                process_query_limited_information, False, int(pid)
            )
        if not handle:
            return 0
        try:
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            if get_info(handle, ctypes.byref(counters), counters.cb):
                return int(counters.WorkingSetSize)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:  # noqa: BLE001
        pass
    return 0


def _parse_tasklist_rss_kb(text: str) -> int:
    """Parse the memory column (``12,345 K``) of ``tasklist /FO CSV`` output."""
    try:
        import csv

        for row in csv.reader(text.splitlines()):
            if len(row) < 5:
                continue
            raw = row[4].replace(",", "").replace("K", "").strip()
            if raw.isdigit():
                return int(raw)
    except Exception:  # noqa: BLE001
        pass
    return 0


def _windows_tasklist_rss_bytes(pid: int) -> int:
    """Fallback RSS lookup for Windows when GetProcessMemoryInfo is unavailable."""
    try:
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        kb = _parse_tasklist_rss_kb(result.stdout or "")
        if kb > 0:
            return kb * 1024
    except Exception:  # noqa: BLE001
        pass
    return 0


def _windows_child_pids(pid: int) -> list[int]:
    """Return the descendant PIDs of ``pid`` using a Toolhelp32 snapshot."""
    try:
        import ctypes
        from ctypes import wintypes

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        windll_cls: Any = getattr(ctypes, "WinDLL", None)
        if windll_cls is None:
            return []
        kernel32 = windll_cls("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESSENTRY32W),
        ]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESSENTRY32W),
        ]
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        th32cs_snapprocess = 0x00000002
        invalid_handle = ctypes.c_void_p(-1).value
        snapshot = kernel32.CreateToolhelp32Snapshot(th32cs_snapprocess, 0)
        if not snapshot or snapshot == invalid_handle:
            return []
        children: dict[int, list[int]] = {}
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(entry)
            ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
            while ok:
                parent = int(entry.th32ParentProcessID)
                children.setdefault(parent, []).append(int(entry.th32ProcessID))
                ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snapshot)
        descendants: list[int] = []
        seen: set[int] = {int(pid)}
        stack = list(children.get(int(pid), []))
        while stack:
            child = stack.pop()
            if child in seen:
                continue
            seen.add(child)
            descendants.append(child)
            stack.extend(children.get(child, []))
        return descendants
    except Exception:  # noqa: BLE001
        return []


def rss_bytes(pid: int) -> int:
    """Return the resident set size of a process in bytes (0 when unavailable)."""
    if pid <= 0:
        return 0
    try:
        import psutil  # type: ignore[import-not-found]

        try:
            return int(psutil.Process(pid).memory_info().rss)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        pass
    if os.name == "nt":
        value = _windows_rss_bytes(pid)
        if value > 0:
            return value
        return _windows_tasklist_rss_bytes(pid)
    try:
        status = Path(f"/proc/{pid}/status")
        if status.is_file():
            for line in status.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except Exception:  # noqa: BLE001
        pass
    try:
        result = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        text = result.stdout.strip().split()
        if text:
            return int(text[0]) * 1024
    except Exception:  # noqa: BLE001
        pass
    return 0


def rss_bytes_tree(pid: int) -> int:
    """Return the combined RSS of a process and its descendants in bytes.

    Windows venv ``Scripts/python.exe`` is a launcher that runs the real
    interpreter as a child process, so polling only the launcher PID misses the
    worker's memory. Sum the process tree on Windows (psutil when available,
    otherwise Toolhelp32 plus GetProcessMemoryInfo). On POSIX the venv python
    is the interpreter itself, so the single process RSS is sufficient.
    """
    if pid <= 0:
        return 0
    if os.name != "nt":
        return rss_bytes(pid)
    total = 0
    try:
        import psutil  # type: ignore[import-not-found]

        try:
            root = psutil.Process(pid)
            total = int(root.memory_info().rss)
            for child in root.children(recursive=True):
                try:
                    total += int(child.memory_info().rss)
                except Exception:  # noqa: BLE001
                    pass
            if total > 0:
                return total
        except Exception:  # noqa: BLE001
            total = 0
    except Exception:  # noqa: BLE001
        total = 0
    total = _windows_rss_bytes(pid)
    if total <= 0:
        total = _windows_tasklist_rss_bytes(pid)
    for child in _windows_child_pids(pid):
        child_rss = _windows_rss_bytes(child)
        if child_rss <= 0:
            child_rss = _windows_tasklist_rss_bytes(child)
        total += child_rss
    return total


class MemoryWatchdog:
    """Poll a child process's RSS and kill its process tree over the cap."""

    def __init__(
        self,
        process: subprocess.Popen[Any],
        limit_mb: int | None,
        *,
        poll_interval: float = 0.05,
        on_exceed: Any = None,
    ) -> None:
        self.process = process
        self.limit_mb = int(limit_mb) if limit_mb and limit_mb > 0 else 0
        self.limit_bytes = self.limit_mb * 1024 * 1024
        self.poll_interval = poll_interval
        self.on_exceed = on_exceed
        self.exceeded = False
        self.peak_bytes = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> MemoryWatchdog:
        if self.limit_bytes <= 0:
            return self
        self._thread = threading.Thread(
            target=self._run, name="plinth-worker-rss-watchdog", daemon=True
        )
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.is_set():
            if self.process.poll() is not None:
                return
            value = rss_bytes_tree(self.process.pid)
            if value > self.peak_bytes:
                self.peak_bytes = value
            if value > self.limit_bytes:
                self.exceeded = True
                kill_process_tree(self.process)
                if callable(self.on_exceed):
                    try:
                        self.on_exceed()
                    except Exception:  # noqa: BLE001
                        pass
                return
            self._stop.wait(self.poll_interval)

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.5)

    def sample(self) -> int:
        if self.process.poll() is None:
            value = rss_bytes_tree(self.process.pid)
            if value > self.peak_bytes:
                self.peak_bytes = value
        return self.peak_bytes


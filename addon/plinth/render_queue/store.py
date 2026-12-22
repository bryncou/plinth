# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The render queue on disk: one list for the whole app, shared by every open Blender.

``bpy`` is only needed to find the user's folder, so the second Blender and the unit tests can
use this module too.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TypeVar

from ..core.render_queue import Job, Queue, new_uid

T = TypeVar("T")

# Seconds. A lock is held for milliseconds, so an old one was left behind by a crash. Waiting
# longer than that means that a forgotten lock delays a change but never prevents it.
LOCK_TOO_OLD = 10.0
LOCK_WAIT = 12.0
# A frozen scene is written before the render that uses it is on the list.
KEEP_NEW_FILES = 600.0


class Store:
    """The render queue's folder."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self._list = self.root / "queue.json"
        self._lock = self.root / "queue.lock"
        self._takeover = self.root / "queue.lock.takeover"
        self._runner = self.root / "runner.json"
        self._snapshots = self.root / "snapshots"
        self._jobs = self.root / "jobs"
        self._snapshots.mkdir(parents=True, exist_ok=True)
        self._jobs.mkdir(exist_ok=True)

    # The list ----------------------------------------------------------------------------------

    def load(self) -> Queue:
        """The list as it is now. A damaged file is kept aside, and the list starts empty."""
        try:
            return self._read_list()
        except ValueError:
            with self._locked():
                return self._read_list_or_keep_aside()

    @contextmanager
    def edit(self) -> Iterator[Queue]:
        """Change the list while no other Blender can. Nothing is saved when the body raises."""
        with self._locked():
            queue = self._read_list_or_keep_aside()
            before = queue.to_dict()
            yield queue
            after = queue.to_dict()
            if after != before:
                write_json(self._list, after)

    def stamp(self) -> tuple[int, int]:
        """Changes whenever the list does; (0, 0) when there is no list yet."""
        try:
            info = self._list.stat()
        except FileNotFoundError:
            return (0, 0)
        return (info.st_mtime_ns, info.st_size)

    def _read_list(self) -> Queue:
        """Raises ValueError when the file isn't a list of renders."""
        try:
            data = json.loads(_retry(self._list.read_bytes))
        except FileNotFoundError:
            return Queue()
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise ValueError("queue.json holds no list of renders")
        return Queue.from_dict(data)

    def _read_list_or_keep_aside(self) -> Queue:
        """Only call this with the lock, or a good list from another Blender could be moved."""
        try:
            return self._read_list()
        except ValueError:
            number = 1
            while (aside := self.root / f"queue.damaged-{number}.json").exists():
                number += 1
            _retry(lambda: self._list.rename(aside))
            return Queue()

    # The lock ----------------------------------------------------------------------------------

    @contextmanager
    def _locked(self) -> Iterator[None]:
        mine = f"{os.getpid()} {new_uid()}"
        give_up = time.monotonic() + LOCK_WAIT
        while not self._take_lock(mine):
            if time.monotonic() > give_up:
                raise TimeoutError(
                    "Another Blender is using the render queue. Try again in a moment."
                )
            time.sleep(0.01)
        try:
            yield
        finally:
            # A computer that slept in between may have lost the lock to another Blender.
            if _lock_owner(self._lock) == mine:
                _delete(self._lock)

    def _take_lock(self, mine: str) -> bool:
        if _create_lock(self._lock, mine):
            return True
        if _is_abandoned(self._lock):
            # One Blender at a time, or the second would delete the lock that the first just took.
            if _create_lock(self._takeover, mine):
                if _is_abandoned(self._lock):
                    _delete(self._lock)
                _delete(self._takeover)
            elif _is_abandoned(self._takeover):
                _delete(self._takeover)
        return False

    # Each render's files -----------------------------------------------------------------------

    def snapshot_path(self, uid: str) -> Path:
        return self._snapshots / f"{uid}.blend"

    def job_dir(self, uid: str) -> Path:
        return self._jobs / uid

    def thumbnail_path(self, uid: str) -> Path:
        return self.job_dir(uid) / "thumbnail.png"

    def log_path(self, uid: str) -> Path:
        return self.job_dir(uid) / "log.txt"

    def status_path(self, uid: str) -> Path:
        return self.job_dir(uid) / "status.json"

    def write_job(self, job: Job, extra: Mapping[str, Any]) -> Path:
        """Write the job.json that the second Blender reads, without traces of an earlier run."""
        folder = self.job_dir(job.uid)
        images = folder / "out"
        if images.exists():
            _retry(lambda: shutil.rmtree(images))
        images.mkdir(parents=True)
        for old in (self.status_path(job.uid), self.thumbnail_path(job.uid)):
            _delete(old)
        path = folder / "job.json"
        write_json(path, {**extra, "job": job.to_dict()})
        return path

    def read_status(self, uid: str) -> dict[str, Any]:
        """What the second Blender last wrote; empty when it wrote nothing usable."""
        return _read_dict(self.status_path(uid))

    # Which Blender runs the queue --------------------------------------------------------------

    def read_runner(self) -> dict[str, Any]:
        return _read_dict(self._runner)

    def write_runner(self, data: Mapping[str, Any]) -> None:
        write_json(self._runner, data)

    def clear_runner(self) -> None:
        _delete(self._runner)

    # Tidying up --------------------------------------------------------------------------------

    def collect_garbage(self) -> None:
        """Delete the frozen scenes and job folders that no render on the list needs."""
        with self._locked():
            queue = self._read_list_or_keep_aside()
            # A damaged list can be repaired by hand, which is no use without its scenes.
            damaged = "".join(
                path.read_text(encoding="utf-8", errors="replace")
                for path in self.root.glob("queue.damaged-*.json")
            )
            in_use = {self.snapshot_path(uid) for uid in queue.snapshots_in_use()}
            in_use.update(self.job_dir(job.uid) for job in queue.jobs)
            recent = time.time() - KEEP_NEW_FILES
            for path in (*self._snapshots.iterdir(), *self._jobs.iterdir()):
                if path in in_use or path.stem in damaged:
                    continue
                try:
                    if path.stat().st_mtime > recent:
                        continue
                    if path.is_dir():
                        shutil.rmtree(path)
                    else:
                        path.unlink()
                except OSError:
                    continue  # Still open somewhere: the next time will do.


def _create_lock(path: Path, owner: str) -> bool:
    """False when there is one already."""
    try:
        with _retry(lambda: open(path, "x", encoding="utf-8")) as file:
            file.write(owner)
    except FileExistsError:
        return False
    return True


def _lock_owner(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def _is_abandoned(path: Path) -> bool:
    """Whether a lock's process is gone, or has held it for far too long."""
    owner = _lock_owner(path)
    if owner is None:
        return False
    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        return False
    pid = owner.partition(" ")[0]
    # Setting the clock back would make a lock look new for as long as that.
    gone = abs(age) > LOCK_TOO_OLD or (pid.isdecimal() and not process_exists(int(pid)))
    # The process may have let go before it ended, and another may have the lock by now.
    return gone and _lock_owner(path) == owner


def write_json(path: Path, data: Mapping[str, Any]) -> None:
    """Replace a JSON file in one step, so that nobody ever reads half of it."""
    temporary = path.with_name(f"{path.name}.{new_uid()}.tmp")
    try:
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=1)
            file.flush()
            # Without this a power cut can leave the new name on an empty file.
            os.fsync(file.fileno())
        _retry(lambda: os.replace(temporary, path))
    finally:
        temporary.unlink(missing_ok=True)


def _read_dict(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(_retry(path.read_bytes))
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _delete(path: Path) -> None:
    _retry(lambda: path.unlink(missing_ok=True))


def _retry(action: Callable[[], T]) -> T:
    """Windows refuses to replace, delete or open a file while another process has it open."""
    for _attempt in range(50):
        try:
            return action()
        except PermissionError:
            time.sleep(0.02)
    return action()


def process_exists(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        # On Windows os.kill(pid, 0) would send Ctrl+C instead of asking.
        synchronize, wait_timeout, access_denied = 0x00100000, 0x00000102, 5
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel.OpenProcess(synchronize, False, pid))
        if not handle:
            return ctypes.get_last_error() == access_denied  # type: ignore[attr-defined]
        running = kernel.WaitForSingleObject(handle, 0) == wait_timeout
        kernel.CloseHandle(handle)
        return running
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def default_store() -> Store:
    """The store in the extension's own user folder."""
    import bpy

    extension = __package__.rpartition(".")[0]
    return Store(Path(bpy.utils.extension_path_user(extension, path="render_queue", create=True)))

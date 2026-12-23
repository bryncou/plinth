# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The parts of the render queue runner that work without Blender: processes and messages."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

posix_only = pytest.mark.skipif(os.name == "nt", reason="process groups and signals")


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """The runner module, imported against the few names of ``bpy`` it needs at import."""
    bpy = ModuleType("bpy")
    handlers = SimpleNamespace(persistent=lambda function: function)
    bpy.app = SimpleNamespace(handlers=handlers, background=True)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    from plinth.render_queue import runner as module

    yield module
    # Leave nothing behind that was imported against the stand-in.
    sys.modules.pop("plinth.render_queue.runner", None)
    import plinth.render_queue

    if hasattr(plinth.render_queue, "runner"):
        del plinth.render_queue.runner


def _start(code: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, "-c", code], start_new_session=os.name != "nt")


def _wait_for(check: Any, timeout: float = 10.0) -> Any:
    deadline = time.monotonic() + timeout
    while not (value := check()):
        assert time.monotonic() < deadline, "took too long"
        time.sleep(0.02)
    return value


def test_a_process_mark_belongs_to_one_process(runner: Any) -> None:
    process = _start("import time; time.sleep(60)")
    try:
        mark = runner.process_mark(process.pid)
        assert mark and mark == runner.process_mark(process.pid)
        assert runner.process_mark(os.getpid()) not in {"", mark}
    finally:
        process.kill()
        process.wait()
    assert runner.process_mark(process.pid) == ""
    assert runner.process_mark(0) == ""


@posix_only
def test_the_mark_from_ps_is_the_same_for_every_blender(
    runner: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """macOS has no /proc, but this way works on Linux too."""
    process = _start("import time; time.sleep(60)")
    mark = runner._ps_mark(process.pid)
    assert len(mark.split()) == 5, mark  # Tue Dec 22 23:51:25 2026
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    assert runner._ps_mark(process.pid) == mark
    process.kill()
    _wait_for(lambda: runner._ps_mark(process.pid) == "")  # a zombie, not collected yet
    process.wait()
    assert runner._ps_mark(process.pid) == ""


@posix_only
def test_a_finished_child_found_by_its_id_does_not_look_alive(runner: Any) -> None:
    process = _start("raise SystemExit(3)")
    mark = "whatever it was"
    # Not asked through Popen: it stays a zombie until the runner collects it.
    found = runner.RenderProcess(process.pid, mark)
    assert _wait_for(found.poll) == 3
    assert found.poll() == 3, "the exit code is kept"
    process.returncode = 3


@posix_only
def test_an_id_that_was_used_again_is_not_our_render(runner: Any) -> None:
    # The parent of this test run is alive but is not our child, and has another mark.
    pid = os.getppid()
    assert runner.RenderProcess(pid, runner.process_mark(pid)).poll() is None
    assert runner.RenderProcess(pid, "another process").poll() == runner.UNKNOWN_EXIT


@posix_only
def test_ending_a_render_ends_what_it_started(runner: Any) -> None:
    code = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "print(child.pid, flush=True)\n"
        "time.sleep(60)\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code], stdout=subprocess.PIPE, start_new_session=True
    )
    assert process.stdout is not None
    child = int(process.stdout.readline())
    child_mark = runner.process_mark(child)
    assert child_mark
    found = runner.RenderProcess(process.pid, runner.process_mark(process.pid))
    runner.process_limit.kill_process_tree(found)
    assert found.poll() == -signal.SIGKILL
    _wait_for(lambda: runner.process_mark(child) != child_mark)
    process.stdout.close()
    process.returncode = -signal.SIGKILL


def test_a_failure_names_the_cause_when_it_is_known(runner: Any) -> None:
    memory_logs = (
        "System is out of GPU memory",
        "Malloc returns null: len=4096 in image, total 123",
        "std::bad_alloc",
    )
    for log in memory_logs:
        assert runner.failure_message(1, log) == runner.OUT_OF_MEMORY
    assert runner.failure_message(-9, "") == runner.ENDED_FROM_OUTSIDE
    assert runner.failure_message(-11, "") == runner.CRASHED
    assert runner.failure_message(1, "Error: something") == runner.STOPPED_EARLY
    assert runner.failure_message(runner.UNKNOWN_EXIT, "") == runner.STOPPED_EARLY
    normal_log = "Fra:1 Mem:82.00M (Peak 82.00M) | Remaining: 00:08.09 | Mem: 82M | Sample 1/32"
    assert runner.failure_message(-11, normal_log) == runner.CRASHED


def test_keep_awake_uses_what_the_system_has() -> None:
    from plinth.render_queue import keep_awake

    assert keep_awake.helper_command("darwin", 42) == ["caffeinate", "-i", "-w", "42"]
    linux = keep_awake.helper_command("linux", 42)
    assert linux[0] == "systemd-inhibit" and linux[-1] == "cat"
    assert keep_awake.helper_command("win32", 42) == []


@posix_only
def test_keep_awake_starts_once_and_leaves_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    from plinth.render_queue import keep_awake

    monkeypatch.setattr(keep_awake, "helper_command", lambda platform, pid: ["cat"])
    keep_awake.start()
    helper = keep_awake._helper
    assert helper is not None and helper.poll() is None
    keep_awake.start()
    assert keep_awake._helper is helper
    keep_awake.stop()
    assert helper.poll() is not None
    keep_awake.stop()


@posix_only
def test_keep_awake_is_silent_without_the_program(monkeypatch: pytest.MonkeyPatch) -> None:
    from plinth.render_queue import keep_awake

    monkeypatch.setattr(keep_awake, "helper_command", lambda platform, pid: ["/no/such/program"])
    keep_awake.start()
    keep_awake.stop()

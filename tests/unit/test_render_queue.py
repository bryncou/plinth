# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The render queue: names, order, progress, and one list on disk shared by several Blenders."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from helpers import REPO_ROOT
from plinth.core import render_queue as core
from plinth.render_queue import store as store_module
from plinth.render_queue.store import Store


def make_job(name: str = "Front", **values: Any) -> core.Job:
    settings = {"uid": core.new_uid(), "snapshot": "frozen", "scene": "Scene", **values}
    return core.Job(name=name, **settings)


def make_queue(*names: str) -> core.Queue:
    queue = core.Queue()
    for name in names:
        queue.add(make_job(name))
    return queue


def names(queue: core.Queue) -> list[str]:
    return [job.name for job in queue.jobs]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "render_queue")


def make_old(path: Path, seconds: float = 3600.0) -> None:
    then = time.time() - seconds
    os.utime(path, (then, then))


# The list -----------------------------------------------------------------------------------------


def test_renders_with_the_same_name_are_numbered() -> None:
    assert names(make_queue("Front", "Front", "Front", "Side")) == [
        "Front",
        "Front 2",
        "Front 3",
        "Side",
    ]
    # One file on macOS and Windows, so one name.
    assert names(make_queue("Front", "front")) == ["Front", "front 2"]
    assert names(make_queue("  ")) == [core.DEFAULT_NAME]


def test_a_second_render_of_camera_1_is_not_called_camera_2() -> None:
    queue = core.Queue()
    for _ in range(3):
        queue.add(make_job("Speaker - Camera 1", project="Speaker", labels=["Camera 1"]))
    queue.duplicate(queue.jobs[1].uid)
    assert names(queue) == [
        "Speaker - Camera 1",
        "Speaker - Camera 1 2",
        "Speaker - Camera 1 4",
        "Speaker - Camera 1 3",
    ]


def test_a_duplicate_waits_right_after_the_original_and_counts_on() -> None:
    queue = make_queue("Front", "Front", "Side")
    original = queue.jobs[1]
    original.state, original.output, original.seconds = core.DONE, "/renders/Front 2.png", 12.0
    original.warnings, original.picks = ["Walnut is missing"], {"camera": "Front"}
    copy = queue.duplicate(original.uid)
    assert copy is not None
    assert names(queue) == ["Front", "Front 2", "Front 3", "Side"]
    assert (copy.state, copy.output, copy.message, copy.warnings) == (core.WAITING, "", "", [])
    assert copy.seconds == 0.0 and copy.uid != original.uid and copy.snapshot == original.snapshot
    copy.picks["camera"] = "Side"
    assert original.picks == {"camera": "Front"} and original.state == core.DONE
    assert queue.duplicate("gone") is None


def test_moving_stops_at_both_ends() -> None:
    queue = make_queue("A", "B", "C")
    first, last = queue.jobs[0].uid, queue.jobs[2].uid
    assert not queue.move(first, -1) and not queue.move(last, 1) and not queue.move("gone", 1)
    assert queue.move(first, 1) and names(queue) == ["B", "A", "C"]
    assert queue.move(last, -1) and names(queue) == ["B", "C", "A"]


def test_the_render_in_progress_cannot_be_removed() -> None:
    queue = make_queue("A", "B")
    queue.jobs[0].state = core.RENDERING
    assert not queue.remove(queue.jobs[0].uid) and not queue.remove("gone")
    assert queue.remove(queue.jobs[1].uid) and names(queue) == ["A"]


def test_the_queue_runs_top_to_bottom_and_skips_what_is_off_or_over() -> None:
    queue = make_queue("Done", "Off", "Next", "Later", "Failed")
    done, off, following, _later, failed = queue.jobs
    done.state, off.enabled, failed.state = core.DONE, False, core.FAILED
    assert queue.next_job() is following
    assert queue.counts() == core.Counts(waiting=2, rendering=0, done=1, failed=1, total=5)
    assert queue.clear_finished() == 1 and queue.clear_finished() == 0
    assert names(queue) == ["Off", "Next", "Later", "Failed"]
    assert core.Queue().next_job() is None


def test_render_again_only_restarts_what_is_over() -> None:
    queue = make_queue("A")
    job = queue.jobs[0]
    assert not queue.reset(job.uid) and not queue.reset("gone")
    job.state, job.enabled, job.message = core.FAILED, False, "The graphics card ran out of memory."
    assert queue.reset(job.uid)
    assert job.state == core.WAITING and job.enabled and job.message == ""


def test_every_combination_comes_once_in_the_order_it_is_applied() -> None:
    chosen = {"camera": ["Front", "Side"], "setup": ["Launch"], "environment": [], "colour": ["x"]}
    assert core.combinations(chosen) == [
        {"setup": "Launch", "camera": "Front"},
        {"setup": "Launch", "camera": "Side"},
    ]
    assert list(core.combinations(chosen)[0]) == ["setup", "camera"]
    assert (
        len(core.combinations({"model_set": "ab", "multi_material": "abc", "camera": "ab"})) == 12
    )
    assert core.combinations({}) == core.combinations({"camera": []}) == [{}]


def test_the_alternatives_of_two_multi_materials_are_combined() -> None:
    chosen = {"camera": ["Front"], "multi_material.2": ["Oak", "Ash"], "multi_material": ["Red"]}
    ways = core.combinations(chosen)
    assert [list(way.values()) for way in ways] == [
        ["Red", "Oak", "Front"],
        ["Red", "Ash", "Front"],
    ]


# Reading a stored list ----------------------------------------------------------------------------


def test_a_stored_list_comes_back_the_same() -> None:
    queue = make_queue("Front", "Siège – 椅子")
    queue.jobs[0].picks = {"camera": "Front"}
    queue.jobs[1].state, queue.jobs[1].minutes = core.RENDERING, 2.5
    queue.options.pause_live_view = True
    assert core.Queue.from_dict(json.loads(json.dumps(queue.to_dict()))) == queue


@pytest.mark.parametrize("data", [None, [], "x", 3, {}, {"jobs": 5, "options": []}, {"jobs": [1]}])
def test_anything_else_reads_as_an_empty_list(data: Any) -> None:
    assert core.Queue.from_dict(data) == core.Queue()


@pytest.mark.parametrize(
    "bad", [None, "wide", [], {}, True, float("nan"), float("inf"), -5, 10**400, 0, 1 << 40]
)
def test_unusable_numbers_become_the_default(bad: Any) -> None:
    keys = ("width", "height", "samples")
    entry = {"uid": "a", "name": "Front", **dict.fromkeys(keys, bad)}
    if bad != 1 << 40:
        entry |= dict.fromkeys(("minutes", "seconds", "added"), bad)
    job = core.Queue.from_dict({"jobs": [entry]}).jobs[0]
    assert job == core.Job(uid="a", name="Front", snapshot="", scene="")


def test_what_a_newer_version_added_is_ignored() -> None:
    entry = make_job("Front", width=800).to_dict()
    entry |= {"state": "PAUSED", "file_format": "WEBP", "quality": 7, "enabled": "yes", "new": 1}
    entry |= {"labels": ["Front", 3], "picks": {"camera": "Front", "lens": 50}, "warnings": "x"}
    data = {"jobs": [entry], "options": {"keep_awake": 0, "new": 1}, "new": {}}
    queue = core.Queue.from_dict(data)
    job = queue.jobs[0]
    assert (job.name, job.width, job.enabled) == ("Front", 800, True)
    assert (job.state, job.file_format, job.quality) == (core.WAITING, "PNG", core.QUALITY_SAMPLES)
    assert (job.labels, job.picks, job.warnings) == (["Front"], {"camera": "Front"}, [])
    assert queue.options == core.Options()


def test_renders_without_a_usable_id_get_one_that_stays() -> None:
    entries = [{"name": "A"}, {"uid": "x"}, {"uid": "x"}, {"uid": "../../Documents"}]
    first, again = (core.Queue.from_dict({"jobs": entries}) for _ in range(2))
    ids = [job.uid for job in first.jobs]
    assert len(set(ids)) == 4 and all(core.safe_stem(uid) == uid for uid in ids)
    assert ids == [job.uid for job in again.jobs]


# Names --------------------------------------------------------------------------------------------


def test_new_renders_are_named_after_what_they_show() -> None:
    assert core.job_name("Speaker", ["Front", "Walnut"]) == "Speaker - Front - Walnut"
    assert core.job_name("", ["Front", " "]) == "Front"
    assert core.job_name("", []) == core.DEFAULT_NAME


@pytest.mark.parametrize(
    ("name", "stem"),
    [
        ("Speaker - Front", "Speaker - Front"),
        ("Siège Übersicht – 椅子 🪑", "Siège Übersicht – 椅子 🪑"),
        ("Walnut/Oak: v2", "Walnut-Oak- v2"),
        ('What? <"now">*', "What now"),
        ("a\tb\x00\x7f", "a b"),
        ("Front. . ", "Front"),
        (" ..hidden", "hidden"),
        ("CON", "_CON"),
        ("nul.front", "_nul.front"),
        ("Com1 .left", "_Com1 .left"),
        ("Console", "Console"),
        ("half \ud83e", "half"),
        ("", core.DEFAULT_NAME),
        ("...", core.DEFAULT_NAME),
        ("???", core.DEFAULT_NAME),
    ],
)
def test_file_names_are_legal_everywhere(name: str, stem: str) -> None:
    assert core.safe_stem(name) == stem
    assert core.safe_stem(stem) == stem


@pytest.mark.parametrize("letter", ["a", "é", "e\u0301", "椅", "🪑", ". "])
def test_long_names_are_cut_between_characters(letter: str, tmp_path: Path) -> None:
    stem = core.safe_stem("x" + letter * 400)
    assert core.safe_stem(stem) == stem
    assert stem == "x" or stem == "x" + letter * ((len(stem) - 1) // len(letter))
    (tmp_path / f"{stem} 12.tiff").touch()


def test_a_taken_file_name_gets_the_next_number() -> None:
    assert core.unique_stem("Front", set().__contains__) == "Front"
    assert core.unique_stem("Front", {"Front", "Front 2"}.__contains__) == "Front 3"
    # The file still says which render it is.
    assert core.unique_stem("Camera 1", {"Camera 1"}.__contains__) == "Camera 1 2"


def test_every_format_has_its_extension() -> None:
    assert [core.extension_for(key) for key, _label, _ in core.FORMATS] == [
        ".png",
        ".jpg",
        ".tif",
        ".exr",
    ]


# Progress -----------------------------------------------------------------------------------------


def progress(text: str, elapsed: float = 0.0, minutes: float | None = None) -> float:
    quality = core.QUALITY_SAMPLES if minutes is None else core.QUALITY_TIME
    return core.progress_of(
        core.parse_stats(text), elapsed=elapsed, quality=quality, minutes=minutes or 5.0
    )


def test_blenders_render_information_is_understood() -> None:
    stats = core.parse_stats("Remaining: 00:08.09 | Mem: 82M | Sample 1/32")
    assert (stats.sample, stats.samples, stats.remaining) == (1, 32, 8.09)
    assert core.parse_stats("Remaining: 01:02:03.45 | Mem: 82M").remaining == 3723.45
    assert core.parse_stats("Sample 12").sample == 12
    for text in ("Mem: 0M | Synchronizing object | Cube", "", "Time: 00:14.26 (Saving: 00:00.25)"):
        assert core.parse_stats(text)[:3] == (None, None, None)


def test_progress_goes_from_nothing_to_everything() -> None:
    assert progress("Mem: 0M | Synchronizing object | Cube", 30.0) == 0.0
    assert progress("Sample 0/1024") == 0.0
    assert progress("Remaining: 00:08.09 | Mem: 82M | Sample 8/32") == 0.25
    assert progress("Sample 32/32") == 1.0
    assert progress("Loading denoising kernels (may take a few minutes the first time)") == 0.0
    for text in ("Finished", "Reading full buffer from disk", "ViewLayer | Denoising"):
        assert progress(f"Mem: 82M | {text}") == 1.0
    assert progress("Compositing") == progress("Time: 00:14.26 (Saving: 00:00.25)") == 1.0


def test_a_render_with_a_time_limit_is_measured_by_the_clock() -> None:
    assert progress("Sample 900/1024", elapsed=30.0, minutes=2.0) == 0.25
    assert progress("Sample 900", elapsed=500.0, minutes=2.0) == 1.0


def test_large_images_are_rendered_in_tiles_without_starting_over() -> None:
    # As Blender writes them: the second line still has the last sample of the first tile.
    lines = ("0/4 Tiles, Sample 16/32", "1/4 Tiles, Sample 32/32", "1/4 Tiles, Sample 16/32")
    assert [progress(f"Mem: 2M | Rendered {line}") for line in lines] == [0.125, 0.25, 0.375]


def test_times_read_like_a_person_would_say_them() -> None:
    durations = {45.2: "45 s", 59.7: "1 min 00 s", 134.2: "2 min 14 s", 3900: "1 h 05 min"}
    assert {seconds: core.format_duration(seconds) for seconds in durations} == durations
    remaining = {
        20.0: "less than a minute left",
        61.0: "about 1 min left",
        185.0: "about 3 min left",
        3599.0: "about 1 h 00 min left",
        4000.0: "about 1 h 07 min left",
    }
    assert {seconds: core.format_remaining(seconds) for seconds in remaining} == remaining


# On disk ------------------------------------------------------------------------------------------


def test_changes_are_saved_and_nothing_is_written_without_one(store: Store) -> None:
    assert store.stamp() == (0, 0) and store.load() == core.Queue()
    with store.edit():
        pass
    assert store.stamp() == (0, 0)
    with store.edit() as queue:
        queue.add(make_job("Front"))
    stamp = store.stamp()
    assert stamp != (0, 0) and names(store.load()) == ["Front"]
    with store.edit() as queue:
        assert queue.find("gone") is None
    assert store.stamp() == stamp
    assert sorted(path.name for path in store.root.iterdir()) == ["jobs", "queue.json", "snapshots"]


def test_a_change_that_fails_halfway_is_not_saved_and_frees_the_list(store: Store) -> None:
    with pytest.raises(RuntimeError, match="halfway"):
        with store.edit() as queue:
            queue.add(make_job("Half"))
            raise RuntimeError("halfway")
    with store.edit() as queue:
        assert queue.jobs == []


@pytest.mark.parametrize("text", ["", '{"jobs": [{"uid"', "[]", "null", '{"jobs": 3}', "\udcff"])
def test_a_damaged_list_is_kept_beside_the_new_one(store: Store, text: str) -> None:
    damaged = text.encode("utf-8", "surrogateescape")
    for number in (1, 2):
        (store.root / "queue.json").write_bytes(damaged)
        assert store.load() == core.Queue()
        assert (store.root / f"queue.damaged-{number}.json").read_bytes() == damaged
    (store.root / "queue.json").write_bytes(damaged)
    with store.edit() as queue:
        queue.add(make_job("New"))
    assert (store.root / "queue.damaged-3.json").read_bytes() == damaged
    assert names(store.load()) == ["New"]


ADD_RENDERS = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from plinth.core.render_queue import Job, new_uid
from plinth.render_queue.store import Store
store = Store(Path(sys.argv[2]))
for _ in range(int(sys.argv[3])):
    with store.edit() as queue:
        queue.add(Job(uid=new_uid(), name="Front", snapshot="frozen", scene="Scene"))
"""


def test_several_blenders_can_add_renders_at_once(store: Store) -> None:
    # A lock that a crashed Blender left behind must not let two of them in together either.
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait(timeout=30)
    (store.root / "queue.lock").write_text(f"{gone.pid} left behind", encoding="utf-8")
    command = [sys.executable, "-c", ADD_RENDERS, str(REPO_ROOT / "addon"), str(store.root), "25"]
    writers = [subprocess.Popen(command) for _ in range(4)]
    assert [writer.wait(timeout=60) for writer in writers] == [0, 0, 0, 0]
    expected = {"Front", *(f"Front {number}" for number in range(2, 101))}
    assert set(names(store.load())) == expected and len(store.load().jobs) == 100
    assert not (store.root / "queue.lock").exists()


def test_a_forgotten_lock_is_taken_over_and_a_used_one_is_respected(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = store.root / "queue.lock"
    lock.write_text(f"{os.getpid()} someone else", encoding="utf-8")
    monkeypatch.setattr(store_module, "LOCK_WAIT", 0.1)
    with pytest.raises(TimeoutError, match="Try again"):
        with store.edit():
            pass
    assert lock.exists()
    # Also when the Blender that was taking it over crashed halfway.
    takeover = store.root / "queue.lock.takeover"
    takeover.write_text(f"{os.getpid()} someone else", encoding="utf-8")
    for file in (lock, takeover):
        make_old(file, 11.0)
    with store.edit() as queue:
        queue.add(make_job("Front"))
    assert names(store.load()) == ["Front"]
    assert not lock.exists() and not takeover.exists()


def test_a_file_that_is_open_elsewhere_is_tried_again(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    replace, refusals = os.replace, iter(range(3))

    def busy(source: Path, target: Path) -> None:
        if next(refusals, None) is not None:
            raise PermissionError("in use")
        replace(source, target)

    monkeypatch.setattr(store_module.os, "replace", busy)
    with store.edit() as queue:
        queue.add(make_job("Front"))
    assert names(store.load()) == ["Front"]


def test_a_new_run_starts_without_traces_of_the_last_one(store: Store) -> None:
    job = make_job("Front", width=640)
    path = store.write_job(job, {"device": {"type": "METAL"}})
    assert path == store.job_dir(job.uid) / "job.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert core.Job.from_dict(data["job"]) == job and data["device"] == {"type": "METAL"}
    image = store.job_dir(job.uid) / "out" / "Front.png"
    left_behind = (image, store.status_path(job.uid), store.thumbnail_path(job.uid))
    for file in left_behind:
        file.write_text("{}", encoding="utf-8")
    store.write_job(job, {})
    assert not any(file.exists() for file in left_behind) and image.parent.is_dir()


def test_status_and_runner_read_as_empty_until_they_are_complete(store: Store) -> None:
    job = make_job()
    assert store.read_status(job.uid) == {} and store.read_runner() == {}
    store.write_job(job, {})
    for text in ("", '{"state": "REND', "[1]"):
        store.status_path(job.uid).write_text(text, encoding="utf-8")
        assert store.read_status(job.uid) == {}
    store_module.write_json(store.status_path(job.uid), {"state": core.DONE})
    assert store.read_status(job.uid) == {"state": core.DONE}
    store.write_runner({"pid": 5})
    assert store.read_runner() == {"pid": 5}
    store.clear_runner()
    store.clear_runner()
    assert store.read_runner() == {}


def test_only_files_that_nothing_needs_are_tidied_up(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept, gone = make_job("Kept", snapshot="shared"), make_job("Gone", snapshot="unused")
    with store.edit() as queue:
        queue.add(kept)
    for uid in ("shared", "unused", "just-frozen", "stuck"):
        store.snapshot_path(uid).write_bytes(b"BLENDER")
        if uid != "just-frozen":
            make_old(store.snapshot_path(uid))
    for job in (kept, gone):
        store.write_job(job, {})
        make_old(store.job_dir(job.uid))
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path.stem == "stuck":
            raise PermissionError("in use")
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    store.collect_garbage()
    left = {path.stem for path in (store.root / "snapshots").iterdir()}
    assert left == {"shared", "just-frozen", "stuck"}
    assert store.job_dir(kept.uid).is_dir() and not store.job_dir(gone.uid).exists()


def test_tidying_up_spares_the_scenes_of_a_damaged_list(store: Store) -> None:
    with store.edit() as queue:
        queue.add(make_job("Front", snapshot="precious"))
    store.snapshot_path("precious").write_bytes(b"BLENDER")
    make_old(store.snapshot_path("precious"))
    path = store.root / "queue.json"
    path.write_bytes(path.read_bytes()[:-3])
    store.collect_garbage()
    store.collect_garbage()
    assert store.snapshot_path("precious").exists()

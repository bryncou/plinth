# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The render queue: its renders, their names and how far along they are (no ``bpy``).

The list is stored as JSON that several Blenders, and later versions of Plinth, read and write.
Reading it therefore never fails: what can't be used becomes the default.
"""

from __future__ import annotations

import itertools
import re
import secrets
import sys
import time
import unicodedata
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any, NamedTuple, TypeVar

from .image_styles import SIZE_MAX, SIZE_MIN

T = TypeVar("T")

WAITING, RENDERING, DONE, FAILED = "WAITING", "RENDERING", "DONE", "FAILED"
STATES = (WAITING, RENDERING, DONE, FAILED)

QUALITY_SAMPLES, QUALITY_TIME = "SAMPLES", "TIME"
SAMPLES_MAX = 1 << 24  # the most that Cycles accepts

# Identifier, label, extension.
FORMATS = (
    ("PNG", "PNG", ".png"),
    ("JPEG", "JPEG", ".jpg"),
    ("TIFF", "TIFF", ".tif"),
    ("OPEN_EXR", "OpenEXR", ".exr"),
)
_EXTENSIONS = {identifier: extension for identifier, _label, extension in FORMATS}

# The order they are applied in: a saved setup first, single picks after it. A scene can have
# several multi-materials; the second is the kind "multi_material.2", and so on.
PICK_KINDS = ("setup", "model_set", "environment", "multi_material", "image_style", "camera")

DEFAULT_NAME = "Render"


@dataclass
class Job:
    """One render in the queue. Its name is also its file name, without the extension."""

    uid: str
    name: str
    snapshot: str  # which frozen copy it renders
    scene: str  # the scene's name inside that copy
    enabled: bool = True
    state: str = WAITING
    project: str = ""  # shown to people; empty when the project was never saved
    picks: dict[str, str] = field(default_factory=dict)  # only what differs from the frozen scene
    labels: list[str] = field(default_factory=list)  # what it shows, e.g. ["Front", "Walnut"]
    width: int = 1920
    height: int = 1080
    quality: str = QUALITY_SAMPLES
    samples: int = 1024
    minutes: float = 5.0
    file_format: str = "PNG"
    folder: str = ""
    output: str = ""  # the finished image
    message: str = ""  # why it failed
    warnings: list[str] = field(default_factory=list)  # finished, but something was missing
    added: float = 0.0
    seconds: float = 0.0  # render time

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Job:
        picks = data.get("picks")
        return cls(
            uid=_text(data.get("uid")),
            name=_text(data.get("name")).strip() or DEFAULT_NAME,
            snapshot=_text(data.get("snapshot")),
            scene=_text(data.get("scene")),
            enabled=_flag(data.get("enabled"), cls.enabled),
            state=_one_of(data.get("state"), STATES, cls.state),
            project=_text(data.get("project")),
            picks={
                kind: key
                for kind, key in (picks.items() if isinstance(picks, Mapping) else ())
                if isinstance(kind, str) and isinstance(key, str)
            },
            labels=_texts(data.get("labels")),
            width=int(_number(data.get("width"), cls.width, SIZE_MIN, SIZE_MAX)),
            height=int(_number(data.get("height"), cls.height, SIZE_MIN, SIZE_MAX)),
            quality=_one_of(data.get("quality"), (QUALITY_SAMPLES, QUALITY_TIME), cls.quality),
            samples=int(_number(data.get("samples"), cls.samples, 1, SAMPLES_MAX)),
            minutes=float(_number(data.get("minutes"), cls.minutes) or cls.minutes),
            file_format=_one_of(data.get("file_format"), _EXTENSIONS, cls.file_format),
            folder=_text(data.get("folder")),
            output=_text(data.get("output")),
            message=_text(data.get("message")),
            warnings=_texts(data.get("warnings")),
            added=float(_number(data.get("added"), cls.added)),
            seconds=float(_number(data.get("seconds"), cls.seconds)),
        )


@dataclass
class Options:
    """How the queue behaves while it runs."""

    keep_awake: bool = True
    pause_live_view: bool = False

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Options:
        return cls(
            keep_awake=_flag(data.get("keep_awake"), cls.keep_awake),
            pause_live_view=_flag(data.get("pause_live_view"), cls.pause_live_view),
        )


class Counts(NamedTuple):
    """How many renders there are; ``waiting`` leaves out the ones that are switched off."""

    waiting: int
    rendering: int
    done: int
    failed: int
    total: int


@dataclass
class Queue:
    """Every render, in the order they run."""

    jobs: list[Job] = field(default_factory=list)
    options: Options = field(default_factory=Options)

    def index(self, uid: str) -> int:
        """Where the render is in the list, or -1."""
        return next((place for place, job in enumerate(self.jobs) if job.uid == uid), -1)

    def find(self, uid: str) -> Job | None:
        return next((job for job in self.jobs if job.uid == uid), None)

    def add(self, job: Job) -> None:
        """Put a render at the end, with a number after its name when that is taken."""
        job.name = self._free_name(job)
        self.jobs.append(job)

    def remove(self, uid: str) -> bool:
        """Take a render off the list, unless it is the one being rendered."""
        job = self.find(uid)
        if job is None or job.state == RENDERING:
            return False
        self.jobs.remove(job)
        return True

    def move(self, uid: str, step: int) -> bool:
        """Move a render up (-1) or down (+1); False when it can't go further."""
        place = self.index(uid)
        target = place + step
        if place < 0 or not 0 <= target < len(self.jobs):
            return False
        self.jobs.insert(target, self.jobs.pop(place))
        return True

    def duplicate(self, uid: str) -> Job | None:
        """A waiting copy, right after the original."""
        job = self.find(uid)
        if job is None:
            return None
        copy = replace(
            job,
            uid=new_uid(),
            name=self._free_name(job),
            picks=dict(job.picks),
            labels=list(job.labels),
            added=time.time(),
        )
        _start_over(copy)
        self.jobs.insert(self.index(uid) + 1, copy)
        return copy

    def reset(self, uid: str) -> bool:
        """Line a finished or failed render up again."""
        job = self.find(uid)
        if job is None or job.state not in (DONE, FAILED):
            return False
        _start_over(job)
        job.enabled = True
        return True

    def clear_finished(self) -> int:
        """Take the finished renders off the list; failed ones stay."""
        before = len(self.jobs)
        self.jobs = [job for job in self.jobs if job.state != DONE]
        return before - len(self.jobs)

    def next_job(self) -> Job | None:
        return next((job for job in self.jobs if job.enabled and job.state == WAITING), None)

    def counts(self) -> Counts:
        states = [job.state for job in self.jobs]
        return Counts(
            waiting=sum(job.enabled and job.state == WAITING for job in self.jobs),
            rendering=states.count(RENDERING),
            done=states.count(DONE),
            failed=states.count(FAILED),
            total=len(states),
        )

    def snapshots_in_use(self) -> set[str]:
        return {job.snapshot for job in self.jobs}

    def to_dict(self) -> dict[str, Any]:
        return {"options": asdict(self.options), "jobs": [job.to_dict() for job in self.jobs]}

    @classmethod
    def from_dict(cls, data: Any) -> Queue:
        """The stored list; whatever can't be used becomes the default."""
        if not isinstance(data, Mapping):
            return cls()
        options, entries = data.get("options"), data.get("jobs")
        queue = cls(options=Options.from_dict(options if isinstance(options, Mapping) else {}))
        for entry in entries if isinstance(entries, list) else ():
            if not isinstance(entry, Mapping):
                continue
            job = Job.from_dict(entry)
            # The uid names a folder, and must read the same every time the list is loaded.
            if safe_stem(job.uid) != job.uid or queue.find(job.uid):
                job.uid = unique_stem("job", lambda uid: queue.index(uid) >= 0)
            queue.add(job)
        return queue

    def _free_name(self, job: Job) -> str:
        """The render's name, with the first free number after it when it is taken.

        A number that is already there counts the copies, so "Front 2" becomes "Front 3". But
        "Camera 1" becomes "Camera 1 2": "Camera 2" would name another camera.
        """
        name = job.name.strip() or DEFAULT_NAME
        # Upper and lower case are the same file on macOS and Windows.
        taken = {other.name.casefold() for other in self.jobs}
        if name.casefold() not in taken:
            return name
        stem, _space, number = name.rpartition(" ")
        shown = any(part and name.endswith(part) for part in (job.project, *job.labels))
        if stem and number.isdecimal() and not shown:
            name = stem
        numbered = (f"{name} {number}" for number in itertools.count(2))
        return next(free for free in numbered if free.casefold() not in taken)


def _start_over(job: Job) -> None:
    job.state = WAITING
    job.output = job.message = ""
    job.warnings = []
    job.seconds = 0.0


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _texts(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _flag(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _one_of(value: Any, allowed: Collection[str], default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def _number(
    value: Any, default: float, low: float = 0.0, high: float = sys.float_info.max
) -> float:
    """``value`` when it is a number from ``low`` to ``high`` (NaN never is), else ``default``."""
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    return value if is_number and low <= value <= high else default


def new_uid() -> str:
    return secrets.token_hex(8)


# Names --------------------------------------------------------------------------------------------

# Not allowed in Windows file names; the first four usually stand between two words.
_FORBIDDEN = str.maketrans(
    {
        **dict.fromkeys("/\\:|", "-"),
        **dict.fromkeys('<>"?*', ""),
        **{chr(code): " " for code in (*range(32), *range(127, 160))},
    }
)
# Windows keeps these for devices, whatever comes after the first dot.
_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    port + digit for port in ("COM", "LPT") for digit in "123456789\u00b9\u00b2\u00b3"
}
# File systems stop at 255 bytes. This leaves room for a number and an extension.
_STEM_BYTES = 200


def safe_stem(name: str) -> str:
    """``name`` as a file name without extension, legal on macOS, Windows and Linux."""
    # Half characters, which a damaged project name can hold, can't be written at all.
    stem = name.translate(_FORBIDDEN).encode("utf-8", "ignore").decode("utf-8").lstrip(". ")
    end = len(stem.encode("utf-8")[:_STEM_BYTES].decode("utf-8", "ignore"))
    if end < len(stem):
        # An accent can be a character of its own, after the letter that it belongs to.
        while end and unicodedata.combining(stem[end]):
            end -= 1
    stem = stem[:end].rstrip(". ") or DEFAULT_NAME
    device = stem.partition(".")[0].rstrip().upper()
    return f"_{stem}" if device in _DEVICE_NAMES else stem


def unique_stem(stem: str, taken: Callable[[str], bool]) -> str:
    """``stem``, with the first free number after it when it is taken."""
    names = itertools.chain([stem], (f"{stem} {number}" for number in itertools.count(2)))
    return next(name for name in names if not taken(name))


def job_name(project: str, labels: Sequence[str]) -> str:
    """What a new render is called, e.g. "Speaker - Front - Walnut"."""
    parts = (part.strip() for part in (project, *labels))
    return " - ".join(part for part in parts if part) or DEFAULT_NAME


def extension_for(file_format: str) -> str:
    return _EXTENSIONS[file_format]


def base_kind(kind: str) -> str:
    """The entry of PICK_KINDS that ``kind`` belongs to."""
    return kind.partition(".")[0]


def in_order(kinds: Iterable[str]) -> list[str]:
    """``kinds`` in the order they are applied in, without the ones this version doesn't know."""
    known = [kind for kind in kinds if base_kind(kind) in PICK_KINDS]
    # The length puts "multi_material.2" before "multi_material.10".
    return sorted(known, key=lambda kind: (PICK_KINDS.index(base_kind(kind)), len(kind), kind))


def combinations(chosen: Mapping[str, Sequence[T]]) -> list[dict[str, T]]:
    """Every way to combine what was chosen, one of each kind; one empty way for no choice."""
    kinds = in_order(kind for kind, items in chosen.items() if items)
    ways = itertools.product(*(chosen[kind] for kind in kinds))
    return [dict(zip(kinds, way, strict=True)) for way in ways]


# Progress -----------------------------------------------------------------------------------------


class Stats(NamedTuple):
    """What one line of Blender's render information says; None is what it doesn't mention."""

    sample: int | None = None
    samples: int | None = None
    remaining: float | None = None  # seconds
    tile: int = 0  # finished tiles: large images are rendered in several
    tiles: int = 1
    finishing: bool = False  # every sample is done; denoising, compositing or saving


_SAMPLE = re.compile(r"\bSample (\d+)(?:/(\d+))?")
_TILE = re.compile(r"\bRendered (\d+)/(\d+) Tiles")
_REMAINING = re.compile(r"\bRemaining: ?(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)")
# With capitals: "Loading denoising kernels" comes before the first sample.
_FINISHING = re.compile(
    r"\b(?:Reading full buffer|Denoising|Compositing|Finish(?:ed|ing)|Saving)\b"
)


def parse_stats(text: str) -> Stats:
    """Read a line such as ``Remaining: 00:08.09 | Mem: 82M | Sample 1/32``."""
    sample, tile, remaining = _SAMPLE.search(text), _TILE.search(text), _REMAINING.search(text)
    seconds = None
    if remaining:
        hours, minutes, rest = remaining.groups()
        seconds = int(hours or 0) * 3600 + int(minutes) * 60 + float(rest)
    return Stats(
        sample=int(sample[1]) if sample else None,
        samples=int(sample[2]) if sample and sample[2] else None,
        remaining=seconds,
        tile=int(tile[1]) if tile else 0,
        tiles=int(tile[2]) if tile else 1,
        finishing=_FINISHING.search(text) is not None,
    )


def progress_of(stats: Stats, *, elapsed: float, quality: str, minutes: float) -> float:
    """How much of the render is done, from 0 to 1."""
    if stats.finishing:
        return 1.0
    if quality == QUALITY_TIME:
        done = elapsed / (minutes * 60.0)
    else:
        done = (stats.sample or 0) / stats.samples if stats.samples else 0.0
        if stats.tiles > 1:
            # After a tile the line stays at its last sample until the next tile has its first.
            done = (stats.tile + done % 1.0) / stats.tiles
    return max(0.0, min(1.0, done))


def format_duration(seconds: float) -> str:
    """A measured time: "45 s", "2 min 14 s", "1 h 05 min"."""
    minutes, rest = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours} h {minutes:02d} min"
    return f"{minutes} min {rest:02d} s" if minutes else f"{rest} s"


def format_remaining(seconds: float) -> str:
    """An estimate: "about 3 min left", "less than a minute left"."""
    if seconds < 60.0:
        return "less than a minute left"
    hours, minutes = divmod(round(seconds / 60.0), 60)
    return f"about {hours} h {minutes:02d} min left" if hours else f"about {minutes} min left"

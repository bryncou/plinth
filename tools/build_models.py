# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Author the Library's Models: ``addon/plinth/assets/models.blend``.

Run inside the pinned Blender::

    blender -b --factory-startup --python tools/build_models.py

Every entry of ``library_content.MODELS`` is one mesh object at real size, standing on z = 0,
with finishes from ``finishes.blend`` in its material slots. Sizes below are millimetres.

Faces next to a rounded edge get a narrow extra row of points, so flat faces shade flat
without custom normals.
"""

from __future__ import annotations

import math
import sys
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for folder in (str(ROOT / "addon"), str(Path(__file__).resolve().parent)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

import library_content as content  # noqa: E402

Point2 = tuple[float, float]
AROUND = 96
EDGE_STEPS = 6
SUPPORT = 0.12


class Shell:
    """Points and faces of one model, in millimetres."""

    def __init__(self) -> None:
        self.points: list[tuple[float, float, float]] = []
        self.faces: list[tuple[int, ...]] = []
        self.slots: list[int] = []

    def add(
        self, points: Iterable[tuple[float, float, float]], faces: Iterable[tuple[int, ...]],
        slot: int = 0,
    ) -> None:
        start = len(self.points)
        self.points += points
        for face in faces:
            self.faces.append(tuple(start + index for index in face))
            self.slots.append(slot)

    def move(
        self, other: Shell, offset: tuple[float, float, float] = (0.0, 0.0, 0.0), tilt: float = 0.0,
        turn: float = 0.0,
    ) -> None:
        """Add ``other``: tilted about X, turned about Z, then moved (degrees and mm)."""
        a, b = math.radians(tilt), math.radians(turn)
        placed = []
        for x, y, z in other.points:
            y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
            x, y = x * math.cos(b) - y * math.sin(b), x * math.sin(b) + y * math.cos(b)
            placed.append((x + offset[0], y + offset[1], z + offset[2]))
        start = len(self.points)
        self.points += placed
        self.faces += [tuple(start + index for index in face) for face in other.faces]
        self.slots += other.slots


def rounded(corners: list[tuple[float, float, float]], closed: bool = False) -> list[Point2]:
    """A polyline of (x, y, radius) corners with every corner replaced by an arc."""
    result: list[Point2] = []
    count = len(corners)
    for index, (x, y, radius) in enumerate(corners):
        if radius <= 0.0 or (not closed and index in (0, count - 1)):
            result.append((x, y))
            continue
        before, after = corners[index - 1], corners[(index + 1) % count]
        first = _unit(before[0] - x, before[1] - y)
        second = _unit(after[0] - x, after[1] - y)
        half = math.acos(max(-1.0, min(1.0, first[0] * second[0] + first[1] * second[1]))) / 2.0
        reach = radius / math.tan(half)
        bisector = _unit(first[0] + second[0], first[1] + second[1])
        centre = (
            x + bisector[0] * radius / math.sin(half), y + bisector[1] * radius / math.sin(half)
        )
        start = (x + first[0] * reach, y + first[1] * reach)
        end = (x + second[0] * reach, y + second[1] * reach)
        angle = math.atan2(start[1] - centre[1], start[0] - centre[0])
        sweep = math.atan2(end[1] - centre[1], end[0] - centre[0]) - angle
        sweep = (sweep + math.pi) % (2.0 * math.pi) - math.pi
        support = radius * SUPPORT
        result.append((start[0] + first[0] * support, start[1] + first[1] * support))
        steps = max(EDGE_STEPS, int(abs(sweep) * radius / 4.0))
        for step in range(steps + 1):
            turn = angle + sweep * step / steps
            result.append(
                (centre[0] + radius * math.cos(turn), centre[1] + radius * math.sin(turn))
            )
        result.append((end[0] + second[0] * support, end[1] + second[1] * support))
    return result


def _unit(x: float, y: float) -> Point2:
    length = math.hypot(x, y) or 1.0
    return (x / length, y / length)


def lathe(
    shell: Shell, profile: list[Point2], slot: int = 0, around: int = AROUND, closed: bool = False,
) -> None:
    """Turn a profile of (radius, height) points, listed from the bottom up on the outside."""
    points: list[tuple[float, float, float]] = []
    rows: list[list[int]] = []
    for radius, height in profile:
        if radius < 1.0e-6:
            rows.append([len(points)] * around)
            points.append((0.0, 0.0, height))
            continue
        rows.append(list(range(len(points), len(points) + around)))
        for step in range(around):
            angle = 2.0 * math.pi * step / around
            points.append((radius * math.cos(angle), radius * math.sin(angle), height))
    faces = []
    pairs = list(zip(rows, rows[1:], strict=False))
    if closed:
        pairs.append((rows[-1], rows[0]))
    for lower, upper in pairs:
        for step in range(around):
            after = (step + 1) % around
            face = (lower[step], lower[after], upper[after], upper[step])
            unique = tuple(dict.fromkeys(face))
            if len(unique) >= 3:
                faces.append(unique)
    shell.add(points, faces, slot)


def drum(
    radius: float, height: float, edge: float, base: float = 0.0
) -> list[tuple[float, float, float]]:
    """The corners of a solid round block."""
    return [
        (0.0, base, 0.0), (radius, base, edge), (radius, base + height, edge),
        (0.0, base + height, 0.0),
    ]


def plate(
    shell: Shell, size: tuple[float, float, float], corner: float, edge: float, slot: int = 0,
    base: float = 0.0, centre: Point2 = (0.0, 0.0),
) -> None:
    """A block (width, depth, height) with rounded corners seen from above and rounded edges."""
    width, depth, height = size
    edge = min(edge, height / 2.0 - 1.0e-3)
    side = rounded(
        [(-1.0e3, 0.0, 0.0), (0.0, 0.0, edge), (0.0, height, edge), (-1.0e3, height, 0.0)]
    )[1:-1]
    rows: list[list[tuple[float, float, float]]] = []
    for inset, z in side:
        # ``inset`` is 0 at the side of the block and negative towards the middle.
        radius = max(corner + inset, 0.02)
        half_width, half_depth = width / 2.0 + inset - radius, depth / 2.0 + inset - radius
        row = []
        for index, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            steps = max(EDGE_STEPS, int(corner / 1.5))
            for step in range(steps + 1):
                angle = math.pi / 2.0 * (index + step / steps)
                row.append(
                    (
                        centre[0] + sx * half_width + radius * math.cos(angle),
                        centre[1] + sy * half_depth + radius * math.sin(angle),
                        base + z,
                    )
                )
        rows.append(row)
    around = len(rows[0])
    points = [point for row in rows for point in row]
    faces: list[tuple[int, ...]] = [tuple(reversed(range(around)))]
    for index in range(len(rows) - 1):
        for step in range(around):
            after = (step + 1) % around
            lower, upper = index * around, (index + 1) * around
            faces.append((lower + step, lower + after, upper + after, upper + step))
    top = (len(rows) - 1) * around
    faces.append(tuple(range(top, top + around)))
    shell.add(points, faces, slot)


def extrude(
    shell: Shell, outline: list[Point2], depth: float, edge: float, slot: int = 0
) -> None:
    """A flat shape (x, z), listed anticlockwise seen from the front, pushed back along y."""
    count = len(outline)
    normals = []
    for index in range(count):
        before, after = outline[index - 1], outline[(index + 1) % count]
        along = _unit(after[0] - before[0], after[1] - before[1])
        normals.append((along[1], -along[0]))
    side = rounded(
        [(-9.0, 0.0, 0.0), (0.0, 0.0, edge), (0.0, depth, edge), (-9.0, depth, 0.0)]
    )[1:-1]
    points = []
    for inset, y in side:
        for (x, z), normal in zip(outline, normals, strict=True):
            points.append((x + normal[0] * inset, y - depth / 2.0, z + normal[1] * inset))
    faces: list[tuple[int, ...]] = [tuple(range(count))]
    for row in range(len(side) - 1):
        for step in range(count):
            after = (step + 1) % count
            lower, upper = row * count, (row + 1) * count
            faces.append((lower + after, lower + step, upper + step, upper + after))
    top = (len(side) - 1) * count
    faces.append(tuple(reversed(range(top, top + count))))
    shell.add(points, faces, slot)


def pipe(shell: Shell, path: list[tuple[float, float]], radii: Point2, slot: int = 0) -> None:
    """An oval bar along a path in the x-z plane; ``radii`` are (across the path, along y)."""
    around = 24
    points = []
    for index, (x, z) in enumerate(path):
        before, after = path[max(index - 1, 0)], path[min(index + 1, len(path) - 1)]
        along = _unit(after[0] - before[0], after[1] - before[1])
        for step in range(around):
            angle = 2.0 * math.pi * step / around
            across = radii[0] * math.cos(angle)
            points.append(
                (x + along[1] * across, radii[1] * math.sin(angle), z - along[0] * across)
            )
    faces = []
    for row in range(len(path) - 1):
        for step in range(around):
            after = (step + 1) % around
            lower, upper = row * around, (row + 1) * around
            faces.append((lower + step, lower + after, upper + after, upper + step))
    shell.add(points, faces, slot)


# ---------------------------------------------------------------------------
# Shapes


def cube() -> Shell:
    shell = Shell()
    plate(shell, (100.0, 100.0, 100.0), 2.0, 2.0)
    return shell


def rounded_cube() -> Shell:
    shell = Shell()
    plate(shell, (100.0, 100.0, 100.0), 15.0, 15.0)
    return shell


def _ball(radius: float, first: float = -90.0) -> list[Point2]:
    angles = [math.radians(first + (90.0 - first) * step / 48.0) for step in range(49)]
    points = [(radius * math.cos(a), radius + radius * math.sin(a)) for a in angles]
    points[-1] = (0.0, 2.0 * radius)
    if first <= -90.0:
        points[0] = (0.0, 0.0)
    return points


def sphere() -> Shell:
    shell = Shell()
    lathe(shell, _ball(50.0))
    return shell


def half_sphere() -> Shell:
    shell = Shell()
    dome = [(radius, height - 50.0) for radius, height in _ball(50.0, 2.5)]
    lathe(shell, [*rounded([(0.0, 0.0, 0.0), (50.0, 0.0, 1.0), (50.0, 2.2, 0.0)]), *dome[1:]])
    return shell


def cylinder() -> Shell:
    shell = Shell()
    lathe(shell, rounded(drum(50.0, 100.0, 2.0)))
    return shell


def capsule() -> Shell:
    shell = Shell()
    ball = _ball(25.0)
    lathe(shell, [*ball[:25], *[(radius, height + 60.0) for radius, height in ball[24:]]])
    return shell


def cone() -> Shell:
    shell = Shell()
    lathe(shell, rounded([(0.0, 0.0, 0.0), (50.0, 0.0, 1.5), (1.2, 108.0, 1.0), (0.0, 109.0, 0.0)]))
    return shell


def ring() -> Shell:
    shell = Shell()
    circle = [2.0 * math.pi * step / 48.0 for step in range(48)]
    lathe(shell, [(38.0 + 12.0 * math.cos(a), 12.0 + 12.0 * math.sin(a)) for a in circle],
          closed=True)
    return shell


def disc() -> Shell:
    shell = Shell()
    lathe(shell, rounded(drum(50.0, 10.0, 1.0)))
    return shell


def tube() -> Shell:
    shell = Shell()
    wall = [(44.0, 0.0, 1.0), (50.0, 0.0, 1.0), (50.0, 100.0, 1.0), (44.0, 100.0, 1.0)]
    lathe(shell, rounded(wall, closed=True), closed=True)
    return shell


# ---------------------------------------------------------------------------
# Stands


def round_stand() -> Shell:
    shell = Shell()
    lathe(shell, rounded(drum(150.0, 40.0, 2.0)), around=160)
    return shell


def tall_round_stand() -> Shell:
    shell = Shell()
    lathe(shell, rounded(drum(80.0, 180.0, 2.0)), around=128)
    return shell


def square_stand() -> Shell:
    shell = Shell()
    plate(shell, (280.0, 280.0, 40.0), 2.0, 2.0)
    return shell


def tall_square_stand() -> Shell:
    shell = Shell()
    plate(shell, (160.0, 160.0, 240.0), 2.0, 2.0)
    return shell


def round_steps() -> Shell:
    shell = Shell()
    corners = [
        (0.0, 0.0, 0.0), (180.0, 0.0, 2.0), (180.0, 30.0, 2.0), (130.0, 30.0, 0.5),
        (130.0, 60.0, 2.0), (80.0, 60.0, 0.5), (80.0, 90.0, 2.0), (0.0, 90.0, 0.0),
    ]
    lathe(shell, rounded(corners), around=160)
    return shell


def stairs() -> Shell:
    shell = Shell()
    for index in range(3):
        height = 50.0 * (index + 1)
        plate(shell, (360.0, 100.0, height), 1.5, 1.5, centre=(0.0, 100.0 * index - 100.0))
    return shell


def three_stands() -> Shell:
    shell = Shell()
    for radius, height, x, y in (
        (80.0, 60.0, 0.0, -70.0), (65.0, 120.0, -115.0, 55.0), (55.0, 190.0, 85.0, 75.0),
    ):
        part = Shell()
        lathe(part, rounded(drum(radius, height, 2.0)), around=128)
        shell.move(part, (x, y, 0.0))
    return shell


def arch() -> Shell:
    shell = Shell()
    outer, inner, straight = 110.0, 62.0, 190.0
    turns = [math.pi * step / 48.0 for step in range(49)]
    outline = [(-inner, 0.0), (-outer, 0.0)][::-1]
    outline += [(inner * -math.cos(a), straight + inner * math.sin(a)) for a in turns]
    outline += [(inner, 0.0), (outer, 0.0)]
    outline += [(outer * math.cos(a), straight + outer * math.sin(a)) for a in turns]
    extrude(shell, outline, 70.0, 1.5)
    return shell


def wood_block() -> Shell:
    shell = Shell()
    plate(shell, (180.0, 180.0, 60.0), 3.0, 2.0)
    return shell


def glass_block() -> Shell:
    shell = Shell()
    plate(shell, (160.0, 160.0, 50.0), 2.0, 1.5)
    return shell


def clear_riser() -> Shell:
    shell = Shell()
    corners = [
        (-110.0, 0.0, 0.0), (-106.0, 0.0, 0.0), (-106.0, 96.0, 6.0), (106.0, 96.0, 6.0),
        (106.0, 0.0, 0.0), (110.0, 0.0, 0.0), (110.0, 100.0, 10.0), (-110.0, 100.0, 10.0),
    ]
    extrude(shell, rounded(corners, closed=True), 120.0, 0.6)
    return shell


def turntable() -> Shell:
    shell = Shell()
    lathe(shell, rounded(drum(130.0, 14.0, 1.5, base=12.0)), 0, 160)
    lathe(shell, rounded(drum(105.0, 12.5, 1.0)), 1, 128)
    return shell


# ---------------------------------------------------------------------------
# Props


def mug() -> Shell:
    shell = Shell()
    lathe(shell, rounded([
        (0.0, 3.0, 0.0), (28.0, 3.0, 1.0), (29.0, 0.0, 1.0), (32.0, 0.0, 1.0), (41.0, 7.0, 9.0),
        (41.0, 95.0, 1.7), (37.0, 95.0, 1.7), (37.0, 6.0, 12.0), (0.0, 6.0, 0.0),
    ]))
    turns = [math.radians(100.0 - 200.0 * step / 32.0) for step in range(33)]
    pipe(shell, [(44.0 + 27.0 * math.cos(a), 50.0 + 29.0 * math.sin(a)) for a in turns], (3.6, 6.0))
    return shell


def drinking_glass() -> Shell:
    shell = Shell()
    lathe(shell, rounded([
        (0.0, 0.0, 0.0), (30.0, 0.0, 3.0), (37.0, 120.0, 0.8), (35.0, 120.0, 0.8),
        (28.0, 11.0, 6.0), (0.0, 11.0, 0.0),
    ]))
    return shell


def bowl() -> Shell:
    shell = Shell()
    lathe(shell, rounded([
        (0.0, 3.0, 0.0), (30.0, 3.0, 1.0), (31.0, 0.0, 1.0), (35.0, 0.0, 1.0), (64.0, 14.0, 40.0),
        (75.0, 66.0, 1.5), (71.0, 66.0, 1.5), (59.0, 15.0, 36.0), (0.0, 8.0, 0.0),
    ]))
    return shell


def plate_dish() -> Shell:
    shell = Shell()
    lathe(shell, rounded([
        (0.0, 3.0, 0.0), (72.0, 3.0, 1.0), (73.0, 0.0, 1.0), (78.0, 0.0, 1.5), (98.0, 9.0, 12.0),
        (130.0, 21.0, 1.6), (129.0, 24.5, 1.6), (96.0, 13.0, 12.0), (82.0, 7.0, 10.0),
        (0.0, 7.0, 0.0),
    ]), around=160)
    return shell


def vase() -> Shell:
    shell = Shell()
    lathe(shell, rounded([
        (0.0, 0.0, 0.0), (36.0, 0.0, 4.0), (62.0, 78.0, 55.0), (22.0, 158.0, 38.0),
        (27.0, 220.0, 1.6), (23.0, 220.0, 1.6), (18.0, 158.0, 34.0), (18.0, 120.0, 0.0),
        (0.0, 120.0, 0.0),
    ]))
    return shell


def drink_can() -> Shell:
    shell = Shell()
    lathe(shell, rounded([
        (0.0, 8.0, 0.0), (20.0, 5.0, 12.0), (24.0, 0.0, 1.2), (26.0, 0.0, 1.2), (33.0, 11.0, 6.0),
        (33.0, 101.0, 6.0), (26.5, 111.0, 2.0), (27.5, 115.0, 0.7), (25.6, 115.0, 0.7),
        (24.5, 109.0, 1.0), (0.0, 109.0, 0.0),
    ]))
    lever = Shell()
    plate(lever, (15.0, 24.0, 1.2), 7.0, 0.5)
    shell.move(lever, (0.0, -4.0, 109.2))
    return shell


def water_bottle() -> Shell:
    shell = Shell()
    lathe(shell, rounded([
        (0.0, 0.0, 0.0), (36.0, 0.0, 3.0), (36.0, 178.0, 26.0), (22.0, 206.0, 12.0),
        (22.0, 212.0, 0.0), (0.0, 212.0, 0.0),
    ]))
    lathe(shell, rounded(drum(24.0, 43.0, 2.5, base=212.0)), 1)
    return shell


def cosmetic_bottle() -> Shell:
    shell = Shell()
    lathe(shell, rounded([
        (0.0, 0.0, 0.0), (23.0, 0.0, 3.0), (23.0, 112.0, 5.0), (12.0, 116.0, 1.5),
        (12.0, 119.0, 0.0), (0.0, 119.0, 0.0),
    ]))
    lathe(shell, rounded(drum(15.0, 46.0, 1.2, base=118.5)), 1)
    return shell


def cream_jar() -> Shell:
    shell = Shell()
    lathe(shell, rounded([
        (0.0, 0.0, 0.0), (33.0, 0.0, 5.0), (33.0, 33.0, 2.0), (0.0, 33.0, 0.0),
    ]))
    lathe(shell, rounded(drum(34.0, 18.5, 1.6, base=33.5)), 1)
    return shell


def carton() -> Shell:
    shell = Shell()
    plate(shell, (90.0, 60.0, 160.0), 0.5, 0.5)
    return shell


def _slab_device(size: tuple[float, float, float], corner: float, border: float) -> Shell:
    shell = Shell()
    width, depth, height = size
    plate(shell, size, corner, height * 0.42)
    screen = (width - 2.0 * border, depth - 2.0 * border, 0.5)
    plate(shell, screen, max(corner - border, 1.0), 0.15, 1, base=height - 0.38)
    return shell


def phone() -> Shell:
    return _slab_device((72.0, 148.0, 8.0), 11.0, 2.6)


def tablet() -> Shell:
    return _slab_device((178.0, 248.0, 6.0), 14.0, 5.0)


def laptop() -> Shell:
    shell = Shell()
    plate(shell, (304.0, 212.0, 11.0), 10.0, 2.6, base=1.0)
    for row in range(5):
        for column in range(13):
            wide = row == 4 and column in range(4, 9)
            if wide and column != 6:
                continue
            key = (100.0 if wide else 17.0, 16.0, 0.9)
            place = (-122.4 + 20.4 * column, 72.0 - 20.0 * row)
            plate(shell, key, 2.0, 0.3, 2, base=11.7, centre=place)
    plate(shell, (110.0, 62.0, 0.5), 4.0, 0.15, 0, base=11.72, centre=(0.0, -62.0))
    lid = Shell()
    # Built lying on its back, hinge along y = 0, then lifted to 110 degrees.
    plate(lid, (304.0, 206.0, 5.0), 10.0, 1.6, centre=(0.0, 103.0))
    plate(lid, (292.0, 190.0, 0.5), 5.0, 0.15, 1, base=4.7, centre=(0.0, 104.0))
    shell.move(lid, (0.0, 104.0, 12.6), tilt=70.0)
    return shell


def card() -> Shell:
    shell = Shell()
    plate(shell, (85.6, 54.0, 0.8), 3.2, 0.2)
    return shell


def notebook() -> Shell:
    shell = Shell()
    plate(shell, (148.0, 210.0, 14.0), 6.0, 1.2, 0)
    pages = Shell()
    # The pages show between the covers on three sides.
    plate(pages, (147.0, 211.2, 11.0), 5.0, 0.3, 1, base=1.5, centre=(1.2, 0.0))
    shell.move(pages)
    return shell


def books() -> Shell:
    shell = Shell()
    base = 0.0
    for slot, width, depth, height, turn in (
        (0, 170.0, 240.0, 28.0, 3.0), (1, 150.0, 220.0, 22.0, -6.0), (2, 135.0, 200.0, 18.0, 9.0),
    ):
        book = Shell()
        plate(book, (width, depth, 2.6), 1.0, 0.6, slot)
        plate(book, (width, depth, 2.6), 1.0, 0.6, slot, base=height - 2.6)
        spine = (4.0, depth, height - 1.0)
        plate(book, spine, 1.0, 0.6, slot, base=0.5, centre=(2.0 - width / 2.0, 0.0))
        pages = (width - 6.0, depth - 8.0, height - 5.0)
        plate(book, pages, 0.3, 0.2, 3, base=2.5, centre=(-1.0, 0.0))
        shell.move(book, (0.0, 0.0, base), turn=turn)
        base += height
    return shell


def pencil() -> Shell:
    upright = Shell()
    lathe(upright, [(0.0, 0.0), (3.9, 0.0), (4.0, 0.2), (4.0, 156.0)], 0, 6)
    lathe(upright, [(3.9, 155.5), (1.1, 170.0)], 1, 48)
    lathe(upright, [(1.1, 170.0), (0.35, 174.0), (0.0, 174.4)], 2, 48)
    shell = Shell()
    # Lying on one of its six sides, along x.
    shell.move(upright, tilt=90.0)
    points = shell.points
    shell.points = [(-y - 87.0, x, z) for x, y, z in points]
    low = min(z for _x, _y, z in shell.points)
    shell.points = [(x, y, z - low) for x, y, z in shell.points]
    return shell


def pebbles() -> Shell:
    shell = Shell()
    for index, (x, y, width, depth, height, turn) in enumerate((
        (0.0, 0.0, 62.0, 46.0, 24.0, 20.0), (-54.0, -26.0, 40.0, 31.0, 17.0, -35.0),
        (44.0, -36.0, 32.0, 25.0, 14.0, 65.0),
    )):
        stone = Shell()
        lathe(stone, _ball(0.5), around=64)
        shaped = []
        for px, py, pz in stone.points:
            up = pz - 0.5
            # Flatter below, a little lopsided, different on every stone.
            lump = 1.0 + 0.07 * math.sin(3.1 * px + index) + 0.06 * math.cos(4.2 * py - index)
            shaped.append(
                (px * width * lump, py * depth * lump, (up * (0.75 if up < 0.0 else 1.0)) * height)
            )
        low = min(z for _x, _y, z in shaped)
        stone.points = [(px, py, pz - low) for px, py, pz in shaped]
        shell.move(stone, (x, y, 0.0), turn=turn)
    return shell


SHAPES: dict[str, Callable[[], Shell]] = {
    "Cube": cube,
    "Rounded Cube": rounded_cube,
    "Sphere": sphere,
    "Half Sphere": half_sphere,
    "Cylinder": cylinder,
    "Capsule": capsule,
    "Cone": cone,
    "Ring": ring,
    "Disc": disc,
    "Tube": tube,
    "Round Stand": round_stand,
    "Tall Round Stand": tall_round_stand,
    "Square Stand": square_stand,
    "Tall Square Stand": tall_square_stand,
    "Round Steps": round_steps,
    "Stairs": stairs,
    "Three Stands": three_stands,
    "Arch": arch,
    "Wood Block": wood_block,
    "Glass Block": glass_block,
    "Clear Riser": clear_riser,
    "Turntable": turntable,
    "Mug": mug,
    "Drinking Glass": drinking_glass,
    "Bowl": bowl,
    "Plate": plate_dish,
    "Vase": vase,
    "Drink Can": drink_can,
    "Water Bottle": water_bottle,
    "Cosmetic Bottle": cosmetic_bottle,
    "Cream Jar": cream_jar,
    "Carton": carton,
    "Phone": phone,
    "Tablet": tablet,
    "Laptop": laptop,
    "Card": card,
    "Notebook": notebook,
    "Books": books,
    "Pencil": pencil,
    "Pebbles": pebbles,
}

# Sharper than this between two faces is an edge, not a curve.
SHARP_ANGLE = 32.0


def build_object(bpy: Any, spec: content.Model, materials: dict[str, Any]) -> Any:
    shell = SHAPES[spec.name]()
    mesh = bpy.data.meshes.new(spec.name)
    mesh.from_pydata([(x / 1e3, y / 1e3, z / 1e3) for x, y, z in shell.points], [], shell.faces)
    for finish in spec.finishes:
        mesh.materials.append(materials[finish])
    mesh.polygons.foreach_set("material_index", shell.slots)
    mesh.shade_smooth()
    mesh.set_sharp_from_angle(angle=math.radians(SHARP_ANGLE))
    if mesh.validate(verbose=True):
        raise RuntimeError(f"{spec.name}: the mesh has broken faces")
    item = bpy.data.objects.new(spec.name, mesh)
    bpy.context.scene.collection.objects.link(item)
    return item


def load_finishes(bpy: Any, folder: Path) -> dict[str, Any]:
    """The finishes the models use, by id. They stay ordinary materials, not second assets."""
    from plinth.core import finishes

    wanted = sorted({finish for spec in content.MODELS for finish in spec.finishes})
    names = [finishes.FINISH_LIBRARY_BY_ID[finish].name for finish in wanted]
    with bpy.data.libraries.load(str(folder / "finishes.blend"), link=False) as (_have, get):
        get.materials = list(names)
    result = dict(zip(wanted, get.materials, strict=True))
    for material in result.values():
        material.asset_clear()
        material.use_fake_user = False
    return result


def render_previews(bpy: Any, items: list[tuple[Any, Path]]) -> None:
    """Each model on a light grey sweep, lit like the Two Softboxes environment."""
    from build_backplates import Set
    from build_environments import PREVIEW_SIZE, _render
    from mathutils import Vector

    film = Set.__new__(Set)
    film.bpy, film.scene = bpy, bpy.context.scene
    film.world("#FFFFFF", 0.4)
    film.sweep(film.material("#A6A8AB"), depth=6.0, radius=3.0)
    lamps = [film.lamp((0.0, 0.0, 1.0), (0.0, 0.0, 0.0), 1.0, 1.0) for _index in range(2)]
    film.camera(lens=85.0)
    camera = film.scene.camera
    camera.data.clip_start = 0.001
    for item, _path in items:
        item.hide_render = True
    for item, path in items:
        item.hide_render = False
        corners = [Vector(corner) for corner in item.bound_box]
        centre = sum(corners, Vector()) / 8.0
        radius = max((corner - centre).length for corner in corners)
        view = Vector((0.42, -1.0, 0.5)).normalized()
        camera.location = centre + view * radius * 5.4
        film.aim(camera, tuple(centre))
        for lamp, side, power in zip(lamps, (-1.0, 1.0), (17.0, 6.0), strict=True):
            lamp.location = centre + Vector((side * 3.0, -1.6, 3.4)) * radius
            lamp.data.size = 2.6 * radius
            lamp.data.energy = power * radius * radius * 9.0
            film.aim(lamp, tuple(centre))
        # Glass that shares its bottom face with the floor renders black.
        item.location.z = 0.004 * radius
        _render(bpy, film.scene, (PREVIEW_SIZE, PREVIEW_SIZE), 48, path, "PNG")
        item.location.z = 0.0
        item.hide_render = True
    for item, _path in items:
        item.hide_render = False
    keep = {item for item, _path in items}
    for extra in [item for item in bpy.data.objects if item not in keep]:
        bpy.data.objects.remove(extra)


def build(bpy: Any, output_dir: Path, thumbnails: Path) -> None:
    from build_environments import file_stem, mark_asset, set_preview
    from build_finish_types import clear_file, save_clean
    from plinth.core import catalog

    thumbnails.mkdir(parents=True, exist_ok=True)
    clear_file(bpy)
    materials = load_finishes(bpy, ROOT / "addon" / "plinth" / "assets")
    items = [
        (build_object(bpy, spec, materials), thumbnails / f"{file_stem(spec.name)}.png")
        for spec in content.MODELS
    ]
    render_previews(bpy, items)
    bpy.context.scene.world = None
    bpy.data.orphans_purge(do_recursive=True)
    for spec, (item, path) in zip(content.MODELS, items, strict=True):
        item[catalog.KEY_ASSET_KIND] = catalog.KIND_MODEL
        family = catalog.MODEL_UUIDS[spec.family]
        mark_asset(item, spec, family, ("model", spec.family.lower()))
        set_preview(bpy, item, path)
        # Assets need no scene; without one they are not on top of each other either.
        bpy.context.scene.collection.objects.unlink(item)
        item.use_fake_user = True
    save_clean(bpy, output_dir / "models.blend")


def main() -> int:
    import bpy
    from build_finish_types import _cli_args, _option

    output_dir = Path(
        _option(_cli_args(), "--output-dir", str(ROOT / "addon" / "plinth" / "assets"))
    )
    with tempfile.TemporaryDirectory() as folder:
        build(bpy, output_dir, Path(_option(_cli_args(), "--preview-dir", folder)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

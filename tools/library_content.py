# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the Library's Colours, Environments, Backplates and Models sections contain.

Pure data, no Blender: the ``build_*`` tools turn it into asset ``.blend`` files and
``tools/gen_library_sources.py`` writes the source and licence of every item to
``addon/plinth/assets/LIBRARY_SOURCES.md``. Every item is CC0-1.0, so a picture made with it
has no strings attached.
"""

from __future__ import annotations

from dataclasses import dataclass, field

LICENCE = "CC0-1.0"
PLINTH_AUTHOR = "Plinth contributors"
POLY_HAVEN_AUTHOR = "Greg Zaal (Poly Haven)"
SELF_MADE = "Self-made"


@dataclass(frozen=True)
class Item:
    """What every library item records about itself."""

    name: str
    family: str
    description: str
    author: str = PLINTH_AUTHOR
    source: str = SELF_MADE
    licence: str = LICENCE


# ---------------------------------------------------------------------------
# Colours


@dataclass(frozen=True)
class Colour(Item):
    hex: str = "#FFFFFF"


def _colours() -> tuple[Colour, ...]:
    """Everyday product colours under plain names. Not from RAL, Pantone or any other chart."""
    families: dict[str, tuple[tuple[str, str], ...]] = {
        "Neutrals": (
            ("White", "#F4F4F2"),
            ("Soft White", "#E8E7E3"),
            ("Light Grey", "#CDCFD0"),
            ("Silver Grey", "#AFB2B4"),
            ("Mid Grey", "#888B8E"),
            ("Slate Grey", "#62666A"),
            ("Dark Grey", "#3E4144"),
            ("Charcoal", "#292B2D"),
            ("Soft Black", "#17181A"),
            ("Black", "#0B0B0C"),
        ),
        "Warm neutrals": (
            ("Ivory", "#F1EADB"),
            ("Bone", "#E3D9C6"),
            ("Sand", "#D2BFA1"),
            ("Stone", "#B5A894"),
            ("Taupe", "#8F8072"),
            ("Clay", "#A77B5F"),
            ("Mocha", "#6B5142"),
            ("Espresso", "#3B2C25"),
        ),
        "Reds & pinks": (
            ("Bright Red", "#D3262B"),
            ("Deep Red", "#9A1B22"),
            ("Burgundy", "#5E1522"),
            ("Coral", "#F0695A"),
            ("Hot Pink", "#DE3C82"),
            ("Rose", "#D77F88"),
            ("Dusty Pink", "#C99A9A"),
            ("Blush", "#F0C6C0"),
        ),
        "Oranges & yellows": (
            ("Bright Orange", "#F56A15"),
            ("Burnt Orange", "#BF4E1C"),
            ("Terracotta", "#B4583A"),
            ("Apricot", "#F5A56C"),
            ("Amber", "#EE9C1F"),
            ("Bright Yellow", "#F5C21E"),
            ("Lemon", "#F3DF50"),
            ("Mustard", "#C2962C"),
            ("Buttercream", "#F5E3AC"),
        ),
        "Greens": (
            ("Lime", "#A3CA3B"),
            ("Leaf Green", "#4BA043"),
            ("Emerald", "#137D5A"),
            ("Forest Green", "#1F4B35"),
            ("Olive", "#6E7039"),
            ("Sage", "#A3B08B"),
            ("Mint", "#AFDCC5"),
        ),
        "Blues": (
            ("Powder Blue", "#C4D9E5"),
            ("Sky Blue", "#8CC4E5"),
            ("Turquoise", "#3DBBBC"),
            ("Teal", "#148585"),
            ("Petrol", "#134E5C"),
            ("Bright Blue", "#206DD0"),
            ("Royal Blue", "#1F40A2"),
            ("Slate Blue", "#4F6988"),
            ("Navy", "#15223D"),
        ),
        "Purples": (
            ("Lavender", "#C9BDE4"),
            ("Lilac", "#B29CC6"),
            ("Mauve", "#9A7B93"),
            ("Violet", "#6B40A3"),
            ("Plum", "#5A2B54"),
            ("Aubergine", "#351B3B"),
        ),
    }
    return tuple(
        Colour(name=name, family=family, description=f"{name}, {value}", hex=value)
        for family, colours in families.items()
        for name, value in colours
    )


COLOURS = _colours()

# ---------------------------------------------------------------------------
# Environments


@dataclass(frozen=True)
class Panel:
    """A light panel in a studio room, in metres. The product is at the origin.

    -Y is the camera side, +X is on the right of the picture and +Z is up.
    """

    position: tuple[float, float, float]
    size: tuple[float, float]
    brightness: float
    colour: tuple[float, float, float] = (1.0, 1.0, 1.0)
    shape: str = "rectangle"  # rectangle, ring, or window (panes with bars between)
    softness: float = 0.06  # width of the soft edge, as a part of half the panel
    hotspot: float = 0.35  # how much the middle is brighter than the edge
    panes: tuple[int, int] = (1, 1)
    faces: tuple[float, float, float] = (0.0, 0.0, 0.0)  # the point the panel is aimed at


@dataclass(frozen=True)
class Room:
    """The room around the panels: half width, half depth, floor and ceiling height."""

    half_width: float = 4.0
    half_depth: float = 4.0
    floor: float = -1.1
    ceiling: float = 3.0
    walls: tuple[float, float, float] = (0.45, 0.45, 0.45)
    ground: tuple[float, float, float] = (0.3, 0.3, 0.3)
    top: tuple[float, float, float] = (0.4, 0.4, 0.4)
    ambient: float = 0.25


@dataclass(frozen=True)
class Environment(Item):
    """An HDRI. Exactly one of ``panels``, ``gradient``, ``sky`` and ``bundled`` is used."""

    panels: tuple[Panel, ...] = ()
    room: Room = field(default_factory=Room)
    # Brightness from straight down to straight up.
    gradient: tuple[tuple[float, float], ...] = ()
    # Sun height and turn in degrees, dust, and how many times more light falls on a flat floor
    # from the sun than from the sky (0 hides the sun).
    sky: tuple[float, float, float, float] | None = None
    # One of the CC0 HDRIs that Blender ships in datafiles/studiolights/world.
    bundled: str = ""


_DARK = Room(
    walls=(0.08, 0.08, 0.085), ground=(0.06, 0.06, 0.065), top=(0.05, 0.05, 0.05), ambient=0.05
)
_GREY = Room()
_WHITE = Room(
    walls=(0.82, 0.82, 0.82), ground=(0.7, 0.7, 0.7), top=(0.8, 0.8, 0.8), ambient=0.6
)
_WARM = (1.0, 0.78, 0.55)
_COOL = (0.62, 0.8, 1.0)
_DAYLIGHT = (0.9, 0.96, 1.0)


def _poly_haven(asset: str) -> dict[str, str]:
    return {
        "author": POLY_HAVEN_AUTHOR,
        "source": f"https://polyhaven.com/a/{asset} (1K copy that ships with Blender)",
    }


ENVIRONMENTS: tuple[Environment, ...] = (
    Environment(
        "Overhead Softbox",
        "Studio",
        "One big softbox above the product. Soft, even light with gentle shadows",
        panels=(Panel((0.0, -0.4, 2.3), (3.2, 2.2), 9.0),),
    ),
    Environment(
        "Two Softboxes",
        "Studio",
        "A softbox on each side of the camera. A safe start for most products",
        panels=(
            Panel((-2.2, -1.9, 1.3), (1.4, 1.9), 10.0),
            Panel((2.3, -1.7, 1.1), (1.4, 1.9), 5.5),
            Panel((0.0, 0.6, 2.7), (1.6, 1.0), 3.0),
        ),
    ),
    Environment(
        "Three-Point Studio",
        "Studio",
        "Key light from the left, soft fill from the right and a rim light behind",
        panels=(
            Panel((-2.1, -1.7, 1.7), (1.3, 1.3), 16.0),
            Panel((2.8, -1.5, 0.8), (2.0, 2.2), 2.4),
            Panel((1.5, 2.6, 1.5), (0.5, 1.8), 14.0),
        ),
        room=Room(walls=(0.2, 0.2, 0.2), ground=(0.16, 0.16, 0.16), top=(0.14, 0.14, 0.14)),
    ),
    Environment(
        "Strip Lights",
        "Studio",
        "Two tall strips in a dark studio. Draws clean lines down glossy and metal parts",
        panels=(
            Panel((-2.0, 0.3, 0.7), (0.45, 3.0), 18.0, hotspot=0.15),
            Panel((2.0, 0.3, 0.7), (0.45, 3.0), 18.0, hotspot=0.15),
            Panel((0.0, -0.2, 2.8), (1.6, 0.6), 4.0),
        ),
        room=_DARK,
    ),
    Environment(
        "Long Overhead Strip",
        "Studio",
        "One long strip above, front to back. Shows off curved surfaces and body lines",
        panels=(
            Panel((0.0, 0.0, 2.2), (0.7, 5.4), 16.0, hotspot=0.1),
            Panel((-3.4, -1.0, 0.3), (0.5, 1.6), 2.0),
        ),
        room=_DARK,
    ),
    Environment(
        "Light Tent",
        "Studio",
        "White on every side with two thin black cards, so shiny edges stay visible",
        panels=(
            Panel((0.0, 0.0, 2.6), (4.0, 4.0), 3.2, hotspot=0.1),
            Panel((-2.8, 0.2, 0.7), (3.0, 3.0), 2.6, hotspot=0.1),
            Panel((2.8, 0.2, 0.7), (3.0, 3.0), 2.6, hotspot=0.1),
            Panel((-1.6, 1.3, 0.5), (0.22, 3.0), 0.0, softness=0.3),
            Panel((1.6, 1.3, 0.5), (0.22, 3.0), 0.0, softness=0.3),
        ),
        room=_WHITE,
    ),
    Environment(
        "Bright White Studio",
        "Studio",
        "Very bright and even, for clean shop pictures on white",
        panels=(
            Panel((-2.4, -1.6, 1.4), (2.2, 2.2), 4.5),
            Panel((2.4, -1.6, 1.4), (2.2, 2.2), 4.5),
            Panel((0.0, 0.3, 2.8), (3.0, 2.4), 4.5),
        ),
        room=_WHITE,
    ),
    Environment(
        "Ring Light",
        "Studio",
        "A ring around the camera. Flat, even light with a round highlight",
        panels=(Panel((0.0, -2.2, 0.5), (1.9, 1.9), 22.0, shape="ring", hotspot=0.0),),
        room=Room(walls=(0.3, 0.3, 0.3), ground=(0.22, 0.22, 0.22), top=(0.22, 0.22, 0.22)),
    ),
    Environment(
        "Dark Rim Lights",
        "Studio",
        "Two lights behind the product in a black studio. Bright outlines, dark front",
        panels=(
            Panel((-2.0, 1.9, 0.9), (0.7, 2.4), 20.0),
            Panel((2.0, 1.9, 0.9), (0.7, 2.4), 20.0),
            Panel((0.0, -2.8, 1.8), (1.2, 0.8), 1.2),
        ),
        room=Room(
            walls=(0.02, 0.02, 0.022),
            ground=(0.03, 0.03, 0.032),
            top=(0.02, 0.02, 0.02),
            ambient=0.02,
        ),
    ),
    Environment(
        "Warm and Cool",
        "Studio",
        "Warm light from the left against cool light from the right",
        panels=(
            Panel((-2.3, -0.9, 1.1), (1.3, 2.2), 11.0, _WARM),
            Panel((2.3, -0.4, 1.0), (1.3, 2.2), 9.0, _COOL),
            Panel((0.0, 0.5, 2.7), (1.4, 0.8), 2.5),
        ),
        room=_DARK,
    ),
    Environment(
        "Showroom Ceiling",
        "Studio",
        "Rows of ceiling panels, like a car showroom. Lively highlights on big surfaces",
        panels=tuple(
            Panel(
                (x, y, 2.7),
                (0.7, 1.5),
                9.0,
                hotspot=0.1,
                faces=(x, y, 0.0),
            )
            for x in (-2.4, -0.8, 0.8, 2.4)
            for y in (-2.2, 0.0, 2.2)
        ),
        room=Room(
            half_width=6.0,
            half_depth=6.0,
            walls=(0.35, 0.35, 0.36),
            ground=(0.2, 0.2, 0.2),
            top=(0.25, 0.25, 0.25),
            ambient=0.15,
        ),
    ),
    Environment(
        "Soft Gradient",
        "Studio",
        "No lamps, only a smooth change from a bright top to a dark floor",
        gradient=((-90.0, 0.12), (-20.0, 0.2), (0.0, 0.45), (35.0, 1.2), (90.0, 2.6)),
    ),
    Environment(
        "Window Light",
        "Interior",
        "A plain room with one big window on the left",
        panels=(
            Panel(
                (-2.6, -0.5, 0.8),
                (2.0, 2.2),
                13.0,
                _DAYLIGHT,
                shape="window",
                softness=0.02,
                hotspot=0.15,
                panes=(2, 3),
                faces=(0.0, -0.5, 0.8),
            ),
        ),
        room=Room(
            half_width=2.7,
            half_depth=3.6,
            floor=-0.9,
            ceiling=2.0,
            walls=(0.72, 0.69, 0.64),
            ground=(0.36, 0.25, 0.16),
            top=(0.78, 0.77, 0.74),
            ambient=0.3,
        ),
    ),
    Environment(
        "Loft Windows",
        "Interior",
        "A long white room with a row of tall windows behind the product",
        panels=tuple(
            Panel(
                (x, 3.8, 1.0),
                (1.5, 3.0),
                9.0,
                _DAYLIGHT,
                shape="window",
                softness=0.02,
                hotspot=0.1,
                panes=(2, 4),
                faces=(x, 0.0, 1.0),
            )
            for x in (-4.0, -2.0, 0.0, 2.0, 4.0)
        ),
        room=Room(
            half_width=6.5,
            half_depth=3.9,
            floor=-0.9,
            ceiling=3.1,
            walls=(0.78, 0.77, 0.75),
            ground=(0.4, 0.33, 0.26),
            top=(0.8, 0.8, 0.79),
            ambient=0.4,
        ),
    ),
    Environment(
        "Photo Studio",
        "Studio",
        "A real photo studio with softboxes",
        bundled="studio.exr",
        **_poly_haven("studio_small_01"),
    ),
    Environment(
        "Hotel Room",
        "Interior",
        "A real room with warm lamps and daylight",
        bundled="interior.exr",
        **_poly_haven("hotel_room"),
    ),
    Environment(
        "City Rooftop",
        "Outdoor",
        "An open city space under a hazy sky",
        bundled="city.exr",
        **_poly_haven("portland_landing_pad"),
    ),
    Environment(
        "Courtyard",
        "Outdoor",
        "A sheltered courtyard in soft shade",
        bundled="courtyard.exr",
        **_poly_haven("courtyard"),
    ),
    Environment(
        "Garden",
        "Outdoor",
        "Trees and sun in a Japanese garden",
        bundled="forest.exr",
        **_poly_haven("ninomaru_teien"),
    ),
    Environment(
        "Evening Park",
        "Outdoor",
        "Dusk over open grass, with a lamp behind the trees",
        bundled="night.exr",
        **_poly_haven("moonless_golf"),
    ),
    Environment(
        "Midday Sun",
        "Sun & sky",
        "High sun and a clear blue sky. Bright, with crisp shadows",
        sky=(62.0, -40.0, 0.6, 4.5),
    ),
    Environment(
        "Afternoon Sun",
        "Sun & sky",
        "Sun from the left at a medium height",
        sky=(32.0, -65.0, 1.0, 3.0),
    ),
    Environment(
        "Golden Hour",
        "Sun & sky",
        "Low, warm sun and long shadows",
        sky=(9.0, -60.0, 1.5, 1.4),
    ),
    Environment(
        "Open Shade",
        "Sun & sky",
        "Clear sky with the sun hidden. Soft, slightly blue light",
        sky=(40.0, 130.0, 1.0, 0.0),
    ),
    Environment(
        "Sunrise Field",
        "Sun & sky",
        "A real sunrise over open grass",
        bundled="sunrise.exr",
        **_poly_haven("spruit_sunrise"),
    ),
    Environment(
        "Beach Sunset",
        "Sun & sky",
        "A real sunset by the sea",
        bundled="sunset.exr",
        **_poly_haven("venice_sunset"),
    ),
)

# ---------------------------------------------------------------------------
# Backplates


@dataclass(frozen=True)
class Backplate(Item):
    """A background picture, rendered from one of the sets in ``build_backplates.py``."""

    scene: str = "sweep"
    # Colour of the wall and of the floor or table (sRGB hex).
    wall: str = "#E6E6E6"
    floor: str = ""


_PLINTH_TEXTURES = "Self-made, with a CC0 texture from https://polyhaven.com/a/"

BACKPLATES: tuple[Backplate, ...] = (
    Backplate("White Sweep", "Studio", "Clean white paper sweep", wall="#DCDCDB"),
    Backplate("Grey Sweep", "Studio", "Mid grey paper sweep, brighter in the middle",
              wall="#9FA2A5"),
    Backplate("Charcoal Sweep", "Studio", "Dark grey sweep with a soft pool of light",
              scene="spot", wall="#3A3C3F"),
    Backplate("Black Stage", "Studio", "Black wall and glossy floor with a glow behind",
              scene="stage", wall="#1A1B1D"),
    Backplate("Window on White", "Studio", "White wall with the light of a window across it",
              scene="window", wall="#ECEAE6"),
    Backplate("Blush Sweep", "Coloured", "Soft pink sweep", wall="#EBC4BC"),
    Backplate("Terracotta Sweep", "Coloured", "Warm red-brown sweep", wall="#C0704F"),
    Backplate("Sand Sweep", "Coloured", "Warm sand sweep", wall="#DCC6A4"),
    Backplate("Sage Sweep", "Coloured", "Soft green sweep", wall="#A9B79A"),
    Backplate("Sky Sweep", "Coloured", "Light blue sweep", wall="#A9CBE0"),
    Backplate("Lavender Sweep", "Coloured", "Light purple sweep", wall="#C4B7DD"),
    Backplate("Leaf Shadows", "Coloured", "Cream wall with the shadows of palm leaves",
              scene="leaves", wall="#EADFCB"),
    Backplate("Pink and Cream", "Coloured", "Pink wall above a cream table",
              scene="ledge", wall="#E3A79C", floor="#F0E4D2"),
    Backplate("Terrazzo Room", "Rooms & surfaces", "Speckled stone wall and floor",
              scene="terrazzo", source=_PLINTH_TEXTURES + "concrete_floor_01"),
    Backplate("Wooden Table", "Rooms & surfaces", "Wooden table with a bright, blurred room behind",
              scene="table", floor="wood_table_001_diff_1k.jpg",
              source=_PLINTH_TEXTURES + "wood_table_001"),
    Backplate("Dark Wood Table", "Rooms & surfaces", "Dark table with a dim, blurred room behind",
              scene="table_dark", floor="rosewood_veneer_02_diff_1k.jpg",
              source=_PLINTH_TEXTURES + "rosewood_veneer_02"),
    Backplate("Marble Counter", "Rooms & surfaces", "White marble with a blurred kitchen behind",
              scene="marble"),
    Backplate("City Lights", "Rooms & surfaces", "Blurred evening lights over a dark table",
              scene="lights"),
)

# ---------------------------------------------------------------------------
# Models


@dataclass(frozen=True)
class Model(Item):
    """A model at its real size, built by the function of the same name in ``build_models.py``.

    ``finishes`` are ids from the Materials section, one per material slot.
    """

    finishes: tuple[str, ...] = ("paint_matte_white",)


_CERAMIC = "paint_gloss_white"
_MATT = "paint_matte_white"
_GREY = "plastic_grey_matte"

MODELS: tuple[Model, ...] = (
    Model("Cube", "Shapes", "100 mm cube with a small edge radius", finishes=(_GREY,)),
    Model("Rounded Cube", "Shapes", "100 mm cube with soft, 15 mm edges", finishes=(_GREY,)),
    Model("Sphere", "Shapes", "100 mm ball", finishes=(_GREY,)),
    Model("Half Sphere", "Shapes", "100 mm dome, flat side down", finishes=(_GREY,)),
    Model("Cylinder", "Shapes", "100 x 100 mm cylinder", finishes=(_GREY,)),
    Model("Capsule", "Shapes", "50 x 110 mm capsule", finishes=(_GREY,)),
    Model("Cone", "Shapes", "100 mm wide, 110 mm high cone", finishes=(_GREY,)),
    Model("Ring", "Shapes", "100 mm ring, 24 mm thick", finishes=(_GREY,)),
    Model("Disc", "Shapes", "100 mm disc, 10 mm thick", finishes=(_GREY,)),
    Model("Tube", "Shapes", "100 mm open tube with a 6 mm wall", finishes=(_GREY,)),
    Model("Round Stand", "Stands", "Low round stand, 300 x 40 mm"),
    Model("Tall Round Stand", "Stands", "Round stand, 160 x 180 mm"),
    Model("Square Stand", "Stands", "Low square stand, 280 x 280 x 40 mm"),
    Model("Tall Square Stand", "Stands", "Square column, 160 x 160 x 240 mm"),
    Model("Round Steps", "Stands", "Three round steps, 360 mm wide"),
    Model("Stairs", "Stands", "Three straight steps for a group of products, 360 mm wide"),
    Model("Three Stands", "Stands", "Three round stands of different heights"),
    Model("Arch", "Stands", "Arch to place behind or around a product, 300 mm high"),
    Model("Wood Block", "Stands", "Wooden block, 180 x 180 x 60 mm", finishes=("textured_oak",)),
    Model("Glass Block", "Stands", "Clear block, 160 x 160 x 50 mm", finishes=("glass_clear",)),
    Model("Clear Riser", "Stands", "Bent clear sheet, 220 mm wide", finishes=("clear_pc",)),
    Model("Turntable", "Stands", "Low turntable, 260 mm wide",
          finishes=(_MATT, "aluminium_bead_blast")),
    Model("Mug", "Props", "Coffee mug, 82 mm wide", finishes=(_CERAMIC,)),
    Model("Drinking Glass", "Props", "Plain tumbler, 74 x 120 mm", finishes=("glass_clear",)),
    Model("Bowl", "Props", "Ceramic bowl, 150 mm wide", finishes=(_CERAMIC,)),
    Model("Plate", "Props", "Dinner plate, 260 mm wide", finishes=(_CERAMIC,)),
    Model("Vase", "Props", "Ceramic vase, 220 mm high", finishes=(_MATT,)),
    Model("Drink Can", "Props", "330 ml can, 66 x 115 mm", finishes=("aluminium_bead_blast",)),
    Model("Water Bottle", "Props", "Steel bottle, 72 x 255 mm",
          finishes=("paint_matte_grey", "stainless_brushed")),
    Model("Cosmetic Bottle", "Props", "Bottle with a metal cap, 46 x 165 mm",
          finishes=("plastic_white_gloss", "aluminium_polished")),
    Model("Cream Jar", "Props", "Jar with a lid, 68 x 52 mm",
          finishes=("glass_frosted", "plastic_white_satin")),
    Model("Carton", "Props", "Plain packaging box, 90 x 60 x 160 mm", finishes=(_MATT,)),
    Model("Phone", "Props", "Plain phone, 72 x 148 x 8 mm",
          finishes=("anodised_silver", "plastic_black_gloss")),
    Model("Tablet", "Props", "Plain tablet, 178 x 248 x 6 mm",
          finishes=("anodised_silver", "plastic_black_gloss")),
    Model("Laptop", "Props", "Plain open laptop, 304 mm wide",
          finishes=("anodised_silver", "plastic_black_gloss", "plastic_black_matte")),
    Model("Card", "Props", "Bank card size, 86 x 54 mm. Handy for showing scale",
          finishes=("plastic_white_satin",)),
    Model("Notebook", "Props", "A5 notebook with a round-cornered cover",
          finishes=("soft_touch_black", _MATT)),
    Model("Books", "Props", "Three books in a pile",
          finishes=("paint_matte_blue", "paint_matte_grey", "soft_touch_grey", _MATT)),
    Model("Pencil", "Props", "Six-sided pencil, 175 mm long",
          finishes=("plastic_yellow_gloss", "textured_oak", "plastic_black_matte")),
    Model("Pebbles", "Props", "Three smooth stones", finishes=("plastic_grey_matte",)),
)

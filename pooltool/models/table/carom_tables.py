"""Build the carom (three-cushion) table models.

Run from the repository root to (re)write the carom table models::

    uv run python pooltool/models/table/carom_tables.py

Each style is written to ``pooltool/models/table/<name>/<name>.glb``, where
:class:`pooltool.objects.TableModelDescr` finds it. The tables are procedural: the
playing surface, the cushions and the diamond positions come from the table specs in
:mod:`pooltool.objects.table.collection`, so the models always fit the simulated table.
Everything around them (rail, apron, corners, base) comes from the style presets
below.

Units and axes are pooltool's: metres, ``x`` across the table (``0..w``), ``y`` along it
(``0..l``), ``z`` up, the cloth at ``z = 0`` and the floor at ``z = -height``. The
geometry is built in centimetres with ``X`` along the table and ``Y`` across it, and
converted when the glTF file is written (glTF is y-up; Panda3D's loader turns it back
to z-up).

The styles:

``carom_tournament``
    Plain match table: dark walnut, six tapered legs, rhombus diamonds.
``carom_black_ash_fluted``
    Cerused black ash, bullnose rail with a metal trim line, corner posts, fluted
    bronze fin legs, slatted skirt and a heater control panel.
``carom_anthracite_curved``
    Anthracite powder coat, one convex "pillow" curve from the rail to the apron, a
    black diamond insert along the cushions, three trapezoid pedestals.
``carom_black_frame_v_legs``
    Black frame, flat apron, two V legs of flat bars under each long side.
``carom_square``
    The tournament style on a square 1.25 m table, with four legs.

Materials are plain glTF metal-roughness materials. Wood and cloth get textures baked
from pooltool's own wood and fabric textures (``wood_1k``, ``fabric_1k``); lacquer is
approximated by a lower roughness.

Requires numpy and Pillow (both pooltool dependencies).
"""

from __future__ import annotations

import io
import json
import math
import struct
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from pooltool.objects.table.collection import TABLE_SPECS, TableName
from pooltool.objects.table.specs import BilliardTableSpecs

TABLE_DIR = Path(__file__).resolve().parent
WOOD_TEXTURE = TABLE_DIR / "wood_1k" / "Wood048_1K_Color.jpg"
FABRIC_TEXTURE = TABLE_DIR / "fabric_1k" / "Fabric059_1K_Color.jpg"

CM = 100.0
APRON_WALL = 3.0
"""Thickness of the apron's wall (cm); its inside is closed by the underside"""
FOOT_HEIGHT = 2.0
"""Height of the floor plates, levellers and pads (cm)"""

RAIL_TOP_ABOVE_NOSE = 0.008
"""How far the rail top stands above the cushion nose (m)"""
DIAMOND_RAIL_WIDTH = 0.10
"""The diamonds sit half this far outside the cushion's back, if that is on the rail"""
DIVISIONS_PER_WIDTH = 4
"""Rail divisions per table width: 4 (3 diamonds) on a short rail, 8 on a 2:1 long"""

TEXTURE_SIZE = 512
JPEG_QUALITY = 88

Vec = NDArray[np.float64]
AnyVec = NDArray[np.floating[Any]]


def v2(x: float, y: float) -> Vec:
    return np.array([x, y], dtype=np.float64)


def v3(x: float, y: float, z: float) -> Vec:
    return np.array([x, y, z], dtype=np.float64)


UP = v3(0.0, 0.0, 1.0)
X_AXIS = v3(1.0, 0.0, 0.0)
Y_AXIS = v3(0.0, 1.0, 0.0)


def unit(v: AnyVec, fallback: Vec | None = None) -> Vec:
    length = float(np.linalg.norm(v))
    if length < 1e-8:
        if fallback is not None:
            return fallback.copy()
        return np.zeros(v.shape, dtype=np.float64)
    return np.asarray(v / length, dtype=np.float64)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


# ---------------------------------------------------------------------------------------
# Styles


class Kind(Enum):
    CLOTH = "cloth"
    WOOD = "wood"
    PAINT = "paint"
    EMISSIVE = "emissive"


class Part(Enum):
    """The parts of the table; each becomes one glTF node with one material"""

    CLOTH = "cloth"
    RAIL = "rail"
    RAIL_EDGE = "rail_edge"
    APRON = "apron"
    TRIM = "trim"
    INSERT = "insert"
    DIAMOND = "diamond"
    CORNER = "corner"
    UNDERSIDE = "underside"
    LEG = "leg"
    LEG_TRIM = "leg_trim"
    FOOT = "foot"
    SKIRT = "skirt"
    PANEL = "panel"
    PANEL_DISPLAY = "panel_display"


class RailEdge(Enum):
    ROUNDED = "rounded"
    """Square frame, the edge rounded with edge_radius; the apron flush below it"""
    BULLNOSE = "bullnose"
    """A half-round strip of radius edge_radius around the rail; the apron set back"""
    PILLOW = "pillow"
    """Rail and apron one convex curve bulging edge_radius outside the rail's edge"""


class Base(Enum):
    TAPERED_LEGS = "tapered_legs"
    FLUTED_LEGS = "fluted_legs"
    PEDESTALS = "pedestals"
    V_LEGS = "v_legs"


class DiamondShape(Enum):
    ROUND = "round"
    RHOMBUS = "rhombus"


Color = tuple[float, float, float]


def srgb_to_linear(value: float) -> float:
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def srgb(r: int, g: int, b: int) -> Color:
    """An 8-bit sRGB colour as a linear colour"""
    return (srgb_to_linear(r / 255), srgb_to_linear(g / 255), srgb_to_linear(b / 255))


@dataclass(frozen=True)
class Look:
    """The material of one part. Colours are linear."""

    kind: Kind = Kind.PAINT
    color: Color = (0.02, 0.02, 0.02)
    grain_color: Color = (0.02, 0.02, 0.02)
    """Wood: the colour where the grain mask is 1"""
    roughness: float = 0.5
    metallic: float = 0.0
    grain_pivot: float = 0.3
    """Wood: luminance of the wood texture where the grain starts"""
    grain_contrast: float = 0.0
    """Wood: how sharply the grain shows; negative picks the dark grain lines"""
    texture_scale: float = 1.0
    """Cloth and wood: texture repeats per metre"""
    emissive: float = 0.0
    coat: float = 0.0
    """Clear coat (lacquer) amount, 0 for none"""
    coat_roughness: float = 0.15

    def with_coat(self, amount: float, roughness: float) -> Look:
        return replace(self, coat=amount, coat_roughness=roughness)

    @property
    def effective_roughness(self) -> float:
        """The roughness with the lacquer folded in (glTF core has no clear coat)"""
        if self.coat <= 0.0:
            return self.roughness
        return min(self.roughness, lerp(self.roughness, self.coat_roughness, self.coat))


def paint(color: Color, roughness: float, metallic: float = 0.0) -> Look:
    return Look(kind=Kind.PAINT, color=color, roughness=roughness, metallic=metallic)


def wood(
    base: Color,
    grain: Color,
    pivot: float,
    contrast: float,
    roughness: float,
    scale: float = 0.8,
) -> Look:
    return Look(
        kind=Kind.WOOD,
        color=base,
        grain_color=grain,
        grain_pivot=pivot,
        grain_contrast=contrast,
        roughness=roughness,
        texture_scale=scale,
    )


def cloth(color: Color) -> Look:
    return Look(kind=Kind.CLOTH, color=color, roughness=0.88, texture_scale=6.0)


def glow(color: Color, strength: float) -> Look:
    return Look(kind=Kind.EMISSIVE, color=color, emissive=strength, roughness=0.6)


CLOTHS: dict[str, Color] = {
    "blue": srgb(18, 84, 168),  # tournament blue
    "green": srgb(24, 108, 54),
    "grey": srgb(98, 104, 112),  # light cool grey
}


@dataclass
class Style:
    """One style preset of the carom table. Lengths in metres."""

    name: str
    cloth: str
    looks: dict[Part, Look]

    # Frame
    rail_width: float = 0.10
    """Rail top outside the cushion"""
    apron_height: float = 0.20
    """From the rail top down to the apron's lower edge"""
    rail_edge: RailEdge = RailEdge.ROUNDED
    edge_radius: float = 0.012
    """Rounded: edge radius. Bullnose: radius of the half round. Pillow: bulge."""
    corner_radius: float = 0.03
    """Plan-view radius of the frame's corners at the rail's outer edge"""
    apron_setback: float = 0.0
    """Bullnose: how far the apron face sits behind the rail's outer edge"""
    trim_line: bool = False
    """A thin metal line between the rail edge and the apron"""
    corner_posts: bool = False
    corner_post_size: float = 0.075
    corner_post_proud: float = 0.01
    insert_width: float = 0.0
    """Width of a dark strip along the cushion on the rail top carrying the diamonds"""
    side_line: bool = False
    """A thin satin line along the middle of each long apron"""

    # Diamonds
    diamond_shape: DiamondShape = DiamondShape.ROUND
    diamond_size: float = 0.012
    """Diameter (round) or length along the rail (rhombus)"""

    # Base
    base: Base = Base.TAPERED_LEGS
    leg_count: int = 6
    leg_size: float = 0.12
    leg_inset: float = 0.10
    """Leg centre inside the apron's outer face"""
    skirt: bool = False
    heater_panel: bool = False

    def look(self, part: Part) -> Look:
        if part is Part.CLOTH:
            return cloth(CLOTHS[self.cloth])
        return self.looks[part]


def _fill(default: Look, **overrides: Look) -> dict[Part, Look]:
    looks = {part: default for part in Part}
    for key, look in overrides.items():
        looks[Part(key)] = look
    return looks


def tournament() -> Style:
    # Dark walnut under a satin lacquer, mother-of-pearl rhombus diamonds.
    walnut = wood(srgb(58, 33, 19), srgb(112, 68, 38), 0.30, 3.0, 0.5).with_coat(
        0.65, 0.16
    )
    black = paint(srgb(16, 16, 16), 0.5)
    return Style(
        name="carom_tournament",
        cloth="blue",
        looks=_fill(
            walnut,
            diamond=paint(srgb(236, 230, 214), 0.35).with_coat(0.8, 0.05),
            underside=paint(srgb(14, 12, 11), 0.9),
            foot=black,
            leg_trim=black,
        ),
        rail_width=0.10,
        apron_height=0.20,
        rail_edge=RailEdge.ROUNDED,
        edge_radius=0.014,
        corner_radius=0.035,
        diamond_shape=DiamondShape.RHOMBUS,
        diamond_size=0.026,
        base=Base.TAPERED_LEGS,
        leg_count=6,
        leg_size=0.13,
        leg_inset=0.11,
    )


def black_ash_fluted() -> Style:
    # Black-stained ash with the open grain filled light gold (cerused): a negative
    # contrast turns the dark lines of the wood texture gold. Oiled, almost matt.
    ash = wood(srgb(11, 10, 9), srgb(204, 178, 124), 0.25, -12.0, 0.6, 2.2).with_coat(
        0.2, 0.4
    )
    bronze = paint(srgb(40, 35, 30), 0.5, 0.75)
    return Style(
        name="carom_black_ash_fluted",
        cloth="grey",
        looks=_fill(
            ash,
            rail_edge=paint(srgb(12, 12, 13), 0.62),
            trim=paint(srgb(160, 158, 152), 0.32, 1.0),
            diamond=paint(srgb(218, 221, 225), 0.22, 0.6),
            corner=paint(srgb(40, 42, 45), 0.45, 0.6),
            underside=paint(srgb(10, 10, 10), 0.9),
            leg=bronze,
            leg_trim=bronze,
            skirt=bronze,
            foot=paint(srgb(58, 58, 60), 0.4, 0.9),
            panel=paint(srgb(176, 146, 86), 0.35, 1.0),
            panel_display=glow((1.0, 0.32, 0.04), 4.0),
        ),
        rail_width=0.115,
        apron_height=0.245,
        rail_edge=RailEdge.BULLNOSE,
        edge_radius=0.022,
        corner_radius=0.07,
        apron_setback=0.014,
        trim_line=True,
        corner_posts=True,
        corner_post_size=0.075,
        corner_post_proud=0.012,
        diamond_shape=DiamondShape.ROUND,
        diamond_size=0.012,
        base=Base.FLUTED_LEGS,
        leg_count=6,
        leg_size=0.21,
        leg_inset=0.20,
        skirt=True,
        heater_panel=True,
    )


def anthracite_curved() -> Style:
    # Blue-grey anthracite in matt powder coat, black diamond insert.
    anthracite = paint(srgb(66, 73, 84), 0.62, 0.3)
    return Style(
        name="carom_anthracite_curved",
        cloth="blue",
        looks=_fill(
            anthracite,
            trim=paint(srgb(196, 198, 200), 0.3, 1.0),
            insert=paint(srgb(10, 10, 11), 0.45),
            diamond=paint(srgb(242, 242, 242), 0.35).with_coat(0.8, 0.05),
            underside=paint(srgb(12, 12, 13), 0.9),
            leg=paint(srgb(24, 24, 26), 0.55, 0.2),
        ),
        rail_width=0.08,
        apron_height=0.205,
        rail_edge=RailEdge.PILLOW,
        edge_radius=0.04,
        corner_radius=0.11,
        insert_width=0.03,
        side_line=True,
        diamond_shape=DiamondShape.ROUND,
        diamond_size=0.011,
        base=Base.PEDESTALS,
        leg_size=0.08,
    )


def tournament_square() -> Style:
    return replace(tournament(), name="carom_square", leg_count=4)


def black_frame_v_legs() -> Style:
    black = paint(srgb(15, 15, 16), 0.58, 0.15)
    return Style(
        name="carom_black_frame_v_legs",
        cloth="blue",
        looks=_fill(
            black,
            rail=paint(srgb(17, 17, 18), 0.6, 0.1),
            diamond=paint(srgb(238, 238, 238), 0.35).with_coat(0.8, 0.05),
            underside=paint(srgb(10, 10, 10), 0.9),
            leg=paint(srgb(18, 18, 19), 0.55, 0.25),
            foot=paint(srgb(24, 24, 24), 0.85),  # rubber
        ),
        rail_width=0.095,
        apron_height=0.165,
        rail_edge=RailEdge.ROUNDED,
        edge_radius=0.008,
        corner_radius=0.018,
        diamond_shape=DiamondShape.ROUND,
        diamond_size=0.011,
        base=Base.V_LEGS,
        leg_size=0.11,
        leg_inset=0.15,
    )


STYLES: dict[TableName, Style] = {
    TableName.CAROM_TOURNAMENT: tournament(),
    TableName.CAROM_BLACK_ASH_FLUTED: black_ash_fluted(),
    TableName.CAROM_ANTHRACITE_CURVED: anthracite_curved(),
    TableName.CAROM_BLACK_FRAME_V_LEGS: black_frame_v_legs(),
    TableName.CAROM_SQUARE: tournament_square(),
}


# ---------------------------------------------------------------------------------------
# Mesh building blocks (centimetres; X along the table, Y across, Z up)


class Section:
    """Triangles with per-vertex normals and UVs (UVs in metres)"""

    def __init__(self) -> None:
        self.positions: list[Vec] = []
        self.normals: list[Vec] = []
        self.uvs: list[tuple[float, float]] = []
        self.triangles: list[int] = []

    def is_empty(self) -> bool:
        return not self.triangles

    def add_vertex(
        self, position: AnyVec, normal: AnyVec, uv: Sequence[float] | AnyVec
    ) -> int:
        self.positions.append(np.asarray(position, dtype=np.float64))
        self.normals.append(unit(np.asarray(normal, dtype=np.float64), UP))
        self.uvs.append((float(uv[0]), float(uv[1])))
        return len(self.positions) - 1

    def add_triangle(self, a: int, b: int, c: int, facing: Vec) -> None:
        """A triangle seen from the side `facing` points to (counter-clockwise there)"""
        pa, pb, pc = self.positions[a], self.positions[b], self.positions[c]
        cross = np.cross(pb - pa, pc - pa)
        if float(cross @ cross) < 1e-12:
            return  # degenerate (a sharp corner of a sweep)
        if float(cross @ facing) > 0.0:
            self.triangles.extend((a, b, c))
        else:
            self.triangles.extend((a, c, b))

    def add_quad(self, a: int, b: int, c: int, d: int, facing: Vec) -> None:
        self.add_triangle(a, b, c, facing)
        self.add_triangle(a, c, d, facing)

    def bounds(self) -> tuple[Vec, Vec]:
        points = np.array(self.positions)
        return points.min(axis=0), points.max(axis=0)


class Mesh:
    def __init__(self) -> None:
        self.parts: dict[Part, Section] = {part: Section() for part in Part}

    def __getitem__(self, part: Part) -> Section:
        return self.parts[part]


@dataclass
class ProfilePoint:
    """A point of a profile: (distance outwards, height) in cm, and whether its
    normal is split (a crease)"""

    d: float
    z: float
    hard: bool = True

    @property
    def p(self) -> Vec:
        return v2(self.d, self.z)


def hard(d: float, z: float) -> ProfilePoint:
    return ProfilePoint(d, z, True)


def smooth(d: float, z: float) -> ProfilePoint:
    return ProfilePoint(d, z, False)


@dataclass
class Outline:
    """The rounded rectangles a profile is swept along

    Offsets of the playing surface rectangle (centre, half size in cm). At outward
    distance d the corner radius is ``clamp(corner_radius + d - corner_at, 0, ...)``:
    the offset curves of one rounded corner, sharp (mitred) for
    ``d <= corner_at - corner_radius``, as the cushions must be.
    """

    center: Vec
    half: Vec
    corner_at: float = 0.0
    corner_radius: float = 0.0
    corner_segments: int = 10

    def radius_at(self, distance: float) -> float:
        half_x = max(0.0, self.half[0] + distance)
        half_y = max(0.0, self.half[1] + distance)
        value = self.corner_radius + distance - self.corner_at
        return min(max(value, 0.0), min(half_x, half_y))


@dataclass
class Ring:
    positions: list[Vec] = field(default_factory=list)
    outwards: list[Vec] = field(default_factory=list)
    lengths: list[float] = field(default_factory=list)


def make_ring(outline: Outline, distance: float) -> Ring:
    segments = max(1, outline.corner_segments)
    half_x = max(0.0, outline.half[0] + distance)
    half_y = max(0.0, outline.half[1] + distance)
    radius = outline.radius_at(distance)
    signs = ((1, 1), (-1, 1), (-1, -1), (1, -1))
    ring = Ring()
    for corner, (sx, sy) in enumerate(signs):
        centre = outline.center + v2(sx * (half_x - radius), sy * (half_y - radius))
        for step in range(segments + 1):
            angle = 0.5 * math.pi * (corner + step / segments)
            outward = v2(math.cos(angle), math.sin(angle))
            ring.positions.append(centre + radius * outward)
            ring.outwards.append(outward)
    # Close the loop with a copy of the first point (a UV seam).
    ring.positions.append(ring.positions[0])
    ring.outwards.append(ring.outwards[0])
    length = 0.0
    for index, position in enumerate(ring.positions):
        if index > 0:
            length += float(np.linalg.norm(position - ring.positions[index - 1]))
        ring.lengths.append(length)
    return ring


def sweep_around_table(
    out: Section, outline: Outline, profile: Sequence[ProfilePoint]
) -> None:
    """Sweep a profile of (distance outwards, height) around the table

    Its visible side is to the left when walking along it with distance to the right
    and height up (so a cushion face listed upwards from the cloth faces the playing
    surface). U runs along the outline, V along the profile, both in metres.
    """
    count = len(profile)
    if count < 2:
        return
    segment_normals: list[Vec] = []
    profile_length = [0.0]
    for index in range(count - 1):
        step = profile[index + 1].p - profile[index].p
        direction = unit(step)
        segment_normals.append(v2(-direction[1], direction[0]))
        profile_length.append(profile_length[-1] + float(np.linalg.norm(step)))
    closed = bool(np.allclose(profile[0].p, profile[-1].p, atol=1e-9))

    rings: dict[float, Ring] = {}

    def ring_at(distance: float) -> Ring:
        if distance not in rings:
            rings[distance] = make_ring(outline, distance)
        return rings[distance]

    for segment in range(count - 1):
        normal = segment_normals[segment]
        if float(np.linalg.norm(normal)) < 1e-8:
            continue
        end_normals: list[Vec] = []
        for end in (0, 1):
            point_index = segment + end
            other = segment - 1 if end == 0 else segment + 1
            if closed and other < 0:
                other = count - 2
            elif closed and other >= count - 1:
                other = 0
            is_smooth = not profile[point_index].hard and 0 <= other < len(
                segment_normals
            )
            end_normal = unit(normal + segment_normals[other]) if is_smooth else normal
            if float(np.linalg.norm(end_normal)) < 1e-8:
                end_normal = normal
            end_normals.append(end_normal)

        first_index = [0, 0]
        ring_size = 0
        for end in (0, 1):
            point = profile[segment + end]
            ring = ring_at(point.d)
            ring_size = len(ring.positions)
            first_index[end] = len(out.positions)
            v = profile_length[segment + end] / CM
            for index in range(ring_size):
                outward = ring.outwards[index]
                normal3 = (
                    v3(outward[0], outward[1], 0.0) * end_normals[end][0]
                    + UP * end_normals[end][1]
                )
                position = ring.positions[index]
                out.add_vertex(
                    v3(position[0], position[1], point.z),
                    normal3,
                    (ring.lengths[index] / CM, v),
                )
        for index in range(ring_size - 1):
            a = first_index[0] + index
            b = first_index[0] + index + 1
            c = first_index[1] + index + 1
            d = first_index[1] + index
            facing = out.normals[a] + out.normals[b] + out.normals[c] + out.normals[d]
            out.add_quad(a, b, c, d, facing)


BOX_AXES = (X_AXIS, -X_AXIS, Y_AXIS, -Y_AXIS, UP, -UP)
SQUARE = ((-1, -1), (1, -1), (1, 1), (-1, 1))


def add_box(out: Section, center: Vec, half_size: Vec, skip_faces: int = 0) -> None:
    """An axis-aligned box; skip faces by index (0 +X, 1 -X, 2 +Y, 3 -Y, 4 +Z, 5 -Z)"""
    for face, n in enumerate(BOX_AXES):
        if skip_faces & (1 << face):
            continue
        u = X_AXIS if abs(n[2]) > 0.5 else UP
        v = np.cross(n, u)
        half_n = abs(float(half_size @ n))
        half_u = abs(float(half_size @ u))
        half_v = abs(float(half_size @ v))
        index = []
        for cx, cy in SQUARE:
            local = n * half_n + u * (cx * half_u) + v * (cy * half_v)
            uv = ((cx * half_u + half_u) / CM, (cy * half_v + half_v) / CM)
            index.append(out.add_vertex(center + local, n, uv))
        out.add_quad(*index, facing=n)


def add_loft(out: Section, axis: Vec, rings: Sequence[Vec]) -> None:
    """A column of rectangular cross-sections

    `rings` are (z, half x, half y) from bottom to top, centred on `axis` (x, y);
    capped at both ends.
    """
    count = len(rings)
    if count < 2:
        return

    def half_along(ring: Vec, direction: Vec) -> float:
        return abs(direction[0]) * ring[1] + abs(direction[1]) * ring[2]

    for n in (v2(1, 0), v2(0, 1), v2(-1, 0), v2(0, -1)):
        t = v2(-n[1], n[0])
        n3 = v3(n[0], n[1], 0.0)
        segment_normals: list[Vec] = []
        for index in range(count - 1):
            out0 = half_along(rings[index], n)
            out1 = half_along(rings[index + 1], n)
            rise = rings[index + 1][0] - rings[index][0]
            slope = n3 * (out1 - out0) + UP * rise
            across = v3(t[0], t[1], 0.0)
            normal = unit(np.cross(slope, across))
            if float(normal @ n3) < 0.0:
                normal = -normal
            segment_normals.append(normal)
        left: list[int] = []
        right: list[int] = []
        v = 0.0
        for index, ring in enumerate(rings):
            if index == 0:
                normal = segment_normals[0]
            elif index == count - 1:
                normal = segment_normals[-1]
            else:
                normal = segment_normals[index - 1] + segment_normals[index]
            out_distance = half_along(ring, n)
            across_half = half_along(ring, t)
            if index > 0:
                previous = rings[index - 1]
                v += (
                    math.hypot(
                        out_distance - half_along(previous, n), ring[0] - previous[0]
                    )
                    / CM
                )
            # U runs up the column, so a wood grain runs along it.
            mid = axis + n * out_distance
            low = mid - t * across_half
            high = mid + t * across_half
            left.append(out.add_vertex(v3(low[0], low[1], ring[0]), normal, (v, 0.0)))
            right.append(
                out.add_vertex(
                    v3(high[0], high[1], ring[0]),
                    normal,
                    (v, 2.0 * across_half / CM),
                )
            )
        for index in range(count - 1):
            out.add_quad(
                left[index], right[index], right[index + 1], left[index + 1], n3
            )
    for ring, normal in ((rings[0], -UP), (rings[-1], UP)):
        index = []
        for cx, cy in SQUARE:
            plan = axis + v2(cx * ring[1], cy * ring[2])
            index.append(
                out.add_vertex(v3(plan[0], plan[1], ring[0]), normal, plan / CM)
            )
        out.add_quad(*index, facing=normal)


def add_ruled_plate(
    out: Section,
    origin: Vec,
    u: Vec,
    v: Vec,
    normal: Vec,
    a: Sequence[Vec],
    b: Sequence[Vec],
    thickness: float,
) -> None:
    """A plate between two polylines `a` and `b` of the same length

    Both lie in the plane through `origin` spanned by `u` and `v` (2D points (u, v)),
    thickened by `thickness` along `normal` (centred on the plane). Closed: both faces,
    the ends and the two long edges.
    """
    count = min(len(a), len(b))
    if count < 2:
        return
    half = unit(normal) * (0.5 * thickness)

    def point(p: Vec) -> Vec:
        return origin + u * p[0] + v * p[1]

    for offset, face_normal in ((half, normal), (-half, -normal)):
        row_a = [
            out.add_vertex(point(p) + offset, face_normal, p / CM) for p in a[:count]
        ]
        row_b = [
            out.add_vertex(point(p) + offset, face_normal, p / CM) for p in b[:count]
        ]
        for index in range(count - 1):
            out.add_quad(
                row_a[index],
                row_a[index + 1],
                row_b[index + 1],
                row_b[index],
                face_normal,
            )

    def edge(p0: Vec, p1: Vec, away_from: Vec, length0: float) -> float:
        along = p1 - p0
        outward = unit(np.cross(normal, along))
        if float(outward @ (p0 - away_from)) < 0.0:
            outward = -outward
        length1 = length0 + float(np.linalg.norm(along)) / CM
        i0 = out.add_vertex(p0 + half, outward, (length0, 0.0))
        i1 = out.add_vertex(p1 + half, outward, (length1, 0.0))
        i2 = out.add_vertex(p1 - half, outward, (length1, thickness / CM))
        i3 = out.add_vertex(p0 - half, outward, (length0, thickness / CM))
        out.add_quad(i0, i1, i2, i3, outward)
        return length1

    length = 0.0
    for index in range(count - 1):
        length = edge(point(a[index]), point(a[index + 1]), point(b[index]), length)
    length = 0.0
    for index in range(count - 1):
        length = edge(point(b[index]), point(b[index + 1]), point(a[index]), length)
    edge(point(a[0]), point(b[0]), point(a[1]), 0.0)
    edge(point(a[count - 1]), point(b[count - 1]), point(a[count - 2]), 0.0)


def add_cylinder(
    out: Section,
    base: Vec,
    axis: Vec,
    height: float,
    r0: float,
    r1: float,
    segments: int = 24,
) -> None:
    """A truncated cone or cylinder from `base` (radius r0) along `axis` to radius r1"""
    up = unit(axis)
    side = unit(np.cross(up, UP) if abs(up[2]) < 0.9 else np.cross(up, X_AXIS))
    other = np.cross(up, side)
    top = base + up * height
    slope = (r0 - r1) / max(height, 1e-6)
    bottom_ring: list[int] = []
    upper_ring: list[int] = []
    for step in range(segments + 1):
        angle = 2.0 * math.pi * step / segments
        radial = side * math.cos(angle) + other * math.sin(angle)
        normal = unit(radial + up * slope)
        u = angle * 0.5 * (r0 + r1) / CM
        bottom_ring.append(out.add_vertex(base + radial * r0, normal, (u, 0.0)))
        upper_ring.append(out.add_vertex(top + radial * r1, normal, (u, height / CM)))
    for step in range(segments):
        facing = out.normals[bottom_ring[step]] + out.normals[bottom_ring[step + 1]]
        out.add_quad(
            bottom_ring[step],
            bottom_ring[step + 1],
            upper_ring[step + 1],
            upper_ring[step],
            facing,
        )
    for centre, radius, normal in ((base, r0, -up), (top, r1, up)):
        if radius <= 0.0:
            continue
        middle = out.add_vertex(centre, normal, (0.0, 0.0))
        previous = -1
        for step in range(segments + 1):
            angle = 2.0 * math.pi * step / segments
            radial = side * math.cos(angle) + other * math.sin(angle)
            current = out.add_vertex(
                centre + radial * radius,
                normal,
                (radial[0] * radius / CM, radial[1] * radius / CM),
            )
            if previous >= 0:
                out.add_triangle(middle, previous, current, normal)
            previous = current


def add_inlay(
    out: Section,
    center: Vec,
    yaw_degrees: float,
    polygon: Sequence[Vec],
    height: float,
) -> None:
    """A flat convex polygon (counter-clockwise in the XY plane) raised `height` above
    `center`, turned by `yaw_degrees`"""
    count = len(polygon)
    if count < 3:
        return
    yaw = math.radians(yaw_degrees)
    cos, sin = math.cos(yaw), math.sin(yaw)

    def turn(x: float, y: float, z: float) -> Vec:
        return v3(cos * x - sin * y, sin * x + cos * y, z)

    def place(p: Vec, z: float) -> Vec:
        return center + turn(p[0], p[1], z)

    middle = out.add_vertex(center + v3(0, 0, height), UP, (0.5, 0.5))
    ring = [out.add_vertex(place(p, height), UP, p / CM) for p in polygon]
    for index in range(count):
        out.add_triangle(middle, ring[index], ring[(index + 1) % count], UP)
    for index in range(count):
        p0 = polygon[index]
        p1 = polygon[(index + 1) % count]
        edge = p1 - p0
        outward = unit(turn(edge[1], -edge[0], 0.0))
        a = out.add_vertex(place(p0, 0.0), outward, (0, 0))
        b = out.add_vertex(place(p1, 0.0), outward, (1, 0))
        c = out.add_vertex(place(p1, height), outward, (1, 1))
        d = out.add_vertex(place(p0, height), outward, (0, 1))
        out.add_quad(a, b, c, d, outward)


def add_disc(
    out: Section, center: Vec, radius: float, height: float, segments: int = 20
) -> None:
    polygon = [
        v2(math.cos(angle), math.sin(angle)) * radius
        for angle in (2.0 * math.pi * step / segments for step in range(segments))
    ]
    add_inlay(out, center, 0.0, polygon, height)


def add_plan_quad(out: Section, low: Vec, high: Vec, z: float, facing: Vec) -> None:
    normal = unit(facing)
    corners = (low, v2(high[0], low[1]), high, v2(low[0], high[1]))
    index = [out.add_vertex(v3(c[0], c[1], z), normal, c / CM) for c in corners]
    out.add_quad(*index, facing=normal)


# ---------------------------------------------------------------------------------------
# The table


@dataclass
class Frame:
    """The frame's numbers in centimetres"""

    center: Vec
    half: Vec
    outline: Outline
    cushion_width: float = 0.0
    cushion_top: float = 0.0
    rail_top: float = 0.0
    rail_edge: float = 0.0
    """The rail's outer edge (distance outside the cushion line)"""
    apron_face: float = 0.0
    """The apron's outer face at its lower edge"""
    apron_bottom: float = 0.0
    underside_z: float = 0.0
    floor_z: float = 0.0

    def apron_half(self) -> Vec:
        return self.half + v2(self.apron_face, self.apron_face)


def _diamonds(side: float, divisions: int) -> list[float]:
    """Diamond positions along a rail that divides its side into equal parts"""
    return [side * i / divisions for i in range(1, divisions)]


@dataclass
class Geometry:
    """What the table's model is built around, from pooltool's table specs (metres)"""

    l: float
    w: float
    height: float
    cushion_profile: list[Vec]
    """One cushion's cross-section: (distance outwards, height), cloth upwards"""
    rail_top: float
    diamonds_long: list[float]
    diamonds_short: list[float]
    diamond_offset: float

    @classmethod
    def from_specs(cls, specs: BilliardTableSpecs) -> Geometry:
        width = specs.cushion_width
        height = specs.cushion_height
        nose = specs.cushion_nose_radius
        # The face is vertical up to the nose, then the rubber's top runs outwards to
        # the rail. Balls touch the face at the nose height.
        profile = [
            v2(0.0, 0.0),
            v2(0.0, height - nose),
            v2(nose, height),
            v2(width, height + RAIL_TOP_ABOVE_NOSE / 2),
            v2(width, 0.0),
        ]
        return cls(
            l=specs.l,
            w=specs.w,
            height=specs.height,
            cushion_profile=profile,
            rail_top=height + RAIL_TOP_ABOVE_NOSE,
            diamonds_long=_diamonds(
                specs.l, round(DIVISIONS_PER_WIDTH * specs.l / specs.w)
            ),
            diamonds_short=_diamonds(specs.w, DIVISIONS_PER_WIDTH),
            diamond_offset=width + DIAMOND_RAIL_WIDTH / 2,
        )


def add_arc(
    out: list[ProfilePoint],
    centre: Vec,
    radius_d: float,
    radius_z: float,
    a0: float,
    a1: float,
    segments: int,
    include_start: bool,
) -> None:
    """Arc points from angle a0 to a1 (degrees, 0 outwards, 90 up); smooth inside"""
    for step in range(0 if include_start else 1, segments + 1):
        angle = math.radians(lerp(a0, a1, step / segments))
        out.append(
            smooth(
                centre[0] + radius_d * math.cos(angle),
                centre[1] + radius_z * math.sin(angle),
            )
        )


def with_creases(points: Sequence[Vec], max_turn_degrees: float) -> list[ProfilePoint]:
    """The profile's interior points smooth where it turns by less than the limit"""
    result = []
    for index, point in enumerate(points):
        is_hard = True
        if 0 < index < len(points) - 1:
            incoming = unit(point - points[index - 1])
            outgoing = unit(points[index + 1] - point)
            cosine = min(max(float(incoming @ outgoing), -1.0), 1.0)
            is_hard = math.degrees(math.acos(cosine)) >= max_turn_degrees
        result.append(ProfilePoint(float(point[0]), float(point[1]), is_hard))
    return result


def add_apron_foot(run: list[ProfilePoint], face: float, bottom: float) -> None:
    """The apron's lower edge and inner wall, from its outer face down to the bottom"""
    rounding = 0.6
    run.append(smooth(face, bottom + rounding))
    add_arc(
        run,
        v2(face - rounding, bottom + rounding),
        rounding,
        rounding,
        0.0,
        -90.0,
        3,
        False,
    )
    run[-1].hard = True
    run.append(hard(face - APRON_WALL, bottom))
    run.append(hard(face - APRON_WALL, bottom + APRON_WALL))


def build_frame(mesh: Mesh, f: Frame, style: Style) -> None:
    d0 = f.cushion_width
    rt = f.rail_top
    dr = f.rail_edge
    edge = style.edge_radius * CM

    # Rail top, from the cushion's back up the step to the rail top.
    rail = [hard(d0, f.cushion_top), hard(d0, rt)]
    if style.insert_width > 0.0:
        insert = d0 + style.insert_width * CM
        sweep_around_table(
            mesh[Part.INSERT],
            f.outline,
            [hard(d0, f.cushion_top), hard(d0, rt), hard(insert, rt)],
        )
        rail = [hard(insert, rt)]

    if style.rail_edge is RailEdge.ROUNDED:
        rail.append(smooth(dr - edge, rt))
        add_arc(rail, v2(dr - edge, rt - edge), edge, edge, 90.0, 0.0, 4, False)
        sweep_around_table(mesh[Part.RAIL], f.outline, rail)
        apron = [smooth(dr, rt - edge)]
        add_apron_foot(apron, dr, f.apron_bottom)
        sweep_around_table(mesh[Part.APRON], f.outline, apron)

    elif style.rail_edge is RailEdge.BULLNOSE:
        # The flat rail runs into a half round; below it the apron, set back, with a
        # thin metal line under the round.
        start = dr - edge
        face = dr - style.apron_setback * CM
        rail.append(hard(start, rt))
        sweep_around_table(mesh[Part.RAIL], f.outline, rail)
        nose = [smooth(start, rt)]
        add_arc(nose, v2(start, rt - edge), edge, edge, 90.0, 0.0, 6, False)
        curl = dr - face
        add_arc(nose, v2(face, rt - edge), curl, curl, 0.0, -90.0, 4, False)
        nose[-1].hard = True
        sweep_around_table(mesh[Part.RAIL_EDGE], f.outline, nose)
        top = rt - edge - curl
        if style.trim_line:
            line = 0.7
            trim = [
                hard(face, top),
                hard(face + 0.15, top),
                hard(face + 0.15, top - line),
                hard(face, top - line),
            ]
            sweep_around_table(mesh[Part.TRIM], f.outline, trim)
            top -= line
        apron = [hard(face, top)]
        add_apron_foot(apron, face, f.apron_bottom)
        sweep_around_table(mesh[Part.APRON], f.outline, apron)

    elif style.rail_edge is RailEdge.PILLOW:
        # One convex curve from the rail top round the outside down to the apron's
        # lower edge, bulging `edge` outside the rail's edge, fullest a third down.
        start = dr - 1.5
        rail.append(hard(start, rt))
        sweep_around_table(mesh[Part.RAIL], f.outline, rail)
        height = rt - f.apron_bottom
        bulge = dr + edge - start
        upper = 0.36 * height
        lower = height - upper
        pillow: list[ProfilePoint] = []
        add_arc(pillow, v2(start, rt - upper), bulge, upper, 90.0, 0.0, 10, True)
        add_arc(pillow, v2(start, rt - upper), bulge, lower, 0.0, -90.0, 12, False)
        pillow[-1].hard = True
        pillow.append(hard(start - APRON_WALL, f.apron_bottom))
        pillow.append(hard(start - APRON_WALL, f.apron_bottom + APRON_WALL))
        sweep_around_table(mesh[Part.RAIL_EDGE], f.outline, pillow)
        if style.side_line:
            # A thin satin line along the fullest part of each long side.
            y0 = f.center[1] - f.half[1] - (dr + edge) - 0.05
            y1 = f.center[1] + f.half[1] + (dr + edge) + 0.05
            z = rt - upper
            half = v3(0.32 * f.half[0], 0.12, 0.2)
            add_box(mesh[Part.TRIM], v3(f.center[0], y0, z), half)
            add_box(mesh[Part.TRIM], v3(f.center[0], y1, z), half)

    # The frame's closed bottom, inside the apron wall.
    bottom = [
        hard(f.apron_face - APRON_WALL, f.underside_z),
        hard(-f.half[1], f.underside_z),
    ]
    sweep_around_table(mesh[Part.UNDERSIDE], f.outline, bottom)

    if style.corner_posts:
        # Square posts at the corners, proud of the apron, from under the rail edge to
        # just below the apron.
        size = style.corner_post_size * CM
        proud = style.corner_post_proud * CM
        top = rt - edge - 0.5
        bottom_z = f.apron_bottom - 1.0
        reach = f.half + v2(f.apron_face + proud, f.apron_face + proud)
        for corner in range(4):
            sign = v2(-1.0 if corner % 2 == 0 else 1.0, -1.0 if corner < 2 else 1.0)
            centre = f.center + sign * (reach - v2(size, size) * 0.5)
            add_box(
                mesh[Part.CORNER],
                v3(centre[0], centre[1], 0.5 * (top + bottom_z)),
                v3(0.5 * size, 0.5 * size, 0.5 * (top - bottom_z)),
            )
            # A socket bolt on the rail edge's corner, on the diagonal.
            radius = f.outline.radius_at(dr)
            arc_centre = f.center + sign * (f.half + v2(dr, dr) - v2(radius, radius))
            diagonal = unit(sign)
            bolt = arc_centre + diagonal * (radius - 0.1)
            add_cylinder(
                mesh[Part.CORNER],
                v3(bolt[0], bolt[1], rt - edge),
                v3(diagonal[0], diagonal[1], 0.0),
                0.25,
                0.55,
                0.5,
                12,
            )


def build_diamonds(mesh: Mesh, f: Frame, geometry: Geometry, style: Style) -> None:
    # Where along the rails comes from the geometry; how far out from the style,
    # unless the geometry's offset lies on the flat rail top.
    d0 = f.cushion_width
    size = style.diamond_size * CM
    if style.rail_edge is RailEdge.PILLOW:
        flat_end = f.rail_edge - 1.5
    else:
        flat_end = f.rail_edge - style.edge_radius * CM
    offset = 0.5 * (d0 + flat_end)
    if style.insert_width > 0.0:
        offset = d0 + 0.5 * style.insert_width * CM
    else:
        preferred = geometry.diamond_offset * CM
        if d0 + size <= preferred <= flat_end - size:
            offset = preferred

    polygon: list[Vec] = []
    if style.diamond_shape is DiamondShape.RHOMBUS:
        width = 0.42 * size
        polygon = [
            v2(0.5 * size, 0.0),
            v2(0.0, 0.5 * width),
            v2(-0.5 * size, 0.0),
            v2(0.0, -0.5 * width),
        ]
    height = 0.05

    def place(x: float, y: float, yaw: float) -> None:
        centre = v3(x, y, f.rail_top)
        if polygon:
            add_inlay(mesh[Part.DIAMOND], centre, yaw, polygon, height)
        else:
            add_disc(mesh[Part.DIAMOND], centre, 0.5 * size, height)

    length = 2.0 * f.half[0]
    width = 2.0 * f.half[1]
    for along in geometry.diamonds_long:
        place(along * CM, -offset, 0.0)
        place(along * CM, width + offset, 0.0)
    for across in geometry.diamonds_short:
        place(-offset, across * CM, 90.0)
        place(length + offset, across * CM, 90.0)


def leg_positions(f: Frame, inset: float, count: int) -> list[Vec]:
    reach = f.apron_half() - v2(inset, inset)
    positions = [
        f.center + v2(-reach[0], -reach[1]),
        f.center + v2(reach[0], -reach[1]),
        f.center + v2(-reach[0], reach[1]),
        f.center + v2(reach[0], reach[1]),
    ]
    if count >= 6:
        positions.append(f.center + v2(0.0, -reach[1]))
        positions.append(f.center + v2(0.0, reach[1]))
    return positions


def build_tapered_legs(mesh: Mesh, f: Frame, style: Style) -> None:
    half = 0.5 * style.leg_size * CM
    foot = 0.72 * half
    for at in leg_positions(f, style.leg_inset * CM, style.leg_count):
        rings = [
            v3(f.floor_z + FOOT_HEIGHT, foot, foot),
            v3(f.apron_bottom - 9.0, 0.93 * half, 0.93 * half),
            v3(f.apron_bottom - 8.0, half, half),
            v3(f.underside_z, half, half),
        ]
        add_loft(mesh[Part.LEG], at, rings)
        add_cylinder(
            mesh[Part.FOOT],
            v3(at[0], at[1], f.floor_z),
            UP,
            FOOT_HEIGHT,
            0.8 * foot,
            0.75 * foot,
        )


def hourglass(t: float, bottom: float, waist: float, top: float) -> float:
    """Half width and fin reach of a fluted leg at height fraction t (0 floor, 1 top)"""
    waist_at = 0.55
    if t < waist_at:
        return lerp(waist, bottom, ((waist_at - t) / waist_at) ** 2)
    return lerp(waist, top, ((t - waist_at) / (1.0 - waist_at)) ** 2)


def add_fluted_column(
    out: Section,
    at: Vec,
    z0: float,
    z1: float,
    size: float,
    half_shape: tuple[float, float, float],
    reach_shape: tuple[float, float, float],
) -> None:
    rings = 18
    core: list[Vec] = []
    zs: list[float] = []
    halves: list[float] = []
    reaches: list[float] = []
    for index in range(rings):
        t = index / (rings - 1)
        z = lerp(z0, z1, t)
        half = size * hourglass(t, *half_shape)
        zs.append(z)
        halves.append(half)
        reaches.append(size * hourglass(t, *reach_shape))
        core.append(v3(z, half, half))
    add_loft(out, at, core)

    thickness = 1.1
    origin = v3(at[0], at[1], 0.0)

    def fin(
        direction: Vec, lateral: float, inner_scale: float, reach_scale: float
    ) -> None:
        u = v3(direction[0], direction[1], 0.0)
        side = v3(-direction[1], direction[0], 0.0)
        inner = [v2(halves[i] * inner_scale - 0.6, zs[i]) for i in range(rings)]
        outer = [
            v2(halves[i] * inner_scale + reaches[i] * reach_scale, zs[i])
            for i in range(rings)
        ]
        add_ruled_plate(
            out, origin + side * lateral, u, UP, side, inner, outer, thickness
        )

    spread = 0.6 * size * half_shape[1]
    for face in (v2(1, 0), v2(0, 1), v2(-1, 0), v2(0, -1)):
        fin(face, -spread, 1.0, 0.75)
        fin(face, 0.0, 1.0, 1.0)
        fin(face, spread, 1.0, 0.75)
    for diagonal in (v2(1, 1), v2(-1, 1), v2(-1, -1), v2(1, -1)):
        fin(unit(diagonal), 0.0, math.sqrt(2.0), 0.85)


def build_fluted_legs(mesh: Mesh, f: Frame, style: Style) -> None:
    size = style.leg_size * CM
    half_shape = (0.52, 0.20, 0.36)
    reach_shape = (0.40, 0.06, 0.12)
    positions = leg_positions(f, style.leg_inset * CM, style.leg_count)
    for at in positions:
        add_fluted_column(
            mesh[Part.LEG],
            at,
            f.floor_z + FOOT_HEIGHT,
            f.underside_z,
            size,
            half_shape,
            reach_shape,
        )
        plate = size * (half_shape[0] + reach_shape[0]) + 2.5
        add_box(
            mesh[Part.FOOT],
            v3(at[0], at[1], f.floor_z + 0.5 * FOOT_HEIGHT),
            v3(plate, plate, 0.5 * FOOT_HEIGHT),
        )

    # A smaller fin structure under the middle of each short side.
    apron = f.apron_half()
    for sign in (-1.0, 1.0):
        at = f.center + v2(sign * (apron[0] - 0.5 * size), 0.0)
        bottom = f.apron_bottom - 0.45 * (f.apron_bottom - f.floor_z)
        add_fluted_column(
            mesh[Part.LEG_TRIM],
            at,
            bottom,
            f.underside_z,
            0.7 * size,
            (0.18, 0.22, 0.42),
            (0.02, 0.10, 0.22),
        )

    if style.skirt:
        # Slats behind the long aprons between the legs; their lower ends draw an
        # arch from leg to leg, long at the legs and short in the middle.
        pitch = 7.5
        slat_width = 3.4
        slat_depth = 1.6
        leg_reach = size * (half_shape[2] + reach_shape[2]) + 3.0
        longest = 0.5 * (f.apron_bottom - f.floor_z)
        shortest = 4.0
        xs = sorted({float(at[0]) for at in positions})
        for sign in (-1.0, 1.0):
            y = f.center[1] + sign * (apron[1] - APRON_WALL - 0.5 * slat_depth - 0.2)
            for span in range(len(xs) - 1):
                x0 = xs[span] + leg_reach
                x1 = xs[span + 1] - leg_reach
                count = max(1, math.floor((x1 - x0) / pitch))
                for index in range(count + 1):
                    x = lerp(x0, x1, index / count)
                    s = 2.0 * (x - x0) / (x1 - x0) - 1.0
                    slat = lerp(shortest, longest, s * s)
                    top = f.underside_z
                    low = f.apron_bottom - slat
                    add_box(
                        mesh[Part.SKIRT],
                        v3(x, y, 0.5 * (top + low)),
                        v3(0.5 * slat_width, 0.5 * slat_depth, 0.5 * (top - low)),
                    )

    if style.heater_panel:
        # A small brass control panel under the front long apron near a corner.
        x = f.center[0] - apron[0] + 42.0
        y = f.center[1] - apron[1] + 1.2
        top = f.apron_bottom - 0.3
        centre = v3(x, y, top - 5.0)
        add_box(mesh[Part.PANEL], centre, v3(6.5, 0.8, 5.0))
        add_box(
            mesh[Part.PANEL_DISPLAY], centre + v3(0.0, -0.85, 1.2), v3(2.4, 0.1, 1.0)
        )


def build_pedestals(mesh: Mesh, f: Frame, style: Style) -> None:
    # Three trapezoid pedestals across the table: a flat panel, wide at the top and
    # narrower at the floor with an arched lower edge, framed by slanted posts on round
    # feet; two straight stretchers between them along the table.
    apron = f.apron_half()
    depth = 9.0
    post_width = style.leg_size * CM
    top_half = apron[1] - 13.0
    foot_rise = 5.0
    bottom_z = f.floor_z + foot_rise
    bottom_half = top_half - 0.42 * (f.underside_z - bottom_z)
    arch = 7.0
    xs = [
        f.center[0] - (apron[0] - 36.0),
        f.center[0],
        f.center[0] + (apron[0] - 36.0),
    ]
    u = Y_AXIS
    v = UP
    normal = X_AXIS
    for x in xs:
        origin = v3(x, f.center[1], 0.0)
        steps = 16
        top_line = []
        low_line = []
        for index in range(steps + 1):
            s = index / steps * 2.0 - 1.0
            top_line.append(v2(s * (top_half - 2.0), f.underside_z))
            low_line.append(
                v2(s * (bottom_half - 2.0), bottom_z + 3.0 + arch * (1.0 - s * s))
            )
        add_ruled_plate(mesh[Part.LEG], origin, u, v, normal, top_line, low_line, depth)
        for side in (-1.0, 1.0):
            # The post: a bar along the slanted edge, a little deeper than the panel.
            foot = v2(side * bottom_half, bottom_z)
            head = v2(side * top_half, f.underside_z)
            axis = unit(head - foot)
            across = v2(axis[1], -axis[0])
            if across[0] * side < 0.0:
                across = -across
            outer = [
                foot + across * (0.35 * post_width),
                head + across * (0.35 * post_width),
            ]
            inner = [
                foot - across * (0.65 * post_width),
                head - across * (0.65 * post_width),
            ]
            add_ruled_plate(
                mesh[Part.LEG_TRIM], origin, u, v, normal, outer, inner, depth + 4.0
            )
            foot_at = v3(
                x, f.center[1] + foot[0] - across[0] * 0.15 * post_width, f.floor_z
            )
            add_cylinder(mesh[Part.FOOT], foot_at, UP, foot_rise, 7.0, 5.2, 28)
        # A plate across the top.
        add_box(
            mesh[Part.LEG_TRIM],
            v3(x, f.center[1], f.underside_z - 1.0),
            v3(0.5 * depth + 4.0, top_half + 2.0, 1.0),
        )
    # Stretchers at mid height, along the table.
    z = lerp(bottom_z, f.underside_z, 0.42)
    half_at_z = (
        lerp(bottom_half, top_half, (z - bottom_z) / (f.underside_z - bottom_z))
        - 0.65 * post_width
        - 4.0
    )
    for side in (-1.0, 1.0):
        x0, x1 = xs[0], xs[-1]
        add_box(
            mesh[Part.LEG_TRIM],
            v3(0.5 * (x0 + x1), f.center[1] + side * half_at_z, z),
            v3(0.5 * (x1 - x0), 3.0, 4.5),
        )


def build_v_legs(mesh: Mesh, f: Frame, style: Style) -> None:
    # Under each long side two V shapes of flat bars: the point on the floor at a
    # quarter and three quarters of the length, one arm to the corner and one to the
    # middle; cross members join the two sides under the frame.
    apron = f.apron_half()
    width = style.leg_size * CM
    thickness = 5.0
    inset = style.leg_inset * CM
    point_z = f.floor_z + FOOT_HEIGHT + 0.5 * width
    top_z = f.underside_z
    for side_y in (-1.0, 1.0):
        y = f.center[1] + side_y * (apron[1] - inset)
        for side_x in (-1.0, 1.0):
            point_x = f.center[0] + side_x * 0.52 * apron[0]
            corner_x = f.center[0] + side_x * (apron[0] - 16.0)
            middle_x = f.center[0] + side_x * 14.0
            origin = v3(0.0, y, 0.0)
            for top_x in (corner_x, middle_x):
                bottom = v2(point_x, point_z)
                head = v2(top_x, top_z)
                axis = unit(head - bottom)
                across = v2(axis[1], -axis[0])

                def cut(
                    offset: Vec, bottom: Vec = bottom, axis: Vec = axis
                ) -> list[Vec]:
                    """The bar's edge, cut level at the frame's underside"""
                    start = bottom + offset
                    t = (top_z - start[1]) / axis[1]
                    return [start, start + axis * t]

                add_ruled_plate(
                    mesh[Part.LEG],
                    origin,
                    X_AXIS,
                    UP,
                    Y_AXIS,
                    cut(across * (0.5 * width)),
                    cut(-across * (0.5 * width)),
                    thickness,
                )
            # The rounded point and its pad.
            add_cylinder(
                mesh[Part.LEG],
                v3(point_x, y - 0.5 * thickness, point_z),
                Y_AXIS,
                thickness,
                0.5 * width,
                0.5 * width,
                20,
            )
            add_box(
                mesh[Part.FOOT],
                v3(point_x, y, f.floor_z + 0.5 * FOOT_HEIGHT),
                v3(8.0, 0.5 * thickness + 2.0, 0.5 * FOOT_HEIGHT),
            )
    for side_x in (-1.0, 1.0):
        x = f.center[0] + side_x * 0.52 * apron[0]
        add_box(
            mesh[Part.LEG_TRIM],
            v3(x, f.center[1], top_z - 3.0),
            v3(3.0, apron[1] - inset, 3.0),
        )


def build(geometry: Geometry, style: Style) -> Mesh:
    """The table's mesh (centimetres; X along the table, Y across, Z up)"""
    mesh = Mesh()
    length = geometry.l * CM
    width = geometry.w * CM
    center = v2(0.5 * length, 0.5 * width)
    half = v2(0.5 * length, 0.5 * width)
    profile = [p * CM for p in geometry.cushion_profile]
    cushion_width = max(float(p[0]) for p in profile)
    cushion_top = max(float(p[1]) for p in profile if p[0] >= cushion_width - 1e-6)
    rail_width = max(0.03, style.rail_width) * CM
    rail_edge = cushion_width + rail_width
    if style.rail_edge is RailEdge.BULLNOSE:
        apron_face = rail_edge - style.apron_setback * CM
    elif style.rail_edge is RailEdge.PILLOW:
        apron_face = rail_edge - 1.5
    else:
        apron_face = rail_edge
    rail_top = max(geometry.rail_top * CM, cushion_top + 0.2)
    apron_bottom = rail_top - max(0.05, style.apron_height) * CM
    f = Frame(
        center=center,
        half=half,
        # The corners stay mitred up to the cushion's back.
        outline=Outline(
            center=center,
            half=half,
            corner_at=rail_edge,
            corner_radius=min(max(style.corner_radius * CM, 0.0), rail_width),
            corner_segments=12,
        ),
        cushion_width=cushion_width,
        cushion_top=cushion_top,
        rail_top=rail_top,
        rail_edge=rail_edge,
        apron_face=apron_face,
        apron_bottom=apron_bottom,
        underside_z=apron_bottom + APRON_WALL,
        floor_z=-geometry.height * CM,
    )

    # Bed: the cloth over the slate, under the cushions to the rail.
    add_plan_quad(
        mesh[Part.CLOTH],
        v2(-cushion_width, -cushion_width),
        v2(length + cushion_width, width + cushion_width),
        0.0,
        UP,
    )
    # Cushions: the profile, exactly, with mitred corners.
    cushion_outline = replace(f.outline, corner_at=cushion_width, corner_radius=0.0)
    sweep_around_table(mesh[Part.CLOTH], cushion_outline, with_creases(profile, 60.0))

    build_frame(mesh, f, style)
    build_diamonds(mesh, f, geometry, style)
    if style.base is Base.TAPERED_LEGS:
        build_tapered_legs(mesh, f, style)
    elif style.base is Base.FLUTED_LEGS:
        build_fluted_legs(mesh, f, style)
    elif style.base is Base.PEDESTALS:
        build_pedestals(mesh, f, style)
    elif style.base is Base.V_LEGS:
        build_v_legs(mesh, f, style)
    return mesh


# ---------------------------------------------------------------------------------------
# Textures


def _load_linear(path: Path, size: int) -> NDArray[np.float64]:
    image = Image.open(path).convert("RGB")
    if image.size != (size, size):
        image = image.resize((size, size), Image.Resampling.LANCZOS)
    values = np.asarray(image, dtype=np.float64) / 255.0
    return np.where(
        values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4
    )


def _luminance(linear: NDArray[np.float64]) -> NDArray[np.float64]:
    return linear @ np.array([0.2126, 0.7152, 0.0722])


def _encode(linear: NDArray[np.float64]) -> bytes:
    """Linear RGB to an sRGB JPEG"""
    linear = np.clip(linear, 0.0, 1.0)
    encoded = np.where(
        linear <= 0.0031308,
        linear * 12.92,
        1.055 * np.power(linear, 1.0 / 2.4) - 0.055,
    )
    pixels = np.round(encoded * 255.0).astype(np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(pixels, "RGB").save(
        buffer, format="JPEG", quality=JPEG_QUALITY, optimize=True
    )
    return buffer.getvalue()


def bake_wood(look: Look) -> bytes:
    """Base and grain colour mixed by the grain of pooltool's wood texture

    ``mask = saturate((luminance - pivot) * contrast)``; a negative contrast picks
    the dark grain lines (the filled grain of a cerused finish).
    """
    lum = _luminance(_load_linear(WOOD_TEXTURE, TEXTURE_SIZE))
    mask = np.clip((lum - look.grain_pivot) * look.grain_contrast, 0.0, 1.0)[..., None]
    base = np.array(look.color)
    grain = np.array(look.grain_color)
    return _encode(base + (grain - base) * mask)


def bake_cloth(look: Look) -> bytes:
    """The cloth colour times the fabric's brightness variation

    One tile is 1/6 m of cloth. The coarse variation (the nap) is the fabric texture
    once per tile, the fine one (the weave) eight times per tile.
    """
    fabric = _load_linear(FABRIC_TEXTURE, TEXTURE_SIZE)
    coarse = _luminance(fabric)
    tiles = 8
    small = _luminance(_load_linear(FABRIC_TEXTURE, TEXTURE_SIZE // tiles))
    fine = np.tile(small, (tiles, tiles))
    factor = (1.0 + (coarse * 2.4 - 1.0) * 0.30) * (1.0 + (fine * 2.4 - 1.0) * 0.22)
    return _encode(np.array(look.color) * factor[..., None])


# ---------------------------------------------------------------------------------------
# glTF


def _to_gltf(points: NDArray[np.float64]) -> NDArray[np.float64]:
    """Builder axes (X along, Y across, Z up) to glTF's y-up axes

    The builder's (X, Y, Z) is pooltool's (y, x, z); Panda3D's loader maps glTF's
    (x, y, z) to (x, -z, y), so pooltool's (x, y, z) is glTF's (x, z, -y).
    """
    return np.stack([points[:, 1], points[:, 2], -points[:, 0]], axis=1)


class GltfWriter:
    def __init__(self) -> None:
        self.binary = bytearray()
        self.document: dict = {
            "asset": {"version": "2.0", "generator": "pooltool carom_tables.py"},
            "scene": 0,
            "scenes": [{"name": "table", "nodes": []}],
            "nodes": [],
            "meshes": [],
            "materials": [],
            "accessors": [],
            "bufferViews": [],
            "buffers": [],
        }
        self.texture_cache: dict[bytes, int] = {}

    def _view(self, data: bytes, target: int | None = None) -> int:
        while len(self.binary) % 4:
            self.binary.append(0)
        view: dict = {
            "buffer": 0,
            "byteOffset": len(self.binary),
            "byteLength": len(data),
        }
        if target is not None:
            view["target"] = target
        self.binary.extend(data)
        self.document["bufferViews"].append(view)
        return len(self.document["bufferViews"]) - 1

    def _accessor(
        self,
        array: NDArray,
        component_type: int,
        kind: str,
        target: int,
        bounds: bool = False,
    ) -> int:
        view = self._view(array.tobytes(), target)
        accessor: dict = {
            "bufferView": view,
            "componentType": component_type,
            "count": int(array.shape[0]),
            "type": kind,
        }
        if bounds:
            accessor["min"] = [float(x) for x in array.min(axis=0)]
            accessor["max"] = [float(x) for x in array.max(axis=0)]
        self.document["accessors"].append(accessor)
        return len(self.document["accessors"]) - 1

    def _texture(self, jpeg: bytes, name: str) -> int:
        if jpeg in self.texture_cache:
            return self.texture_cache[jpeg]
        document = self.document
        document.setdefault("images", [])
        document.setdefault("textures", [])
        document.setdefault(
            "samplers",
            [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        )
        view = self._view(jpeg)
        document["images"].append(
            {"name": name, "mimeType": "image/jpeg", "bufferView": view}
        )
        document["textures"].append(
            {"sampler": 0, "source": len(document["images"]) - 1}
        )
        index = len(document["textures"]) - 1
        self.texture_cache[jpeg] = index
        return index

    def material(self, name: str, look: Look) -> int:
        pbr: dict = {
            "metallicFactor": round(look.metallic, 4),
            "roughnessFactor": round(look.effective_roughness, 4),
        }
        material: dict = {"name": name, "pbrMetallicRoughness": pbr}
        if look.kind is Kind.WOOD:
            pbr["baseColorTexture"] = {"index": self._texture(bake_wood(look), name)}
        elif look.kind is Kind.CLOTH:
            pbr["baseColorTexture"] = {"index": self._texture(bake_cloth(look), name)}
        elif look.kind is Kind.EMISSIVE:
            pbr["baseColorFactor"] = [*(round(0.2 * c, 5) for c in look.color), 1.0]
            material["emissiveFactor"] = [round(min(c, 1.0), 5) for c in look.color]
        else:
            pbr["baseColorFactor"] = [*(round(c, 5) for c in look.color), 1.0]
        self.document["materials"].append(material)
        return len(self.document["materials"]) - 1

    def add_part(self, name: str, section: Section, look: Look, prefix: str) -> None:
        """One part as a node, a mesh and a material

        Materials and images are named ``<prefix>_<name>``: Panda3D caches textures by
        name, so names must not repeat across models.
        """
        positions = _to_gltf(np.array(section.positions) / CM).astype(np.float32)
        normals = _to_gltf(np.array(section.normals)).astype(np.float32)
        scale = look.texture_scale if look.kind in (Kind.WOOD, Kind.CLOTH) else 1.0
        uvs = (np.array(section.uvs) * scale).astype(np.float32)
        # The axis swap X <-> Y mirrors the mesh, so the winding is reversed.
        triangles = np.array(section.triangles, dtype=np.uint32).reshape(-1, 3)
        indices = triangles[:, [0, 2, 1]].reshape(-1)
        attributes = {
            "POSITION": self._accessor(positions, 5126, "VEC3", 34962, bounds=True),
            "NORMAL": self._accessor(normals, 5126, "VEC3", 34962),
            "TEXCOORD_0": self._accessor(uvs, 5126, "VEC2", 34962),
        }
        primitive = {
            "attributes": attributes,
            "indices": self._accessor(indices, 5125, "SCALAR", 34963),
            "material": self.material(f"{prefix}_{name}", look),
        }
        self.document["meshes"].append({"name": name, "primitives": [primitive]})
        self.document["nodes"].append(
            {"name": name, "mesh": len(self.document["meshes"]) - 1}
        )
        self.document["scenes"][0]["nodes"].append(len(self.document["nodes"]) - 1)

    def write(self, path: Path) -> None:
        while len(self.binary) % 4:
            self.binary.append(0)
        self.document["buffers"] = [{"byteLength": len(self.binary)}]
        text = json.dumps(self.document, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        total = 12 + 8 + len(text) + 8 + len(self.binary)
        with path.open("wb") as handle:
            handle.write(struct.pack("<III", 0x46546C67, 2, total))
            handle.write(struct.pack("<II", len(text), 0x4E4F534A))
            handle.write(text)
            handle.write(struct.pack("<II", len(self.binary), 0x004E4942))
            handle.write(bytes(self.binary))


def write_table(name: TableName, directory: Path = TABLE_DIR) -> Path:
    specs = TABLE_SPECS[name]
    assert isinstance(specs, BilliardTableSpecs)
    style = STYLES[name]
    assert specs.model_descr.name == style.name
    mesh = build(Geometry.from_specs(specs), style)
    writer = GltfWriter()
    for part in Part:
        section = mesh[part]
        if not section.is_empty():
            writer.add_part(part.value, section, style.look(part), style.name)
    path = directory / style.name / f"{style.name}.glb"
    path.parent.mkdir(parents=True, exist_ok=True)
    writer.write(path)
    return path


def main() -> None:
    for name in STYLES:
        path = write_table(name)
        print(f"{name}: {path} ({path.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()

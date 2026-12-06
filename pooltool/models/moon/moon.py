"""Build the moon scene model.

Run from the repository root to (re)write the model::

    uv run python pooltool/models/moon/moon.py

The model is written to ``pooltool/models/moon/moon.glb``, where
:class:`pooltool.ani.environment.MoonEnvironment` finds it. Everything is procedural
except for the three photographic sources below, which are downloaded on the first run
and kept in ``~/.cache/pooltool/moon``:

``Moon 01`` by Poly Haven (CC0), https://polyhaven.com/a/moon_01
    A 3.1 m scan of lunar regolith simulant. Its colour, ambient occlusion and height
    maps are baked into one tiling ground texture (see :func:`bake_regolith`).
``Deep Star Maps 2020`` by Ernie Wright, NASA Goddard Scientific Visualization Studio, https://svs.gsfc.nasa.gov/4851
    The Hipparcos-2, Tycho-2 and Gaia DR2 stars and the Milky Way, as an 8k
    equirectangular map in celestial coordinates.
``The Blue Marble: Land Surface, Ocean Color, Sea Ice and Clouds`` by Reto Stöckli, NASA Goddard Space Flight Center
    An equirectangular Earth, public domain, fetched from Wikimedia Commons.

The scene is a small moon, so the horizon sits visibly below eye level. Units and axes
are pooltool's: metres, ``z`` up. The model's origin is on the ground below the centre
of the table, which stands on a flat plateau of radius ``PLATEAU_RADIUS`` so that balls
leaving the table land on level ground. Beyond it the ground curves away over a sphere
of radius ``MOON_RADIUS`` and closes on the far side, so the moon can be seen whole
from far away.

The model's nodes:

``ground``
    The moon's surface, cratered, with the regolith texture tiled every
    ``REGOLITH_TILE`` metres and a vertex colour for large scale albedo variation.
``rocks``
    Boulders strewn around the table, partly buried.
``table_shadow``
    A unit square of soft shadow on the ground, for faking the table's shadow when
    shadows are off.
``sky``
    The sky as seen from its origin, which is meant to follow the camera: ``stars``, a
    band of the star map around the horizon, finished above and below by the coarser
    ``stars_above`` and ``stars_below``; ``sun``, the sun's disc and glare on a square
    facing the origin, to be added onto the sky; ``earth``, a sphere to be lit by the
    sun only; and ``sunlight``, an empty node. The directions of ``earth`` and
    ``sunlight`` from the origin are the directions of the Earth and of the sunlight,
    which the scene's lights follow.

    The sun is drawn lower than its light comes from. The camera never looks above 15
    degrees, so a sun high enough to light the table well would never be seen, while
    light from as low as the drawn sun would leave the table dark and cast shadows too
    long for the shadow map. Both come from the same compass bearing, so shadows point
    away from the drawn sun.
"""

from __future__ import annotations

import io
import json
import struct
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from panda3d.core import Filename, PfmFile
from PIL import Image

MOON_DIR = Path(__file__).resolve().parent
OUTPUT = MOON_DIR / "moon.glb"
CACHE_DIR = Path.home() / ".cache" / "pooltool" / "moon"

SEED = 1969

MOON_RADIUS = 200.0
"""Radius of the moon (m). Small enough that the horizon visibly drops away"""
PLATEAU_RADIUS = 6.0
"""Radius of the flat ground around the table (m)"""
PLATEAU_BLEND = 5.0
"""Distance over which the terrain rises out of the plateau (m)"""
SEGMENTS = 256
"""Vertices around each ring of the ground near the table"""
COARSENING_DISTANCE = 50.0
"""Distance from the table (m) past which the ground's rings have half as many vertices

The horizon seen from around the table is nearer, so the ground beyond is only seen
from far away, where coarser cells look as fine.
"""
ROCK_COUNT = 70
CRATER_COUNT = 260
CRATER_SIZE = 0.04
"""Smallest crater radius, as a fraction of its distance from the table"""
CRATER_SPREAD = 4.0
"""Largest crater radius, as a multiple of the smallest"""
VERTEX_SHADE = 0.8
"""Mean of the ground's vertex colours, which multiply its texture"""

REGOLITH_TILE = 3.1
"""Size of the regolith scan, and of one tile of the ground texture (m)"""
REGOLITH_RELIEF = 0.06
"""Height range given to the scan's displacement map when baking its relief (m)"""
REGOLITH_ALBEDO = 0.16
"""Mean linear albedo of the baked ground texture"""
REGOLITH_SATURATION = 0.35
"""Fraction of the scan's colour saturation kept. Lunar regolith is nearly neutral"""

SUN_AZIMUTH = 155.0
"""Compass bearing of the sun (degrees clockwise from +y, towards +x)"""
SUN_ELEVATION = 30.0
"""Elevation the sunlight comes from"""
SUN_DISC_ELEVATION = 5.0
"""Elevation the sun is drawn at

Low, so that the sun is in view when looking along the table.
"""
SUN_ANGULAR_DIAMETER = 1.4
"""Apparent size of the sun's disc (degrees), about 2.6 times the real one"""
SUN_GLARE_SIZE = 16.0
"""Width of the square the sun's disc and glare are drawn on (degrees)"""
SUN_GLARE_INNER = 0.35
SUN_GLARE_INNER_WIDTH = 0.35
SUN_GLARE_OUTER = 0.05
SUN_GLARE_OUTER_WIDTH = 2.5
"""Brightness of the glare's two parts next to the disc, relative to the disc, and the
angles over which they fade by a factor of e (degrees)"""
SUN_DISTANCE = 950.0
SUN_TEXTURE_SIZE = 512
EARTH_AZIMUTH = 12.0
EARTH_ELEVATION = 2.0
"""Low, so that the Earth is in view when looking along the table"""
EARTH_ANGULAR_DIAMETER = 5.0
"""Apparent size of the Earth (degrees), about 2.6 times the real one"""
EARTH_FACING_LONGITUDE = -20.0
"""Longitude at the centre of the Earth's disc"""
EARTH_AXIS_TILT = 20.0
"""Lean of the Earth's axis from the sky's vertical (degrees)"""

SKY_RADIUS = 1000.0
EARTH_DISTANCE = 900.0
SKY_MAX_ELEVATION = 20.0
"""Highest elevation of the full resolution star band (degrees)

The camera never looks up, and its view is 30 degrees tall in a window wider than it
is tall, so nothing above 15 degrees is seen. A coarser dome covers the sky above, for
taller windows.
"""
SKY_MIN_ELEVATION = -20.0
"""Lowest elevation of the full resolution star band (degrees)

Below it, the sky is only seen from high above the ground, and a coarser dome does.
"""
STARS_COARSE_WIDTH = 2048
"""Width of the coarse star textures above and below the full resolution band"""
MILKY_WAY_CORE_AZIMUTH = -70.0
"""Compass bearing of the galactic centre"""
GALACTIC_CENTER_RA = 266.405
GALACTIC_CENTER_U = 1.0 - (0.5 - GALACTIC_CENTER_RA / 360.0) % 1.0
"""Column of the galactic centre in the star texture, as a fraction of its width

The NASA map is centred on right ascension 0h with right ascension increasing to the
left. The texture is that map turned 180 degrees, which moves it to ``1 - u``.
"""
STAR_EXPOSURE = 1.6
STAR_BLACK_LEVEL = 0.003
"""Linear level subtracted from the star map, to drop its faintest haze and noise"""

JPEG_QUALITY = 90
STARS_JPEG_QUALITY = 85
"""The star map is mostly faint stars and noise, which compresses badly"""

Vec = NDArray[np.float64]


@dataclass(frozen=True)
class Source:
    url: str
    filename: str


POLYHAVEN = "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/2k/moon_01"
REGOLITH_COLOR = Source(f"{POLYHAVEN}/moon_01_diff_2k.jpg", "moon_01_diff_2k.jpg")
REGOLITH_AO = Source(f"{POLYHAVEN}/moon_01_ao_2k.jpg", "moon_01_ao_2k.jpg")
REGOLITH_HEIGHT = Source(f"{POLYHAVEN}/moon_01_disp_2k.jpg", "moon_01_disp_2k.jpg")
STARS = Source(
    "https://svs.gsfc.nasa.gov/vis/a000000/a004800/a004851/starmap_2020_8k.exr",
    "starmap_2020_8k.exr",
)
EARTH = Source(
    "https://upload.wikimedia.org/wikipedia/commons/6/6b/Land_ocean_ice_cloud_hires.jpg",
    "land_ocean_ice_cloud_hires.jpg",
)


def fetch(source: Source) -> Path:
    """The source's local copy, downloaded into ``CACHE_DIR`` if it isn't there"""
    path = CACHE_DIR / source.filename
    if path.exists():
        return path
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {source.url}")
    request = urllib.request.Request(
        source.url, headers={"User-Agent": "pooltool-model-build"}
    )
    with urllib.request.urlopen(request) as response:
        data = response.read()
    partial = path.with_suffix(path.suffix + ".part")
    partial.write_bytes(data)
    partial.rename(path)
    return path


def direction(azimuth: float, elevation: float) -> Vec:
    """Unit vector at a compass bearing (degrees clockwise from +y) and elevation"""
    az, el = np.radians(azimuth), np.radians(elevation)
    return np.array([np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)])


SUN = direction(SUN_AZIMUTH, SUN_ELEVATION)
SUN_DISC = direction(SUN_AZIMUTH, SUN_DISC_ELEVATION)
EARTH_DIRECTION = direction(EARTH_AZIMUTH, EARTH_ELEVATION)


def normalize(v: NDArray[np.floating]) -> NDArray[np.float64]:
    return np.asarray(v / np.linalg.norm(v, axis=-1, keepdims=True), dtype=np.float64)


def smoothstep(
    edge0: float, edge1: float, x: NDArray[np.float64]
) -> NDArray[np.float64]:
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


@dataclass
class Mesh:
    positions: NDArray[np.float64]
    normals: NDArray[np.float64]
    uvs: NDArray[np.float64]
    triangles: NDArray[np.int64]
    colors: NDArray[np.float64] | None = None
    """Linear RGB multipliers of the texture, one per vertex"""


def vertex_normals(
    positions: NDArray[np.float64], triangles: NDArray[np.int64]
) -> NDArray[np.float64]:
    """Area weighted average of the normals of the faces around each vertex"""
    a, b, c = (positions[triangles[:, i]] for i in range(3))
    face_normals = np.cross(b - a, c - a)
    normals = np.zeros_like(positions)
    for i in range(3):
        np.add.at(normals, triangles[:, i], face_normals)
    return normalize(normals)


@dataclass(frozen=True)
class Waves:
    """A sum of plane waves in 3D: smooth, seamless noise over any surface"""

    vectors: NDArray[np.float64]
    phases: NDArray[np.float64]
    amplitudes: NDArray[np.float64]

    @classmethod
    def fractal(
        cls,
        rng: np.random.Generator,
        count: int,
        shortest: float,
        longest: float,
        amplitude_per_wavelength: float,
    ) -> Waves:
        wavelengths = np.exp(rng.uniform(np.log(shortest), np.log(longest), count))
        directions = normalize(rng.normal(size=(count, 3)))
        return cls(
            vectors=directions * (2.0 * np.pi / wavelengths)[:, None],
            phases=rng.uniform(0.0, 2.0 * np.pi, count),
            amplitudes=amplitude_per_wavelength * wavelengths,
        )

    def __call__(self, points: NDArray[np.float64]) -> NDArray[np.float64]:
        return np.sin(points @ self.vectors.T + self.phases) @ self.amplitudes


@dataclass(frozen=True)
class Crater:
    center: Vec
    radius: float
    depth: float
    rim: float


def surface(
    s: NDArray[np.float64], phi: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Points and unit normals of the bare moon

    ``s`` is the distance from the table along the ground and ``phi`` the heading
    (radians anticlockwise from +x). The plateau is flat, and beyond it the ground
    follows a sphere of radius ``MOON_RADIUS`` down to the far side, ``theta`` being the
    angle travelled around it.
    """
    theta = np.clip((s - PLATEAU_RADIUS) / MOON_RADIUS, 0.0, np.pi)
    rho = np.minimum(s, PLATEAU_RADIUS) + MOON_RADIUS * np.sin(theta)
    z = -MOON_RADIUS * (1.0 - np.cos(theta))
    cos_phi, sin_phi = np.cos(phi), np.sin(phi)
    points = np.stack([rho * cos_phi, rho * sin_phi, z], axis=-1)
    normals = np.stack(
        [np.sin(theta) * cos_phi, np.sin(theta) * sin_phi, np.cos(theta)], axis=-1
    )
    return points, normals


def ring_segments(s: float) -> int:
    """Vertices around the ground's ring at distance ``s`` from the table"""
    return SEGMENTS if s < COARSENING_DISTANCE else SEGMENTS // 2


def cell_size(s: float) -> float:
    """Width of the ground's cells at distance ``s`` from the table, past the plateau"""
    return 2.0 * np.pi * min(s, MOON_RADIUS) / ring_segments(s)


def place_craters(rng: np.random.Generator) -> list[Crater]:
    """Craters at log-uniform distances, sized in proportion to their distance

    So the crater field looks alike at every distance, and the ground's grid, which
    coarsens in the same proportion, resolves every crater. Past
    ``COARSENING_DISTANCE``, where the grid's cells are twice as wide, the smallest
    craters are left out: their sizes are spread over the upper part of the range.
    """
    far_side = PLATEAU_RADIUS + np.pi * MOON_RADIUS
    craters = []
    for _ in range(CRATER_COUNT):
        s = np.exp(rng.uniform(np.log(PLATEAU_RADIUS + 2.0), np.log(far_side)))
        coarsening = SEGMENTS / ring_segments(s)
        smallest = CRATER_SIZE * min(s, MOON_RADIUS) * coarsening
        radius = smallest * (CRATER_SPREAD / coarsening) ** (rng.uniform() ** 2)
        radius = min(radius, s - PLATEAU_RADIUS)
        center, _ = surface(np.array(s), np.array(rng.uniform(0.0, 2.0 * np.pi)))
        craters.append(
            Crater(
                center=center,
                radius=radius,
                depth=radius * rng.uniform(0.15, 0.4),
                rim=radius * rng.uniform(0.03, 0.08),
            )
        )
    return craters


@dataclass(frozen=True)
class Terrain:
    craters: list[Crater]
    relief: Waves
    albedo: Waves

    @classmethod
    def generate(cls, rng: np.random.Generator) -> Terrain:
        return cls(
            craters=place_craters(rng),
            relief=Waves.fractal(rng, 48, 1.0, 60.0, 0.003),
            albedo=Waves.fractal(rng, 24, 25.0, 300.0, 0.0006),
        )

    def height(
        self, points: NDArray[np.float64], s: NDArray[np.float64]
    ) -> NDArray[np.float64]:
        """Height above the bare moon at its ``points``, ``s`` from the table"""
        height = self.relief(points)
        for crater in self.craters:
            x = np.linalg.norm(points - crater.center, axis=-1) / crater.radius
            bowl = crater.depth * (x * x - 1.0) + crater.rim
            ejecta = crater.rim / np.maximum(x, 1.0) ** 3
            height += np.where(x < 1.0, bowl, ejecta)
        return height * smoothstep(PLATEAU_RADIUS, PLATEAU_RADIUS + PLATEAU_BLEND, s)

    def color(
        self, points: NDArray[np.float64], s: NDArray[np.float64]
    ) -> NDArray[np.float64]:
        """Albedo multiplier: broad patches, darker crater floors, bright fresh ejecta

        Around ``VERTEX_SHADE``, which leaves the headroom vertex colours need to
        brighten: they can't exceed 1.
        """
        shade = 1.0 + self.albedo(points)
        for crater in self.craters:
            x = np.linalg.norm(points - crater.center, axis=-1) / crater.radius
            shade *= np.where(x < 1.0, 0.93, 1.0 + 0.08 * np.exp(-3.0 * (x - 1.0)))
        mask = smoothstep(PLATEAU_RADIUS, PLATEAU_RADIUS + PLATEAU_BLEND, s)
        shade = VERTEX_SHADE * (1.0 + (shade - 1.0) * mask)
        return np.repeat(shade[:, None], 3, axis=1)

    def ground_point(self, s: float, phi: float) -> tuple[Vec, Vec]:
        """A point on the ground and the bare moon's normal there"""
        point, normal = surface(np.array([s]), np.array([phi]))
        height = self.height(point, np.array([s]))
        return point[0] + normal[0] * height[0], normal[0]


def ring_distances() -> NDArray[np.float64]:
    """Distances from the table of the ground's rings of vertices

    Coarse on the plateau, which is flat. Beyond it the rings are spaced as far apart
    as the vertices around them, so the grid's cells are square and grow in proportion
    to their distance, doubling past ``COARSENING_DISTANCE``. Past a distance of
    ``MOON_RADIUS`` the spacing stays constant.
    """
    rings = [float(s) for s in range(1, int(PLATEAU_RADIUS) + 1)]
    far_side = PLATEAU_RADIUS + np.pi * MOON_RADIUS
    s = PLATEAU_RADIUS
    while True:
        s += cell_size(s)
        if s >= far_side:
            break
        rings.append(s)
    rings.append(far_side)
    return np.array(rings)


def build_ground(terrain: Terrain) -> Mesh:
    """The ground: rings of vertices around the table, closed at both poles

    Where a ring has half as many vertices as the one inside it, every other inner
    vertex lies on the line between two outer ones, and the band between the two rings
    is closed by three triangles per outer vertex.
    """
    rings = ring_distances()
    counts = np.array([ring_segments(s) for s in rings])
    starts = 1 + np.concatenate([[0], np.cumsum(counts)[:-1]])
    s = np.concatenate([[0.0], np.repeat(rings, counts), [rings[-1]]])
    phis = np.concatenate(
        [[0.0]]
        + [np.linspace(0.0, 2.0 * np.pi, n, endpoint=False) for n in counts]
        + [[0.0]]
    )

    points, normals = surface(s, phis)
    points[-1] = [0.0, 0.0, -2.0 * MOON_RADIUS]
    normals[-1] = [0.0, 0.0, -1.0]
    positions = points + normals * terrain.height(points, s)[:, None]

    unrolled = np.stack([s * np.cos(phis), s * np.sin(phis)], axis=-1)
    uvs = unrolled / REGOLITH_TILE

    def ring_index(ring: int, segment: NDArray[np.int64]) -> NDArray[np.int64]:
        return starts[ring] + segment % counts[ring]

    j = np.arange(counts[0])
    triangles = [
        np.stack([np.zeros_like(j), ring_index(0, j), ring_index(0, j + 1)], 1)
    ]
    for ring in range(len(rings) - 1):
        k = np.arange(counts[ring + 1])
        b0, b1 = ring_index(ring + 1, k), ring_index(ring + 1, k + 1)
        if counts[ring + 1] == counts[ring]:
            a0, a1 = ring_index(ring, k), ring_index(ring, k + 1)
            triangles += [np.stack([a0, b0, b1], 1), np.stack([a0, b1, a1], 1)]
        else:
            a0, a1, a2 = (ring_index(ring, 2 * k + i) for i in range(3))
            triangles += [
                np.stack([a0, b0, a1], 1),
                np.stack([a1, b0, b1], 1),
                np.stack([a1, b1, a2], 1),
            ]
    last = len(rings) - 1
    j = np.arange(counts[last])
    back = np.full_like(j, len(positions) - 1)
    triangles.append(np.stack([ring_index(last, j), back, ring_index(last, j + 1)], 1))
    triangles = np.concatenate(triangles)

    return Mesh(
        positions=positions,
        normals=vertex_normals(positions, triangles),
        uvs=uvs,
        triangles=triangles,
        colors=terrain.color(points, s),
    )


ICOSAHEDRON_FACES = [
    (0, 11, 5),
    (0, 5, 1),
    (0, 1, 7),
    (0, 7, 10),
    (0, 10, 11),
    (1, 5, 9),
    (5, 11, 4),
    (11, 10, 2),
    (10, 7, 6),
    (7, 1, 8),
    (3, 9, 4),
    (3, 4, 2),
    (3, 2, 6),
    (3, 6, 8),
    (3, 8, 9),
    (4, 9, 5),
    (2, 4, 11),
    (6, 2, 10),
    (8, 6, 7),
    (9, 8, 1),
]


def icosphere(subdivisions: int) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    """Vertices on the unit sphere and anticlockwise (from outside) triangles"""
    t = (1.0 + np.sqrt(5.0)) / 2.0
    vertices = [
        *[(x, y * t, 0.0) for y in (1, -1) for x in (-1, 1)],
        *[(0.0, x, y * t) for y in (1, -1) for x in (-1, 1)],
        *[(y * t, 0.0, x) for y in (1, -1) for x in (-1, 1)],
    ]
    faces = ICOSAHEDRON_FACES
    points = [np.array(v, dtype=np.float64) / np.linalg.norm(v) for v in vertices]
    for _ in range(subdivisions):
        midpoints: dict[tuple[int, int], int] = {}
        refined = []
        for a, b, c in faces:
            ab = _midpoint(points, midpoints, a, b)
            bc = _midpoint(points, midpoints, b, c)
            ca = _midpoint(points, midpoints, c, a)
            refined += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        faces = refined
    return np.array(points), np.array(faces, dtype=np.int64)


def _midpoint(
    points: list[Vec], midpoints: dict[tuple[int, int], int], a: int, b: int
) -> int:
    """Index of the unit vector halfway between points ``a`` and ``b``

    It is appended to ``points`` the first time, and remembered in ``midpoints``.
    """
    key = (min(a, b), max(a, b))
    if key not in midpoints:
        m = points[a] + points[b]
        points.append(m / np.linalg.norm(m))
        midpoints[key] = len(points) - 1
    return midpoints[key]


def rotation_to(up: Vec) -> NDArray[np.float64]:
    """A rotation taking +z to ``up``, which must not be parallel to it"""
    z = np.array([0.0, 0.0, 1.0])
    axis = np.cross(z, up)
    sin, cos = np.linalg.norm(axis), float(np.dot(z, up))
    k = axis / sin
    kx = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + sin * kx + (1.0 - cos) * kx @ kx


def build_rocks(rng: np.random.Generator, terrain: Terrain) -> Mesh:
    """Faceted boulders, flattened and lumpy, sunk a third of their height into the ground

    Each face has its own vertices, with the face's normal.
    """
    unit, faces = icosphere(1)
    positions, colors = [], []
    for _ in range(ROCK_COUNT):
        s = np.exp(rng.uniform(np.log(PLATEAU_RADIUS + 1.0), np.log(70.0)))
        size = 0.04 * (1.0 + s / 12.0) * (8.0 ** (rng.uniform() ** 3))
        axes = size * np.array([rng.uniform(0.8, 1.3), rng.uniform(0.7, 1.1), 0.0])
        axes[2] = size * rng.uniform(0.45, 0.8)
        lumps = Waves.fractal(rng, 10, 0.6, 2.5, 0.05)
        local = unit * (1.0 + lumps(unit))[:, None] * axes
        local[:, 2] = np.maximum(local[:, 2], -0.5 * axes[2])
        heading = rng.uniform(0.0, 2.0 * np.pi)
        spin = np.array(
            [
                [np.cos(heading), -np.sin(heading), 0.0],
                [np.sin(heading), np.cos(heading), 0.0],
                [0.0, 0.0, 1.0],
            ]
        )
        point, normal = terrain.ground_point(s, rng.uniform(0.0, 2.0 * np.pi))
        tilt = rotation_to(normalize(normal + rng.normal(scale=0.15, size=3)))
        world = local @ spin.T @ tilt.T + point - normal * (axes[2] / 3.0)
        positions.append(world[faces].reshape(-1, 3))
        colors.append(np.full((3 * len(faces), 3), rng.uniform(0.8, 1.1)))
    positions = np.concatenate(positions)
    triangles = np.arange(len(positions)).reshape(-1, 3)
    a, b, c = (positions[triangles[:, i]] for i in range(3))
    normals = np.repeat(normalize(np.cross(b - a, c - a)), 3, axis=0)
    uvs = np.stack(
        [
            positions[:, 0] + 0.5 * positions[:, 2],
            positions[:, 1] + 0.7 * positions[:, 2],
        ],
        axis=-1,
    )
    return Mesh(
        positions=positions,
        normals=normals,
        uvs=uvs / REGOLITH_TILE,
        triangles=triangles,
        colors=np.concatenate(colors),
    )


def build_square() -> Mesh:
    """A unit square on the ground, facing up"""
    positions = np.array(
        [[-0.5, -0.5, 0.0], [0.5, -0.5, 0.0], [0.5, 0.5, 0.0], [-0.5, 0.5, 0.0]]
    )
    return Mesh(
        positions=positions,
        normals=np.tile([0.0, 0.0, 1.0], (4, 1)),
        uvs=np.array([[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]]),
        triangles=np.array([[0, 1, 2], [0, 2, 3]]),
    )


def latitude_longitude_grid(
    rings: int, segments: int, top: float, bottom: float
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.int64]]:
    """Latitudes and longitudes (radians) of a grid with a seam column, and its triangles

    The triangles are anticlockwise seen from outside a sphere where longitude
    increases anticlockwise about +z. Rows run from latitude ``top`` to ``bottom``.
    """
    lat = np.linspace(top, bottom, rings + 1)
    lon = np.linspace(0.0, 2.0 * np.pi, segments + 1)
    lat_grid, lon_grid = np.meshgrid(lat, lon, indexing="ij")
    i, j = np.meshgrid(np.arange(rings), np.arange(segments), indexing="ij")
    a = (i * (segments + 1) + j).ravel()
    b, c, d = a + segments + 1, a + segments + 2, a + 1
    triangles = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    return lat_grid.ravel(), lon_grid.ravel(), triangles


def build_earth() -> Mesh:
    """The Earth, centred at the origin, turned to show ``EARTH_FACING_LONGITUDE``

    The texture's longitude runs from -180 at its left edge, and the north pole leans
    ``EARTH_AXIS_TILT`` from the sky's vertical, away from the sun's side.
    """
    radius = EARTH_DISTANCE * np.tan(np.radians(EARTH_ANGULAR_DIAMETER / 2.0))
    lat, lon, triangles = latitude_longitude_grid(48, 96, np.pi / 2, -np.pi / 2)
    longitude = lon - np.pi
    local = np.stack(
        [
            np.cos(lat) * np.cos(longitude),
            np.cos(lat) * np.sin(longitude),
            np.sin(lat),
        ],
        axis=-1,
    )

    facing = -EARTH_DIRECTION
    north = normalize(np.array([0.0, 0.0, 1.0]) - facing[2] * facing)
    side = np.cross(north, facing)
    lean = np.radians(EARTH_AXIS_TILT)
    lean_sign = np.sign(np.dot(side, SUN)) or 1.0
    north = np.cos(lean) * north - lean_sign * np.sin(lean) * side
    side = np.cross(north, facing)

    lon0 = np.radians(EARTH_FACING_LONGITUDE)
    local_facing = np.array([np.cos(lon0), np.sin(lon0), 0.0])
    local_north = np.array([0.0, 0.0, 1.0])
    local_side = np.cross(local_north, local_facing)
    rotation = np.stack([facing, side, north], 1) @ np.stack(
        [local_facing, local_side, local_north], 0
    )
    normals = local @ rotation.T
    uvs = np.stack([lon / (2.0 * np.pi), (np.pi / 2 - lat) / np.pi], axis=-1)
    return Mesh(
        positions=normals * radius, normals=normals, uvs=uvs, triangles=triangles
    )


def build_sun() -> Mesh:
    """The sun's square, centred on its node and facing the sky's origin"""
    half = SUN_DISTANCE * np.tan(np.radians(SUN_GLARE_SIZE / 2.0))
    right = normalize(np.cross(SUN_DISC, np.array([0.0, 0.0, 1.0])))
    up = np.cross(right, SUN_DISC)
    corners = np.array([[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]])
    return Mesh(
        positions=half * (corners[:, :1] * right + corners[:, 1:] * up),
        normals=np.tile(-SUN_DISC, (4, 1)),
        uvs=(corners + 1.0) / 2.0,
        triangles=np.array([[0, 2, 1], [0, 3, 2]]),
    )


def build_dome(top: float, bottom: float, rings: int) -> Mesh:
    """The star sphere from elevation ``top`` down to ``bottom`` (degrees)

    The texture's rows span the same elevations, and its columns run with compass
    bearing, offset so that the galactic centre lands at ``MILKY_WAY_CORE_AZIMUTH``.
    """
    top_angle, bottom_angle = np.radians(top), np.radians(bottom)
    elevation, longitude, triangles = latitude_longitude_grid(
        rings, 128, top_angle, bottom_angle
    )
    azimuth = np.pi / 2 - longitude
    normals = np.stack(
        [
            np.sin(azimuth) * np.cos(elevation),
            np.cos(azimuth) * np.cos(elevation),
            np.sin(elevation),
        ],
        axis=-1,
    )
    u = (np.degrees(azimuth) - MILKY_WAY_CORE_AZIMUTH) / 360.0 + GALACTIC_CENTER_U
    v = (top_angle - elevation) / (top_angle - bottom_angle)
    return Mesh(
        positions=normals * SKY_RADIUS,
        normals=-normals,
        uvs=np.stack([u, v], axis=-1),
        triangles=triangles,
    )


def srgb_to_linear(values: NDArray[np.floating]) -> NDArray[np.floating]:
    return np.where(
        values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4
    )


def linear_to_srgb(values: NDArray[np.floating]) -> NDArray[np.floating]:
    values = np.clip(values, 0.0, 1.0)
    return np.where(
        values <= 0.0031308, values * 12.92, 1.055 * np.power(values, 1.0 / 2.4) - 0.055
    )


def _srgb_image(linear: NDArray[np.floating]) -> Image.Image:
    return Image.fromarray(np.round(linear_to_srgb(linear) * 255.0).astype(np.uint8))


def _jpeg(image: Image.Image, quality: int = JPEG_QUALITY) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue()


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _load(path: Path, mode: str) -> NDArray[np.float64]:
    return np.asarray(Image.open(path).convert(mode), dtype=np.float64) / 255.0


def read_exr(path: Path) -> NDArray[np.float32]:
    """An RGB OpenEXR image as a float array, top row first

    Panda3D reads the EXR. Its float image is copied out through a Portable Float Map,
    which stores the rows bottom first.
    """
    pfm = PfmFile()
    if not pfm.read(Filename.from_os_specific(str(path))):
        raise OSError(f"Panda3D could not read {path}")
    with tempfile.TemporaryDirectory() as directory:
        pfm_path = Path(directory) / "image.pfm"
        if not pfm.write(Filename.from_os_specific(str(pfm_path))):
            raise OSError(f"Panda3D could not write {pfm_path}")
        raw = pfm_path.read_bytes()
    _, size, scale, data = raw.split(b"\n", 3)
    width, height = map(int, size.split())
    dtype = "<f4" if float(scale) < 0 else ">f4"
    return np.frombuffer(data, dtype=dtype).reshape(height, width, 3)[::-1]


def bake_regolith() -> bytes:
    """The regolith's colour with its small scale relief lit by the sun

    The scan's albedo is nearly uniform: its craters and grains are in the height
    and occlusion maps, which a normal map would show but pooltool doesn't render.
    So they are baked in: the albedo is darkened by the occlusion and multiplied by
    how much more or less the sun lights each texel than flat ground. Texture columns
    run along +x and rows along +y, as the ground's texture coordinates are laid out.
    """
    color = srgb_to_linear(_load(fetch(REGOLITH_COLOR), "RGB"))
    occlusion = _load(fetch(REGOLITH_AO), "L")
    height = _load(fetch(REGOLITH_HEIGHT), "L") * REGOLITH_RELIEF

    texel = REGOLITH_TILE / height.shape[1]
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) / (2.0 * texel)
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) / (2.0 * texel)
    normals = normalize(np.stack([-dx, -dy, np.ones_like(dx)], axis=-1))
    lit = np.clip(normals @ SUN, 0.0, None) / SUN[2]

    gray = (color @ np.array([0.2126, 0.7152, 0.0722]))[..., None]
    color = gray + (color - gray) * REGOLITH_SATURATION
    baked = color * (occlusion**0.8 * lit)[..., None]
    baked *= REGOLITH_ALBEDO / baked.mean()
    return _jpeg(_srgb_image(baked))


def _coarse_stars(image: Image.Image) -> bytes:
    scale = STARS_COARSE_WIDTH / image.width
    size = (STARS_COARSE_WIDTH, round(image.height * scale))
    return _jpeg(image.resize(size, Image.Resampling.LANCZOS))


def bake_stars() -> tuple[bytes, bytes, bytes]:
    """The star map, turned to put the south celestial pole at the zenith, cut in three

    Turning the map 180 degrees about the direction of right ascension 0h keeps the sky
    unmirrored and brings the Milky Way's bright centre, at declination -29 degrees,
    up into view. The rows between ``SKY_MAX_ELEVATION`` and ``SKY_MIN_ELEVATION`` are
    kept at full resolution, and those above and below are shrunk to
    ``STARS_COARSE_WIDTH``.
    """
    stars = read_exr(fetch(STARS))[::-1, ::-1]
    top = round(stars.shape[0] * (90.0 - SKY_MAX_ELEVATION) / 180.0)
    bottom = round(stars.shape[0] * (90.0 - SKY_MIN_ELEVATION) / 180.0)
    above, band, below = (
        _srgb_image(np.clip(part * STAR_EXPOSURE - STAR_BLACK_LEVEL, 0.0, 1.0))
        for part in (stars[:top], stars[top:bottom], stars[bottom:])
    )
    return (
        _coarse_stars(above),
        _jpeg(band, STARS_JPEG_QUALITY),
        _coarse_stars(below),
    )


def bake_sun() -> bytes:
    """The sun's disc amid its glare, as brightness, fading to black before the edges

    Its pixels span ``SUN_GLARE_SIZE`` degrees, and the disc is anti-aliased over one
    pixel. It is grey RGB rather than greyscale, which Panda3D would read as linear
    instead of sRGB.
    """
    coords = (np.arange(SUN_TEXTURE_SIZE) + 0.5) / SUN_TEXTURE_SIZE - 0.5
    angle = np.hypot(coords[None, :], coords[:, None]) * SUN_GLARE_SIZE
    radius = SUN_ANGULAR_DIAMETER / 2.0
    pixel = SUN_GLARE_SIZE / SUN_TEXTURE_SIZE
    disc = np.clip((radius - angle) / pixel + 0.5, 0.0, 1.0)
    outside = np.clip(angle - radius, 0.0, None)
    glare = SUN_GLARE_INNER * np.exp(-outside / SUN_GLARE_INNER_WIDTH)
    glare += SUN_GLARE_OUTER * np.exp(-outside / SUN_GLARE_OUTER_WIDTH)
    glare *= 1.0 - smoothstep(0.3 * SUN_GLARE_SIZE, 0.5 * SUN_GLARE_SIZE, angle)
    brightness = np.clip(disc + glare, 0.0, 1.0)
    return _png(_srgb_image(np.repeat(brightness[..., None], 3, axis=-1)))


def bake_earth() -> bytes:
    image = Image.open(fetch(EARTH)).convert("RGB")
    return _jpeg(image.resize((1024, 512), Image.Resampling.LANCZOS))


def bake_table_shadow() -> bytes:
    """Black, opaque in the middle and fading out towards every edge"""
    size = 128
    coords = (np.arange(size) + 0.5) / size
    edge = smoothstep(0.0, 0.3, np.minimum(coords, 1.0 - coords))
    alpha = np.outer(edge, edge) * 0.8
    pixels = np.zeros((size, size, 4), dtype=np.uint8)
    pixels[..., 3] = np.round(alpha * 255.0).astype(np.uint8)
    return _png(Image.fromarray(pixels, "RGBA"))


REPEAT, CLAMP = 10497, 33071


def _to_gltf(points: NDArray[np.float64]) -> NDArray[np.float64]:
    """pooltool's z-up axes to glTF's y-up axes

    Panda3D's loader maps glTF's ``(x, y, z)`` to ``(x, -z, y)``, so pooltool's
    ``(x, y, z)`` is glTF's ``(x, z, -y)``.
    """
    return np.stack([points[..., 0], points[..., 2], -points[..., 1]], axis=-1)


@dataclass(frozen=True)
class Material:
    name: str
    texture: bytes
    mime_type: str
    wrap: tuple[int, int] = (REPEAT, REPEAT)
    roughness: float = 1.0
    double_sided: bool = False
    blend: bool = False


class GltfWriter:
    def __init__(self) -> None:
        self.binary = bytearray()
        self.document: dict = {
            "asset": {"version": "2.0", "generator": "pooltool moon.py"},
            "scene": 0,
            "scenes": [{"name": "moon", "nodes": []}],
            "nodes": [],
            "meshes": [],
            "materials": [],
            "accessors": [],
            "bufferViews": [],
            "buffers": [],
            "images": [],
            "textures": [],
            "samplers": [],
        }
        self.materials: dict[str, int] = {}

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
        normalized: bool = False,
    ) -> int:
        accessor: dict = {
            "bufferView": self._view(array.tobytes(), target),
            "componentType": component_type,
            "count": int(array.shape[0]),
            "type": kind,
        }
        if bounds:
            accessor["min"] = [float(x) for x in array.min(axis=0)]
            accessor["max"] = [float(x) for x in array.max(axis=0)]
        if normalized:
            accessor["normalized"] = True
        self.document["accessors"].append(accessor)
        return len(self.document["accessors"]) - 1

    def material(self, material: Material) -> int:
        """The material's index, adding it the first time

        Materials and images are named ``moon_<name>``: Panda3D caches textures by name,
        so names must not repeat across models.
        """
        if material.name in self.materials:
            return self.materials[material.name]
        document = self.document
        document["samplers"].append(
            {
                "magFilter": 9729,
                "minFilter": 9987,
                "wrapS": material.wrap[0],
                "wrapT": material.wrap[1],
            }
        )
        document["images"].append(
            {
                "name": f"moon_{material.name}",
                "mimeType": material.mime_type,
                "bufferView": self._view(material.texture),
            }
        )
        document["textures"].append(
            {
                "sampler": len(document["samplers"]) - 1,
                "source": len(document["images"]) - 1,
            }
        )
        entry: dict = {
            "name": f"moon_{material.name}",
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": len(document["textures"]) - 1},
                "metallicFactor": 0.0,
                "roughnessFactor": material.roughness,
            },
        }
        if material.double_sided:
            entry["doubleSided"] = True
        if material.blend:
            entry["alphaMode"] = "BLEND"
        document["materials"].append(entry)
        self.materials[material.name] = len(document["materials"]) - 1
        return self.materials[material.name]

    def node(
        self,
        name: str,
        children: list[int] | None = None,
        translation: Vec | None = None,
        mesh: int | None = None,
    ) -> int:
        node: dict = {"name": name}
        if children:
            node["children"] = children
        if translation is not None:
            node["translation"] = [float(x) for x in _to_gltf(translation)]
        if mesh is not None:
            node["mesh"] = mesh
        self.document["nodes"].append(node)
        return len(self.document["nodes"]) - 1

    def mesh(self, name: str, mesh: Mesh, material: Material) -> int:
        positions = _to_gltf(mesh.positions).astype(np.float32)
        attributes = {
            "POSITION": self._accessor(positions, 5126, "VEC3", 34962, bounds=True),
            "NORMAL": self._accessor(
                _to_gltf(mesh.normals).astype(np.float32), 5126, "VEC3", 34962
            ),
            "TEXCOORD_0": self._accessor(
                mesh.uvs.astype(np.float32), 5126, "VEC2", 34962
            ),
        }
        if mesh.colors is not None:
            rgba = np.concatenate(
                [np.clip(mesh.colors, 0.0, 1.0), np.ones((len(mesh.colors), 1))], axis=1
            )
            attributes["COLOR_0"] = self._accessor(
                np.round(rgba * 255.0).astype(np.uint8),
                5121,
                "VEC4",
                34962,
                normalized=True,
            )
        if len(mesh.positions) <= np.iinfo(np.uint16).max:
            indices, index_type = mesh.triangles.astype(np.uint16).reshape(-1), 5123
        else:
            indices, index_type = mesh.triangles.astype(np.uint32).reshape(-1), 5125
        primitive = {
            "attributes": attributes,
            "indices": self._accessor(indices, index_type, "SCALAR", 34963),
            "material": self.material(material),
        }
        self.document["meshes"].append({"name": name, "primitives": [primitive]})
        return len(self.document["meshes"]) - 1

    def root(self, node: int) -> None:
        self.document["scenes"][0]["nodes"].append(node)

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


def main() -> None:
    rng = np.random.default_rng(SEED)
    terrain = Terrain.generate(rng)

    regolith = Material("regolith", bake_regolith(), "image/jpeg")
    stars_above, stars_band, stars_below = bake_stars()
    stars = Material(
        "stars", stars_band, "image/jpeg", wrap=(REPEAT, CLAMP), double_sided=True
    )
    coarse_stars_above = Material(
        "stars_above",
        stars_above,
        "image/jpeg",
        wrap=(REPEAT, CLAMP),
        double_sided=True,
    )
    coarse_stars_below = Material(
        "stars_below",
        stars_below,
        "image/jpeg",
        wrap=(REPEAT, CLAMP),
        double_sided=True,
    )
    sun = Material(
        "sun", bake_sun(), "image/png", wrap=(CLAMP, CLAMP), double_sided=True
    )
    earth = Material(
        "earth", bake_earth(), "image/jpeg", wrap=(REPEAT, CLAMP), roughness=0.7
    )
    shadow = Material(
        "table_shadow",
        bake_table_shadow(),
        "image/png",
        wrap=(CLAMP, CLAMP),
        blend=True,
    )

    writer = GltfWriter()
    sky = writer.node(
        "sky",
        children=[
            writer.node(
                "stars_above",
                mesh=writer.mesh(
                    "stars_above",
                    build_dome(90.0, SKY_MAX_ELEVATION, 18),
                    coarse_stars_above,
                ),
            ),
            writer.node(
                "stars",
                mesh=writer.mesh(
                    "stars",
                    build_dome(SKY_MAX_ELEVATION, SKY_MIN_ELEVATION, 12),
                    stars,
                ),
            ),
            writer.node(
                "stars_below",
                mesh=writer.mesh(
                    "stars_below",
                    build_dome(SKY_MIN_ELEVATION, -90.0, 18),
                    coarse_stars_below,
                ),
            ),
            writer.node(
                "sun",
                translation=SUN_DISC * SUN_DISTANCE,
                mesh=writer.mesh("sun", build_sun(), sun),
            ),
            writer.node(
                "earth",
                translation=EARTH_DIRECTION * EARTH_DISTANCE,
                mesh=writer.mesh("earth", build_earth(), earth),
            ),
            writer.node("sunlight", translation=SUN),
        ],
    )
    for node in (
        writer.node(
            "ground", mesh=writer.mesh("ground", build_ground(terrain), regolith)
        ),
        writer.node(
            "rocks", mesh=writer.mesh("rocks", build_rocks(rng, terrain), regolith)
        ),
        writer.node(
            "table_shadow", mesh=writer.mesh("table_shadow", build_square(), shadow)
        ),
        sky,
    ):
        writer.root(node)

    writer.write(OUTPUT)
    print(f"{OUTPUT} ({OUTPUT.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()

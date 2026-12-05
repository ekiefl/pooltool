from __future__ import annotations

from math import atan2, pi, sqrt

import numpy as np
from numba import jit
from numpy.typing import NDArray

import pooltool.constants as const
from pooltool.events import Event, EventType, ball_off_table_collision
from pooltool.evolution.event_based.cache import CollisionCache
from pooltool.objects.table.components import CushionDirection
from pooltool.objects.table.datatypes import Table
from pooltool.physics.utils import get_airborne_time
from pooltool.system.datatypes import System


@jit(nopython=True, cache=const.use_numba_cache)
def _linear_nose_crossing_time(
    x: float, y: float, vx: float, vy: float, nose: NDArray[np.float64]
) -> float:
    """Time until the track passes over a linear cushion's nose axis.

    ``nose`` is a row of :func:`linear_noses`. The track passes over the cushion if it
    starts on the playing side of the axis, heads for the other side, and crosses the
    axis between the segment's endpoints. Returns ``np.inf`` otherwise.
    """
    p1x, p1y, p2x, p2y, nx, ny = nose[0], nose[1], nose[2], nose[3], nose[4], nose[5]

    d0 = (x - p1x) * nx + (y - p1y) * ny
    dd = vx * nx + vy * ny
    if d0 < 0.0 or dd >= 0.0:
        return np.inf

    t = -d0 / dd
    ax, ay = p2x - p1x, p2y - p1y
    u = ((x + vx * t - p1x) * ax + (y + vy * t - p1y) * ay) / (ax * ax + ay * ay)
    if u < 0.0 or u > 1.0:
        return np.inf

    return t


@jit(nopython=True, cache=const.use_numba_cache)
def _circular_nose_crossing_time(
    x: float, y: float, vx: float, vy: float, nose: NDArray[np.float64]
) -> float:
    """Time until the track passes over a circular cushion's nose circle.

    ``nose`` is a row of :func:`circular_noses`. Balls play from outside the nose
    circle, so the track passes over the cushion if it enters the circle through the
    physical arc. Returns ``np.inf`` otherwise.
    """
    cx, cy, r, arc_start, arc_span = nose[0], nose[1], nose[2], nose[3], nose[4]

    px, py = x - cx, y - cy
    C = px * px + py * py - r * r
    if C <= 0.0:
        return np.inf

    A = vx * vx + vy * vy
    B = 2.0 * (px * vx + py * vy)
    disc = B * B - 4.0 * A * C
    if disc <= 0.0:
        return np.inf

    t = (-B - sqrt(disc)) / (2.0 * A)
    if t < 0.0:
        return np.inf

    azimuth = atan2(py + vy * t, px + vx * t)
    if (azimuth - arc_start) % (2.0 * pi) > arc_span:
        return np.inf

    return t


@jit(nopython=True, cache=const.use_numba_cache)
def ball_off_table_time(
    rvw: NDArray[np.float64],
    s: int,
    linear: NDArray[np.float64],
    circular: NDArray[np.float64],
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    pocket_a: NDArray[np.float64],
    pocket_b: NDArray[np.float64],
    pocket_r: NDArray[np.float64],
    R: float,
    g: float,
) -> float:
    """Time until an airborne ball collides with the off-table boundary.

    The boundary is the cushions' nose axes, with the gaps the cushions leave at the
    pocket mouths closed by the cushions' outer edges. The ball leaves the table when
    its center passes over a cushion or out through a pocket mouth, unless its flight
    carries it into a pocket, in which case it leaves the table when it flies out the
    far side of the pocket instead. All of that is cheap because an airborne ball has
    no horizontal acceleration: seen from above, its track is a straight line
    ``p(t) = (x, y) + (vx, vy) t``.

    Cushions: once the ball's center is past a cushion's nose axis, the normal of any
    contact with that cushion's nose points away from the table, so the ball cannot be
    turned back. A linear cushion's nose axis is the line between its endpoints, and the
    crossing is a linear solve. A circular cushion's nose axis is its nose circle, and
    the crossing is the entry root of a quadratic. A crossing counts only where the
    cushion exists, *i.e.* between a linear cushion's endpoints or on a circular
    cushion's physical arc, and only from the side balls play from. Following the
    cushions rather than the edges of the playing surface matters at the pockets,
    where the jaws reach beyond the playing surface: a ball in a pocket mouth is past
    the edge but still on the table.

    Outer edges: for each edge (see :func:`off_table_bounds`) the ball moves toward,
    the crossing is a linear solve, e.g. ``t = (x_min - x) / vx`` when ``vx < 0``.
    Only a ball heading out through a pocket mouth reaches an outer edge before it
    passes over a cushion. An edge crossing is clamped at zero for a ball that is
    already outside and moving away.

    The soonest of these crossings is ``t_cross``.

    Pockets: a pocket is a circle of center ``(a, b)`` and radius ``r``, and a line
    crosses a circle at the roots of a quadratic. With ``d = (x - a, y - b)``,

        ``(v . v) t^2 + 2 (d . v) t + (d . d - r^2) = 0``

    gives the entry and exit times ``t_in <= t_out``. A pocket only matters if the
    ball actually passes through it on its way off the table: the ball must still
    be short of the pocket when it crosses the boundary (``t_out > t_cross``) and must
    reach it before landing (``t_in <= t_land``). Then the ball leaves the table at
    ``t_out`` rather than ``t_cross``. A pocket the track misses, one the ball has
    already flown past, or one it would only reach after landing changes nothing.
    A diabolical pocket in the interior of the playing surface is always one the ball
    has already flown past by the time it reaches the boundary, so it never opens it.

    This function knows nothing about pocketing. A ball that lands or dips into the
    pocket while inside the circle is still assigned its circle-exit time here; the
    pocket detector reports an earlier time for it, and if the two coincide the
    event priority in :mod:`pooltool.evolution.event_based.detect.detector` ranks
    the pocket event first.

    Args:
        linear: The linear cushions' nose axes (see :func:`linear_noses`).
        circular: The circular cushions' nose circles (see :func:`circular_noses`).

    Returns:
        The time until the ball leaves the table, or ``np.inf`` if the ball is not
        airborne or has no horizontal velocity.
    """
    if s != const.airborne:
        return np.inf

    x, y = rvw[0, 0], rvw[0, 1]
    vx, vy = rvw[1, 0], rvw[1, 1]

    if vx == 0.0 and vy == 0.0:
        return np.inf

    t_edge = np.inf
    if vx < 0.0:
        t_edge = min(t_edge, (x_min - x) / vx)
    elif vx > 0.0:
        t_edge = min(t_edge, (x_max - x) / vx)
    if vy < 0.0:
        t_edge = min(t_edge, (y_min - y) / vy)
    elif vy > 0.0:
        t_edge = min(t_edge, (y_max - y) / vy)

    t_cross = max(t_edge, 0.0)
    for i in range(linear.shape[0]):
        t_cross = min(t_cross, _linear_nose_crossing_time(x, y, vx, vy, linear[i]))
    for i in range(circular.shape[0]):
        t_cross = min(t_cross, _circular_nose_crossing_time(x, y, vx, vy, circular[i]))

    t_land = get_airborne_time(rvw, R, g)

    A = vx * vx + vy * vy
    t_off = t_cross
    for i in range(pocket_a.shape[0]):
        px = x - pocket_a[i]
        py = y - pocket_b[i]
        B = 2.0 * (px * vx + py * vy)
        C = px * px + py * py - pocket_r[i] * pocket_r[i]
        disc = B * B - 4.0 * A * C
        if disc <= 0.0:
            continue
        root = sqrt(disc)
        t_in = (-B - root) / (2.0 * A)
        t_out = (-B + root) / (2.0 * A)
        if t_out <= t_cross or t_in > t_land:
            continue
        t_off = max(t_off, t_out)

    return t_off


def linear_noses(table: Table) -> NDArray[np.float64]:
    """The linear cushions' nose axes as rows for the jitted solver.

    Each row is ``(p1x, p1y, p2x, p2y, nx, ny)``: the segment's endpoints, and the unit
    normal of its axis that points to the side balls play from. That side is the one
    the cushion's ``direction`` admits collisions from, which for a pocket jaw faces
    the pocket mouth rather than the middle of the table. A cushion playable from both
    sides is left out, since a ball crossing it has not left anything.
    """
    segments = [
        segment
        for segment in table.cushion_segments.linear.values()
        if segment.direction != CushionDirection.BOTH
    ]
    p1 = np.array([segment.p1 for segment in segments]).reshape(-1, 3)
    p2 = np.array([segment.p2 for segment in segments]).reshape(-1, 3)
    normals = np.array(
        [(segment.lx, segment.ly) for segment in segments], dtype=np.float64
    ).reshape(-1, 2)
    sides = np.array(
        [
            1.0 if segment.direction == CushionDirection.SIDE2 else -1.0
            for segment in segments
        ]
    )
    normals *= (sides / np.linalg.norm(normals, axis=1))[:, None]
    return np.hstack([p1[:, :2], p2[:, :2], normals])


def circular_noses(table: Table) -> NDArray[np.float64]:
    """The circular cushions' nose circles as rows for the jitted solver.

    Each row is ``(cx, cy, radius, arc_start, arc_span)``.
    """
    rows = [
        [
            segment.center[0],
            segment.center[1],
            segment.radius,
            segment.arc_start,
            segment.arc_span,
        ]
        for segment in table.cushion_segments.circular.values()
    ]
    return np.array(rows, dtype=np.float64).reshape(-1, 5)


def off_table_bounds(table: Table) -> tuple[float, float, float, float]:
    """The cushions' outer edges, where a ball heading out through a pocket mouth leaves.

    The cushions' nose axes bound the table everywhere but the pocket mouths. These
    edges close the mouths: they are the smallest axis-aligned rectangle around every
    linear cushion. The rails span the playing surface, and the pocket jaws run back to
    the cushions' outer edge.

    Returns:
        ``(x_min, x_max, y_min, y_max)``.
    """
    points = np.array(
        [
            point
            for segment in table.cushion_segments.linear.values()
            for point in (segment.p1, segment.p2)
        ]
    )
    x_min, y_min, _ = points.min(axis=0)
    x_max, y_max, _ = points.max(axis=0)
    return float(x_min), float(x_max), float(y_min), float(y_max)


def pocket_circles(
    table: Table,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """The pocket centers and radii as arrays ``(a, b, r)``, for the jitted solver."""
    pockets = list(table.pockets.values())
    a = np.array([pocket.a for pocket in pockets], dtype=np.float64)
    b = np.array([pocket.b for pocket in pockets], dtype=np.float64)
    r = np.array([pocket.radius for pocket in pockets], dtype=np.float64)
    return a, b, r


def get_next_ball_off_table_event(
    shot: System, collision_cache: CollisionCache
) -> Event:
    """Detect the next airborne ball leaving the table.

    Only invoked when ``EventDetector.is_3d`` is True, since only airborne balls can
    leave the table. For the same reason, the boundary is only built when an airborne
    ball needs checking.
    """
    cache = collision_cache.times.setdefault(EventType.BALL_OFF_TABLE, {})

    stale = [ball for ball in shot.balls.values() if (ball.id,) not in cache]
    airborne = [ball for ball in stale if ball.state.s == const.airborne]
    for ball in stale:
        if ball.state.s != const.airborne:
            cache[(ball.id,)] = np.inf

    if airborne:
        linear = linear_noses(shot.table)
        circular = circular_noses(shot.table)
        x_min, x_max, y_min, y_max = off_table_bounds(shot.table)
        pocket_a, pocket_b, pocket_r = pocket_circles(shot.table)

        for ball in airborne:
            dtau_E = ball_off_table_time(
                ball.state.rvw,
                ball.state.s,
                linear,
                circular,
                x_min,
                x_max,
                y_min,
                y_max,
                pocket_a,
                pocket_b,
                pocket_r,
                ball.params.R,
                ball.params.g,
            )
            cache[(ball.id,)] = shot.t + dtau_E

    obj_ids = min(cache, key=lambda k: cache[k])

    return ball_off_table_collision(
        ball=shot.balls[obj_ids[0]],
        time=cache[obj_ids],
    )

from __future__ import annotations

import attrs
import numpy as np

import pooltool.ptmath as ptmath
from pooltool.events import Event, EventType, null_event
from pooltool.evolution.event_based.cache import CollisionCache, TransitionCache
from pooltool.evolution.event_based.detect.ball_ball import (
    get_next_ball_ball_event,
)
from pooltool.evolution.event_based.detect.ball_cushion import (
    get_next_ball_circular_cushion_event,
    get_next_ball_linear_cushion_event,
)
from pooltool.evolution.event_based.detect.ball_off_table import (
    get_next_ball_off_table_event,
)
from pooltool.evolution.event_based.detect.ball_pocket import (
    get_next_ball_pocket_event,
)
from pooltool.evolution.event_based.detect.ball_table import (
    get_next_ball_table_event,
)
from pooltool.evolution.event_based.detect.stick_ball import (
    get_next_stick_ball_event,
)
from pooltool.physics.utils import get_ball_energy
from pooltool.system.datatypes import System


def _get_event_priority(event: Event, shot: System) -> tuple[int, float]:
    """Compute priority for an event to resolve ties among simultaneous events.

    Returns a tuple (tier, energy) where:
    - Lower tier = higher priority
    - Higher energy = higher priority within the same tier

    Priority tiers:
    - Tier 1: STICK_BALL (always first)
    - Tier 2: Transitions and BALL_POCKET (can resolve without affecting others)
    - Tier 3: BALL_OFF_TABLE (likewise, but a ball leaving the table through a
      pocket at the same instant is pocketed, so it ranks below BALL_POCKET)
    - Tier 4: BALL_BALL, ball-cushion collisions, and BALL_TABLE

    BALL_TABLE sits with the collisions rather than in tier 2 because a landing
    changes the ball's velocity, and so would change the outcome of any collision
    the ball has at the same instant. Within tier 4, two events on the same ball
    have equal energy and their order is left to the candidate list; this is safe
    because resolving either event invalidates the other, which is then recomputed
    from the new state and resolved when it is next due. Simultaneous impacts have
    no single physical order, so the simulation only promises that both are
    resolved.

    The energy of a single-ball event is that ball's mechanical energy. The energy
    of a BALL_BALL event is the kinetic energy of the pair's relative motion,
    ``0.5 * mu * |v1 - v2|^2`` with ``mu`` the reduced mass, which is the energy
    available to the collision.

    Args:
        event: The event to compute priority for.
        shot: The system state at the time the event was detected.

    Returns:
        A tuple of (tier, energy) for sorting.
    """
    event_type = event.event_type

    if event_type == EventType.NONE:
        return (99, 0.0)

    if event_type == EventType.STICK_BALL:
        return (1, shot.cue.V0**2)

    if event_type == EventType.BALL_POCKET:
        ball_id = event.ids[0]
        ball = shot.balls[ball_id]
        energy = get_ball_energy(
            ball.state.rvw, ball.params.R, ball.params.m, ball.params.g
        )
        return (2, energy)

    if event_type == EventType.BALL_OFF_TABLE:
        ball_id = event.ids[0]
        ball = shot.balls[ball_id]
        energy = get_ball_energy(
            ball.state.rvw, ball.params.R, ball.params.m, ball.params.g
        )
        return (3, energy)

    if event_type.is_transition():
        ball_id = event.ids[0]
        ball = shot.balls[ball_id]
        energy = get_ball_energy(
            ball.state.rvw, ball.params.R, ball.params.m, ball.params.g
        )
        return (2, energy)

    if event_type == EventType.BALL_BALL:
        ball1_id, ball2_id = event.ids
        ball1 = shot.balls[ball1_id]
        ball2 = shot.balls[ball2_id]
        m1, m2 = ball1.params.m, ball2.params.m
        reduced_mass = m1 * m2 / (m1 + m2)
        v1 = ball1.state.rvw[1]
        v2 = ball2.state.rvw[1]
        energy = 0.5 * reduced_mass * ptmath.squared_norm3d(v1 - v2)
        return (4, energy)

    if event_type in (
        EventType.BALL_LINEAR_CUSHION,
        EventType.BALL_CIRCULAR_CUSHION,
        EventType.BALL_TABLE,
    ):
        ball_id = event.ids[0]
        ball = shot.balls[ball_id]
        energy = get_ball_energy(
            ball.state.rvw, ball.params.R, ball.params.m, ball.params.g
        )
        return (4, energy)

    return (99, 0.0)


@attrs.define
class EventDetector:
    """Orchestrates per-event-type detection.

    ``get_next_event`` adds the 3D-only detectors (ball-table and ball-off-table) and
    passes ``is_3d`` to the detectors that have separate 2D and 3D variants (ball-ball
    and ball-linear-cushion).

    Attributes:
        is_3d:
            Whether to dispatch to 3D detection variants. Set by ``SimulationEngine`` at
            construction.
    """

    is_3d: bool = True

    @classmethod
    def default(cls) -> EventDetector:
        return cls()

    def get_next_event(
        self,
        shot: System,
        *,
        transition_cache: TransitionCache | None = None,
        collision_cache: CollisionCache | None = None,
    ) -> Event:
        """Return the soonest event across all event types.

        If multiple events occur at the same time, ties are broken by
        :func:`_get_event_priority`.
        """
        if transition_cache is None:
            transition_cache = TransitionCache.create(shot)
        if collision_cache is None:
            collision_cache = CollisionCache.create()

        candidates: list[Event] = []

        # Stick-ball collisions only occur at t=0 (shot initiation), so we skip
        # this check after the first timestep as an optimization. Other collision
        # types are always checked because they can occur at any time during
        # simulation. Note: even at t=0, we still call the remaining detection
        # functions to fully populate the collision cache, which is needed by
        # debug/introspection tools.
        if shot.t == 0:
            candidates.append(get_next_stick_ball_event(shot, collision_cache))

        candidates.append(transition_cache.get_next())
        candidates.append(
            get_next_ball_linear_cushion_event(shot, collision_cache, is_3d=self.is_3d)
        )
        candidates.append(get_next_ball_circular_cushion_event(shot, collision_cache))
        candidates.append(get_next_ball_pocket_event(shot, collision_cache))
        candidates.append(
            get_next_ball_ball_event(shot, collision_cache, is_3d=self.is_3d)
        )
        if self.is_3d:
            candidates.append(get_next_ball_table_event(shot, collision_cache))
            candidates.append(get_next_ball_off_table_event(shot, collision_cache))

        min_time = min(event.time for event in candidates)

        if min_time == np.inf:
            return null_event(time=np.inf)

        simultaneous = [e for e in candidates if e.time == min_time]

        if len(simultaneous) == 1:
            return simultaneous[0]

        def sort_key(e: Event) -> tuple[int, float]:
            tier, energy = _get_event_priority(e, shot)
            return (tier, -energy)

        return min(simultaneous, key=sort_key)

import numpy as np

import pooltool.constants as const
import pooltool.ptmath as ptmath
from pooltool.events.datatypes import EventType
from pooltool.events.filter import by_ball, by_type, filter_events, filter_type
from pooltool.objects.ball.datatypes import Ball, BallState
from pooltool.ruleset.datatypes import ShotConstraints
from pooltool.system.datatypes import System
from pooltool.utils.strenum import StrEnum, auto


def get_pocketed_ball_ids_during_shot(
    shot: System, exclude: set[str] | None = None
) -> list[str]:
    """Get list of ball IDs pocketed during the shot

    See also get_pocketed_ball_ids
    """
    if exclude is None:
        exclude = set()

    return [
        event.agents[0].id
        for event in filter_type(shot.events, EventType.BALL_POCKET)
        if event.agents[0].id not in exclude
    ]


def get_pocketed_ball_ids(shot: System) -> list[str]:
    """Get list of ball IDs that are in the pocketed state (by end of shot)

    See also get_pocketed_ball_ids_during_shot
    """
    return [ball.id for ball in shot.balls.values() if ball.state.s == const.pocketed]


def get_off_table_ball_ids_during_shot(
    shot: System, exclude: set[str] | None = None
) -> list[str]:
    """Get list of ball IDs that left the table during the shot

    A ball leaves the table by flying over the cushions, which only happens in 3D
    simulations.
    """
    if exclude is None:
        exclude = set()

    return [
        event.agents[0].id
        for event in filter_type(shot.events, EventType.BALL_OFF_TABLE)
        if event.agents[0].id not in exclude
    ]


def get_out_of_play_ball_ids(shot: System) -> list[str]:
    """Get list of ball IDs that are pocketed or off the table (by end of shot)"""
    return [
        ball.id for ball in shot.balls.values() if ball.state.s in const.out_of_play
    ]


def get_id_of_first_ball_hit(shot: System, cue: str = "cue") -> str | None:
    cue_collisions = filter_events(
        shot.events,
        by_ball(cue),
        by_type(EventType.BALL_BALL),
    )

    if not len(cue_collisions):
        return None

    id1, id2 = cue_collisions[0].ids
    return id1 if id1 != cue else id2


def is_ball_pocketed(shot: System, ball_id: str) -> bool:
    return any(
        ball_id == event.agents[0].id
        for event in filter_type(shot.events, EventType.BALL_POCKET)
    )


def is_ball_off_table(shot: System, ball_id: str) -> bool:
    return any(
        ball_id == event.agents[0].id
        for event in filter_type(shot.events, EventType.BALL_OFF_TABLE)
    )


def is_ball_pocketed_in_pocket(shot: System, ball_id: str, pocket_id: str) -> bool:
    for event in filter_type(shot.events, EventType.BALL_POCKET):
        agent1, agent2 = event.ids
        if ball_id == agent1 and pocket_id == agent2:
            return True
    return False


def is_target_group_hit_first(
    shot: System, target_balls: tuple[str, ...], cue: str
) -> bool:
    return get_id_of_first_ball_hit(shot, cue=cue) in target_balls


def respot(
    shot: System, ball_id: str, x: float, y: float, z: float | None = None
) -> None:
    """Place a ball at rest at the given position

    The position is not checked against the other balls; see :func:`spot_ball` for a
    placement that avoids them.

    Args:
        z:
            If not provided, z is set to the ball's radius
    """
    R = shot.balls[ball_id].params.R

    if z is None:
        z = R

    if z > R:
        # TODO(Evan)
        raise NotImplementedError("No airborne state exists")
        #  state = "airborne"
    else:
        state = const.stationary

    shot.balls[ball_id].state.rvw[0] = [x, y, z]
    shot.balls[ball_id].state.s = state


def head_string(shot: System) -> float:
    """The y-coordinate of the head string

    The head string runs across the table a quarter of its length from the head rail,
    which is the rail the cue ball is racked nearest. The area between them is the
    kitchen.
    """
    return shot.table.l / 4


def is_beyond_head_string_at_start(shot: System, ball_id: str) -> bool:
    """Whether the ball began the shot on or beyond the head string

    A ball resting on the head string counts as beyond it.
    """
    return shot.balls[ball_id].history[0].rvw[0, 1] >= head_string(shot)


def foot_spot(shot: System) -> tuple[float, float]:
    """The foot spot, where the rack's apex ball sits"""
    return shot.table.w / 2, shot.table.l * 3 / 4


def head_spot(shot: System) -> tuple[float, float]:
    """The head spot, the centre of the head string"""
    return shot.table.w / 2, shot.table.l / 4


def center_spot(shot: System) -> tuple[float, float]:
    """The centre spot, in the middle of the table"""
    return shot.table.w / 2, shot.table.l / 2


def is_ball_occupying(
    shot: System, x: float, y: float, exclude: set[str] | None = None
) -> str | None:
    """The id of the ball in play that a ball placed at ``(x, y)`` would overlap

    None if the position is free.
    """
    if exclude is None:
        exclude = set()

    for ball in shot.balls.values():
        if ball.id in exclude or ball.state.s in const.out_of_play:
            continue
        bx, by = ball.state.rvw[0, :2]
        if np.hypot(x - bx, y - by) < 2 * ball.params.R:
            return ball.id

    return None


def spot_ball(
    shot: System, ball_id: str, spot: tuple[float, float], toward_foot_rail: bool
) -> None:
    """Spot a ball on ``spot``, or as close to it as the other balls allow

    The search runs along the long string, from the spot toward the foot rail when
    ``toward_foot_rail`` is true and otherwise toward the head rail, and turns around
    if that whole stretch is blocked. With the foot spot and ``toward_foot_rail`` this
    is the procedure of WPA Rules of Play 1.5.
    """
    R = shot.balls[ball_id].params.R
    x, y_spot = spot
    others = [
        ball
        for ball in shot.balls.values()
        if ball.id != ball_id and ball.state.s not in const.out_of_play
    ]

    def is_free(y: float) -> bool:
        candidate = np.array([[x, y, R]])
        return not any(
            ptmath.is_overlapping(candidate, other.state.rvw, R, other.params.R)
            for other in others
        )

    step = 1e-3
    up = np.arange(y_spot, shot.table.l - R, step).tolist()
    down = np.arange(y_spot, R, -step).tolist()
    first, second = (up, down) if toward_foot_rail else (down, up)
    for y in (*first, *second):
        if is_free(y):
            respot(shot, ball_id, x, y)
            return

    raise ValueError(f"No room on the long string to spot ball '{ball_id}'")


def get_ball_ids_on_table(
    shot: System, at_start: bool, exclude: set[str] | None = None
) -> set[str]:
    history_idx = 0 if at_start else -1
    return {
        ball.id
        for ball in shot.balls.values()
        if ball.history[history_idx].s in const.on_table
        and (exclude is None or ball.id not in exclude)
    }


class StateProbe(StrEnum):
    CURRENT = auto()
    START = auto()
    END = auto()


def _probe_ball_state(ball: Ball, when: StateProbe, simulated: bool) -> BallState:
    if not simulated:
        return ball.state

    if when is StateProbe.CURRENT:
        return ball.state
    elif when is StateProbe.START:
        return ball.history[0]
    else:
        return ball.history[-1]


def get_lowest_ball(shot: System, when: StateProbe) -> Ball:
    """Get the lowest ball on the table at start or end of shot

    Args:
        at_start:
            If True, the lowest ball on the table at t=0 is calculated. If False,
            the lowest ball at the end of the shot (t=inf) is calculated. The latter
            returns a different result if the lowest ball on the table was pocketed
    """
    _dummy = "10000"
    lowest = Ball.dummy(id=_dummy)

    for ball in shot.balls.values():
        if ball.id == "cue":
            continue
        if _probe_ball_state(ball, when, shot.simulated).s not in const.on_table:
            continue
        if int(ball.id) < int(lowest.id):
            lowest = ball

    assert lowest.id != _dummy, "No numbered balls on table"

    return lowest


def get_highest_ball(shot: System, at_start: bool) -> Ball:
    """Get the highest ball on the table at start or end of shot

    Args:
        at_start:
            If True, the highest ball on the table at t=0 is calculated. If False,
            the highest ball at the end of the shot (t=inf) is calculated. The latter
            returns a different result if the highest ball on the table was pocketed
    """
    _dummy = "0"
    highest = Ball.dummy(id=_dummy)

    history_idx = 0 if at_start else -1
    for ball in shot.balls.values():
        if ball.id == "cue":
            continue
        if ball.history[history_idx].s not in const.on_table:
            continue
        if int(ball.id) > int(highest.id):
            highest = ball

    assert highest.id != _dummy, "No numbered balls on table"

    return highest


def is_lowest_hit_first(shot: System) -> bool:
    if (ball_id := get_id_of_first_ball_hit(shot, cue="cue")) is None:
        return False

    return get_lowest_ball(shot, when=StateProbe.START).id == ball_id


def balls_that_hit_cushion(shot: System, exclude: set[str] | None = None) -> set[str]:
    if exclude is None:
        exclude = set()

    numbered_ball_ids = [
        ball.id for ball in shot.balls.values() if ball.id not in exclude
    ]

    cushion_events = filter_events(
        shot.events,
        by_type([EventType.BALL_LINEAR_CUSHION, EventType.BALL_CIRCULAR_CUSHION]),
        by_ball(numbered_ball_ids),
    )

    return {event.agents[0].id for event in cushion_events}


def is_ball_hit(shot: System) -> bool:
    return bool(len(filter_events(shot.events, by_type(EventType.BALL_BALL))))


def is_numbered_ball_pocketed(shot: System) -> bool:
    return bool(len(get_pocketed_ball_ids_during_shot(shot, exclude={"cue"})))


def is_shot_called_if_required(shot_constraints: ShotConstraints) -> bool:
    if not shot_constraints.call_shot:
        return True

    return not (
        shot_constraints.ball_call is None or shot_constraints.pocket_call is None
    )

"""Hand-built shots for ruleset tests.

Shots are assembled from their events and end states rather than simulated, so a ball
can leave the table without running the 3D engine.
"""

import pooltool.constants as const
from pooltool.events.factory import (
    ball_ball_collision,
    ball_linear_cushion_collision,
    ball_off_table_collision,
    ball_pocket_collision,
)
from pooltool.objects import Ball, Cue, Table
from pooltool.system.datatypes import System

TABLE = Table.default()
W, L = TABLE.w, TABLE.l


def make_shot(
    object_balls: tuple[str, ...],
    down: tuple[str, ...] = (),
    **positions: tuple[float, float],
) -> System:
    """A cue ball and the given object balls, the latter in a row clear of the spots.

    Balls in ``down`` start the shot pocketed. Keyword arguments override a ball's
    position. The state at the start of the shot is recorded in each ball's history.
    """
    balls = {}
    for i, ball_id in enumerate(object_balls):
        xy = (0.1 + 0.05 * i, 0.6 * L)
        balls[ball_id] = Ball.create(ball_id, xy=xy)
    balls["cue"] = Ball.create("cue", xy=(W / 2, L / 4))
    for ball_id, xy in positions.items():
        balls[ball_id] = Ball.create(ball_id, xy=xy)
    for ball_id in down:
        balls[ball_id].state.s = const.pocketed
    for ball in balls.values():
        ball.history.add(ball.state)
    return System(cue=Cue(cue_ball_id="cue"), table=TABLE, balls=balls)


def hit(shot: System, ball_id: str, other_id: str, t: float) -> None:
    event = ball_ball_collision(shot.balls[ball_id], shot.balls[other_id], t)
    shot.events.append(event)


def rail(shot: System, ball_id: str, t: float) -> None:
    cushion = TABLE.cushion_segments.linear["3"]
    shot.events.append(ball_linear_cushion_collision(shot.balls[ball_id], cushion, t))


def pocket(shot: System, ball_id: str, t: float, pocket_id: str = "lb") -> None:
    shot.events.append(
        ball_pocket_collision(shot.balls[ball_id], TABLE.pockets[pocket_id], t)
    )
    shot.balls[ball_id].state.s = const.pocketed


def off_table(shot: System, ball_id: str, t: float) -> None:
    shot.events.append(ball_off_table_collision(shot.balls[ball_id], t))
    shot.balls[ball_id].state.s = const.off_table


def four_to_a_rail(
    shot: System, ball_ids: tuple[str, ...] = ("2", "3", "4", "5")
) -> None:
    for i, ball_id in enumerate(ball_ids):
        rail(shot, ball_id, 0.5 + 0.1 * i)

import pytest

import pooltool.constants as c
from pooltool.objects import Ball, Cue, Table
from pooltool.ruleset.sandbox import _RulelessMode
from pooltool.ruleset.utils import head_spot
from pooltool.system.datatypes import System

TABLE = Table.default()
R = Ball.create("cue").params.R


def _shot(cue_ball_id: str) -> System:
    """The cued ball pocketed, another ball sitting on the head spot."""
    balls = {
        "cue": Ball.create("cue", xy=(0.3, 0.3)),
        "1": Ball.create("1", xy=(0.6, 0.6)),
        "2": Ball.create("2", xy=(TABLE.w / 2, TABLE.l / 4)),
    }
    balls[cue_ball_id].state.s = c.pocketed
    return System(cue=Cue(cue_ball_id=cue_ball_id), table=TABLE, balls=balls)


@pytest.mark.parametrize("cue_ball_id", ["cue", "1"])
def test_the_cued_ball_is_respotted_clear_of_the_head_spot(cue_ball_id: str):
    shot = _shot(cue_ball_id)

    _RulelessMode().respot_balls(shot)

    ball = shot.balls[cue_ball_id]
    assert ball.state.s == c.stationary
    x, y = ball.state.rvw[0, :2]
    assert x == pytest.approx(head_spot(shot)[0])
    assert abs(y - head_spot(shot)[1]) >= 2 * R - 1e-9


def test_other_pocketed_balls_stay_down():
    shot = _shot("cue")
    shot.balls["1"].state.s = c.pocketed

    _RulelessMode().respot_balls(shot)

    assert shot.balls["1"].state.s == c.pocketed

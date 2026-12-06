import pytest

from pooltool.objects import Ball, Cue, Table
from pooltool.ruleset.utils import foot_spot, head_spot, spot_ball
from pooltool.system.datatypes import System

TABLE = Table.default()
R = Ball.create("cue").params.R


def system_with(**positions: tuple[float, float]) -> System:
    """A cue ball off in a corner plus balls at the given positions."""
    balls = {"cue": Ball.create("cue", xy=(0.1, 0.1))}
    for ball_id, xy in positions.items():
        balls[ball_id] = Ball.create(ball_id, xy=xy)
    balls["9"] = Ball.create("9", xy=(0.2, 0.1))
    return System(cue=Cue(cue_ball_id="cue"), table=TABLE, balls=balls)


def position(shot: System, ball_id: str) -> tuple[float, float]:
    x, y = shot.balls[ball_id].state.rvw[0, :2]
    return x, y


def test_free_spot_is_used_as_is():
    shot = system_with()

    spot_ball(shot, "9", foot_spot(shot), True)

    assert position(shot, "9") == pytest.approx(foot_spot(shot))


def test_blocked_spot_moves_down_the_long_string_first():
    x, y = foot_spot(system_with())
    shot = system_with(**{"1": (x, y)})

    spot_ball(shot, "9", foot_spot(shot), True)

    sx, sy = position(shot, "9")
    assert sx == pytest.approx(x)
    assert sy == pytest.approx(y + 2 * R, abs=1e-3)


def test_fully_blocked_stretch_turns_around():
    x, y = foot_spot(system_with())
    first = y + 0.01
    blockers = {str(i + 1): (x, first + 2 * R * i) for i in range(8)}
    shot = system_with(**blockers)

    spot_ball(shot, "9", foot_spot(shot), True)

    sx, sy = position(shot, "9")
    assert sx == pytest.approx(x)
    assert sy == pytest.approx(first - 2 * R, abs=1e-3)


def test_head_spot_search_runs_toward_the_head_rail():
    x, y = head_spot(system_with())
    shot = system_with(**{"1": (x, y)})

    spot_ball(shot, "cue", head_spot(shot), False)

    sx, sy = position(shot, "cue")
    assert sx == pytest.approx(x)
    assert sy == pytest.approx(y - 2 * R, abs=1e-3)

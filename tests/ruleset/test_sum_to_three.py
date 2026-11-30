"""Sum to three, checked on hand-built strokes."""

import pytest
from ruleset._helpers import hit, off_table, rail

import pooltool.constants as const
from pooltool.objects import Ball, Cue, Table
from pooltool.objects.table.datatypes import TableType
from pooltool.ruleset.datatypes import Player
from pooltool.ruleset.sum_to_three import Reason, _SumToThree
from pooltool.ruleset.utils import foot_spot, head_spot
from pooltool.system.datatypes import System

BILLIARD = Table.default(TableType.BILLIARD)
PLAYERS = [Player("A"), Player("B")]


def stroke(**positions: tuple[float, float]) -> System:
    """Cue and object balls in the starting position, overridden by ``positions``."""
    xy = {"cue": head_spot_xy(), "object": foot_spot_xy()}
    xy.update(positions)
    balls = {ball_id: Ball.create(ball_id, xy=pos) for ball_id, pos in xy.items()}
    for ball in balls.values():
        ball.history.add(ball.state)
    return System(cue=Cue(cue_ball_id="cue"), table=BILLIARD, balls=balls)


def head_spot_xy() -> tuple[float, float]:
    return BILLIARD.w / 2, BILLIARD.l / 4


def foot_spot_xy() -> tuple[float, float]:
    return BILLIARD.w / 2, 3 * BILLIARD.l / 4


def game() -> _SumToThree:
    return _SumToThree(players=list(PLAYERS))


def position(shot: System, ball_id: str) -> tuple[float, float]:
    x, y = shot.balls[ball_id].state.rvw[0, :2]
    return x, y


def three_cushions_between_them(shot: System) -> None:
    rail(shot, "cue", 0.1)
    hit(shot, "cue", "object", 0.2)
    rail(shot, "cue", 0.3)
    rail(shot, "object", 0.4)


def test_three_cushions_in_total_is_a_point():
    shot = stroke()
    three_cushions_between_them(shot)

    g = game()
    g.process_and_advance(shot)

    assert g.shot_info.legal
    assert not g.shot_info.turn_over
    assert g.shot_info.score["A"] == 1
    assert g.active_player.name == "A"


@pytest.mark.parametrize("cushions", [2, 4])
def test_other_cushion_counts_pass_the_turn(cushions: int):
    shot = stroke()
    hit(shot, "cue", "object", 0.1)
    for i in range(cushions):
        rail(shot, "cue", 0.2 + 0.1 * i)

    g = game()
    g.process_and_advance(shot)

    assert g.shot_info.legal
    assert g.shot_info.turn_over
    assert g.shot_info.score["A"] == 0
    assert g.active_player.name == "B"


def test_no_contact_passes_the_turn():
    shot = stroke()
    for i in range(3):
        rail(shot, "cue", 0.1 + 0.1 * i)

    g = game()
    g.process_and_advance(shot)

    assert g.shot_info.turn_over
    assert g.shot_info.score["A"] == 0


def test_a_point_with_a_ball_off_the_table_does_not_count():
    shot = stroke()
    three_cushions_between_them(shot)
    off_table(shot, "object", 0.5)

    g = game()
    g.process_and_advance(shot)

    assert not g.shot_info.legal
    assert g.shot_info.reason == Reason.BALLS_OUTSIDE
    assert g.shot_info.turn_over
    assert g.shot_info.score["A"] == 0


@pytest.mark.parametrize("ball_id, spot", [("cue", head_spot), ("object", foot_spot)])
def test_jumped_ball_returns_to_its_starting_spot(ball_id, spot):
    shot = stroke(cue=(0.3, 0.3), object=(0.9, 2.0))
    hit(shot, "cue", "object", 0.1)
    off_table(shot, ball_id, 0.5)

    g = game()
    g.process_and_advance(shot)

    assert shot.balls[ball_id].state.s == const.stationary
    assert position(shot, ball_id) == pytest.approx(spot(shot))


def test_jumped_ball_takes_the_other_spot_when_its_own_is_occupied():
    shot = stroke(cue=foot_spot_xy(), object=(0.9, 2.0))
    hit(shot, "cue", "object", 0.1)
    off_table(shot, "object", 0.5)

    g = game()
    g.process_and_advance(shot)

    assert position(shot, "object") == pytest.approx(head_spot(shot))
    assert position(shot, "cue") == pytest.approx(foot_spot(shot))


def test_both_balls_off_the_table_return_to_their_own_spots():
    shot = stroke(cue=(0.3, 0.3), object=(0.9, 2.0))
    hit(shot, "cue", "object", 0.1)
    off_table(shot, "cue", 0.4)
    off_table(shot, "object", 0.5)

    g = game()
    g.process_and_advance(shot)

    assert position(shot, "cue") == pytest.approx(head_spot(shot))
    assert position(shot, "object") == pytest.approx(foot_spot(shot))

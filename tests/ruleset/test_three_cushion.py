"""Three-cushion under the UMB World Rules of Carom Billiard.

The saved shots check the cannon itself; the hand-built strokes check the rest. Article
numbers refer to the UMB World Rules of Carom Billiard.
"""

from pathlib import Path

import pytest
from ruleset._helpers import hit, off_table, rail

import pooltool.constants as const
from pooltool.objects import Ball, Cue, Table
from pooltool.objects.table.datatypes import TableType
from pooltool.ruleset.datatypes import Player
from pooltool.ruleset.three_cushion import Reason, _ThreeCushion, is_point
from pooltool.ruleset.utils import center_spot, foot_spot, head_spot
from pooltool.system.datatypes import System

root = Path(__file__).parent
BILLIARD = Table.default(TableType.BILLIARD)
PLAYERS = [Player("A"), Player("B")]


def carom_shot(cue: str = "white", **positions: tuple[float, float]) -> System:
    """White, yellow and red in the starting position, overridden by ``positions``."""
    w, l = BILLIARD.w, BILLIARD.l
    xy = {
        "white": (w / 2 + 0.1825, l / 4),
        "yellow": (w / 2, l / 4),
        "red": (w / 2, 3 * l / 4),
    }
    xy.update(positions)
    balls = {ball_id: Ball.create(ball_id, xy=pos) for ball_id, pos in xy.items()}
    for ball in balls.values():
        ball.history.add(ball.state)
    return System(cue=Cue(cue_ball_id=cue), table=BILLIARD, balls=balls)


def three_cushions_then_yellow(shot: System) -> None:
    hit(shot, "white", "red", 0.1)
    rail(shot, "white", 0.2)
    rail(shot, "white", 0.3)
    rail(shot, "white", 0.4)
    hit(shot, "white", "yellow", 0.5)


def game_on(opening: bool = False) -> _ThreeCushion:
    game = _ThreeCushion(players=list(PLAYERS))
    if not opening:
        game.shot_number = 1
    return game


def position(shot: System, ball_id: str) -> tuple[float, float]:
    x, y = shot.balls[ball_id].state.rvw[0, :2]
    return x, y


def test_three_cushions_before_the_second_ball_is_a_point():
    shot = carom_shot()
    three_cushions_then_yellow(shot)

    game = game_on()
    game.process_and_advance(shot)

    assert game.shot_info.legal
    assert not game.shot_info.turn_over
    assert game.shot_info.score["A"] == 1
    assert game.active_player.name == "A"


def test_opening_stroke_must_be_played_on_the_red():
    """Article 23.3."""
    shot = carom_shot()
    hit(shot, "white", "yellow", 0.1)
    for t in (0.2, 0.3, 0.4):
        rail(shot, "white", t)
    hit(shot, "white", "red", 0.5)

    game = game_on(opening=True)
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.RED_NOT_FIRST
    assert game.shot_info.turn_over
    assert game.shot_info.score["A"] == 0
    assert game.shot_constraints.cueable == ["yellow"]


def test_after_the_opening_either_ball_may_be_played_first():
    shot = carom_shot()
    hit(shot, "white", "yellow", 0.1)
    for t in (0.2, 0.3, 0.4):
        rail(shot, "white", t)
    hit(shot, "white", "red", 0.5)

    game = game_on()
    game.process_and_advance(shot)

    assert game.shot_info.legal
    assert game.shot_info.score["A"] == 1


def test_a_cannon_with_a_ball_off_the_table_does_not_count():
    """Articles 24.3 and 41.1."""
    shot = carom_shot()
    three_cushions_then_yellow(shot)
    off_table(shot, "yellow", 0.6)

    game = game_on()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.BALLS_OUTSIDE
    assert game.shot_info.turn_over
    assert game.shot_info.score["A"] == 0


@pytest.mark.parametrize(
    "ball_id, spot",
    [("red", foot_spot), ("white", head_spot), ("yellow", center_spot)],
)
def test_jumped_ball_returns_to_its_spot(ball_id, spot):
    """Article 27.3 b via 28.1 b: red on the top spot, the shooter's ball on the
    central spot of the starting line, the opponent's on the middle of the table."""
    w, l = BILLIARD.w, BILLIARD.l
    shot = carom_shot(white=(0.3, 0.3), yellow=(w - 0.3, l - 0.3), red=(0.3, l - 0.3))
    hit(shot, "white", "red", 0.1)
    off_table(shot, ball_id, 0.5)

    game = game_on()
    game.process_and_advance(shot)

    assert shot.balls[ball_id].state.s == const.stationary
    assert position(shot, ball_id) == pytest.approx(spot(shot))
    for other in set(shot.balls) - {ball_id}:
        assert shot.balls[other].state.s == const.stationary


def test_occupied_spot_sends_the_ball_to_the_occupants_spot():
    """Article 27.3 b: yellow sits on the red's spot, so the red takes yellow's."""
    l = BILLIARD.l
    shot = carom_shot(
        white=(0.3, 0.3), yellow=foot_spot(carom_shot()), red=(0.3, l - 0.3)
    )
    hit(shot, "white", "red", 0.1)
    off_table(shot, "red", 0.5)

    game = game_on()
    game.process_and_advance(shot)

    assert position(shot, "red") == pytest.approx(center_spot(shot))
    assert position(shot, "yellow") == pytest.approx(foot_spot(shot))


def test_two_jumped_balls_are_both_spotted():
    l = BILLIARD.l
    shot = carom_shot(
        white=(0.3, 0.3), yellow=head_spot(carom_shot()), red=(0.3, l - 0.3)
    )
    hit(shot, "white", "red", 0.1)
    off_table(shot, "red", 0.5)
    off_table(shot, "white", 0.6)

    game = game_on()
    game.process_and_advance(shot)

    assert position(shot, "red") == pytest.approx(foot_spot(shot))
    assert position(shot, "white") == pytest.approx(center_spot(shot))
    assert position(shot, "yellow") == pytest.approx(head_spot(shot))


def test_three_cushion():
    shot = System.load(root / "test_shots/01_test_shot_no_point.msgpack")
    assert not is_point(shot)

    shot = System.load(root / "test_shots/01a_test_shot_no_point.msgpack")
    assert not is_point(shot)

    shot = System.load(root / "test_shots/02_test_shot_ispoint.msgpack")
    assert is_point(shot)

    shot = System.load(root / "test_shots/02a_test_shot_ispoint.msgpack")
    assert is_point(shot)

    shot = System.load(root / "test_shots/03_test_shot_ispoint.msgpack")
    assert is_point(shot)

    shot = System.load(root / "test_shots/03a_test_shot_ispoint.msgpack")
    assert is_point(shot)

    shot = System.load(root / "test_shots/04_test_shot_no_point.msgpack")
    assert not is_point(shot)

    shot = System.load(root / "test_shots/04a_test_shot_no_point.msgpack")
    assert not is_point(shot)

    shot = System.load(root / "test_shots/05_test_shot_ispoint.msgpack")
    assert is_point(shot)

    shot = System.load(root / "test_shots/05a_test_shot_ispoint.msgpack")
    assert is_point(shot)

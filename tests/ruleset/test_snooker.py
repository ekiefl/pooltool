"""Snooker under the WPBSA rules, checked on hand-built strokes.

Rule numbers refer to Section 3 of the WPBSA rulebook, 2024-25 edition.
"""

import pytest
from ruleset._helpers import hit, off_table, pocket, rail

import pooltool.constants as const
from pooltool.objects import Ball, Cue, Table
from pooltool.objects.table.datatypes import TableType
from pooltool.ruleset.datatypes import BallInHandOptions, Player, ShotConstraints
from pooltool.ruleset.snooker.balls import BallGroup
from pooltool.ruleset.snooker.core import _Snooker
from pooltool.ruleset.snooker.utils import GamePhase, Reason, spot_of
from pooltool.system.datatypes import System

SNOOKER = Table.default(TableType.SNOOKER)
W, L = SNOOKER.w, SNOOKER.l
REDS = BallGroup.REDS.balls
COLOURS = BallGroup.COLORS.balls
PLAYERS = [Player("A"), Player("B")]
R = Ball.create("black").params.R


def spot(ball_id: str) -> tuple[float, float]:
    """A colour's spot on the test table, as a plain pair."""
    return spot_of(frame(), ball_id)


def frame(down: tuple[str, ...] = (), **positions: tuple[float, float]) -> System:
    """Every ball on its spot, the reds in a row across the table above the blue.

    Balls in ``down`` start the stroke pocketed. Keyword arguments override positions.
    """
    balls = {}
    for i, red in enumerate(REDS):
        balls[red] = Ball.create(red, xy=(0.1 + 0.11 * i, 0.65 * L))
    for colour in (*COLOURS, "white"):
        balls[colour] = Ball.create(colour, xy=(0.0, 0.0))
    shot = System(cue=Cue(cue_ball_id="white"), table=SNOOKER, balls=balls)
    for colour in (*COLOURS, "white"):
        balls[colour].state.rvw[0, :2] = spot_of(shot, colour)
    for ball_id, xy in positions.items():
        balls[ball_id].state.rvw[0, :2] = xy
    for ball_id in down:
        balls[ball_id].state.s = const.pocketed
    for ball in balls.values():
        ball.history.add(ball.state)
    return shot


def on_reds() -> _Snooker:
    return _Snooker(players=list(PLAYERS))


def on_colour(colour: str) -> _Snooker:
    """A frame in the sequential phase with player A on ``colour``."""
    game = _Snooker(players=list(PLAYERS))
    game.phase = GamePhase.SEQUENTIAL
    game.shot_constraints = ShotConstraints(
        ball_in_hand=BallInHandOptions.NONE,
        movable=[],
        cueable=["white"],
        hittable=(colour,),
        call_shot=True,
        ball_call=colour,
        pocket_call="lb",
    )
    return game


def play(game: _Snooker, shot: System) -> None:
    """Record the end of the stroke in each ball's history, then process it.

    The ruleset reads the balls' positions at the end of the stroke from their history,
    as a simulated shot would leave them.
    """
    for ball in shot.balls.values():
        ball.history.add(ball.state)
    game.process_and_advance(shot)


def position(shot: System, ball_id: str) -> tuple[float, float]:
    x, y = shot.balls[ball_id].state.rvw[0, :2]
    return x, y


def test_cue_ball_forced_off_is_a_foul_with_the_cue_ball_in_hand():
    """Rules 11(b)(x) and Section 2 Rule 9(a)(iii)."""
    shot = frame()
    hit(shot, "white", "red_01", 0.1)
    off_table(shot, "white", 0.5)

    game = on_reds()
    play(game, shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.CUE_OFF_TABLE
    assert game.shot_info.score["B"] == 4
    assert game.shot_constraints.ball_in_hand is BallInHandOptions.SEMICIRCLE
    assert shot.balls["white"].state.s == const.stationary
    assert position(shot, "white") == pytest.approx(spot("white"))


def test_red_forced_off_is_a_foul_and_is_not_replaced():
    """Rules 11(b)(x) and 3(i)."""
    shot = frame()
    hit(shot, "white", "red_01", 0.1)
    off_table(shot, "red_01", 0.5)

    game = on_reds()
    play(game, shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.BALL_OFF_TABLE
    assert game.shot_info.score["B"] == 4
    assert shot.balls["red_01"].state.s == const.off_table


def test_colour_forced_off_costs_its_value_and_is_respotted():
    """Rules 11(b)(x) and 7."""
    shot = frame()
    hit(shot, "white", "red_01", 0.1)
    rail(shot, "red_01", 0.3)
    off_table(shot, "black", 0.5)

    game = on_reds()
    play(game, shot)

    assert not game.shot_info.legal
    assert game.shot_info.score["B"] == 7
    assert shot.balls["black"].state.s == const.stationary
    assert position(shot, "black") == pytest.approx(spot("black"))


def test_colour_pocketed_on_a_foul_is_respotted():
    shot = frame()
    hit(shot, "white", "pink", 0.1)
    pocket(shot, "pink", 0.5)

    game = on_reds()
    play(game, shot)

    assert game.shot_info.reason == Reason.OFF_BALL_HIT_FIRST
    assert game.shot_info.score["B"] == 6
    assert position(shot, "pink") == pytest.approx(spot("pink"))


def test_occupied_spot_sends_the_colour_to_the_highest_free_spot():
    """Rule 7(e): the blue's spot is covered and the black's spot is free."""
    shot = frame(down=(*REDS, "yellow", "green", "brown"), black=spot("blue"))
    hit(shot, "white", "blue", 0.1)
    off_table(shot, "blue", 0.5)

    game = on_colour("blue")
    play(game, shot)

    assert position(shot, "blue") == pytest.approx(spot("black"))
    assert position(shot, "black") == pytest.approx(spot("blue"))
    assert game.shot_constraints.hittable == ("blue",)


def test_all_spots_occupied_places_the_colour_toward_the_top_cushion():
    """Rule 7(g): every spot holds a colour, so the black goes up the table."""
    shot = frame(red_01=spot("black"))
    hit(shot, "white", "red_02", 0.1)
    rail(shot, "red_02", 0.3)
    off_table(shot, "black", 0.5)

    game = on_reds()
    play(game, shot)

    bx, by = spot("black")
    x, y = position(shot, "black")
    assert x == pytest.approx(bx)
    assert y == pytest.approx(by + 2 * R, abs=1e-3)


def test_colours_are_spotted_highest_value_first():
    """Rule 7(f): the black takes the shared spot and the pink goes above it."""
    shot = frame(red_01=spot("pink"))
    hit(shot, "white", "red_02", 0.1)
    rail(shot, "red_02", 0.3)
    off_table(shot, "pink", 0.5)
    off_table(shot, "black", 0.6)

    game = on_reds()
    play(game, shot)

    assert position(shot, "black") == pytest.approx(spot("black"))
    px, py = spot("pink")
    x, y = position(shot, "pink")
    assert x == pytest.approx(px)
    assert y > py


def test_cue_ball_in_hand_avoids_a_ball_on_its_spot():
    shot = frame(red_01=spot("white"))
    hit(shot, "white", "red_02", 0.1)
    off_table(shot, "white", 0.5)

    game = on_reds()
    play(game, shot)

    wx, wy = spot("white")
    x, y = position(shot, "white")
    assert x == pytest.approx(wx)
    assert y == pytest.approx(wy - 2 * R, abs=1e-3)


def test_forcing_off_the_ball_on_in_the_sequential_phase_respots_it():
    shot = frame(down=(*REDS, "yellow", "green", "brown"), blue=(0.3, 0.3))
    hit(shot, "white", "blue", 0.1)
    off_table(shot, "blue", 0.5)

    game = on_colour("blue")
    play(game, shot)

    assert not game.shot_info.legal
    assert game.shot_info.score["B"] == 5
    assert position(shot, "blue") == pytest.approx(spot("blue"))
    assert game.shot_constraints.hittable == ("blue",)

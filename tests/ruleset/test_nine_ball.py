"""9-ball under the WPA Rules of Play, checked on hand-built shots.

Section numbers refer to the WPA Rules of Play effective 2026-10-21.
"""

import pytest
from ruleset._helpers import four_to_a_rail, hit, off_table, pocket, rail
from ruleset._helpers import make_shot as _make_shot

import pooltool.constants as const
from pooltool.ruleset.datatypes import BallInHandOptions, Player
from pooltool.ruleset.nine_ball import Reason, _NineBall
from pooltool.ruleset.utils import foot_spot
from pooltool.system.datatypes import System

OBJECT_BALLS = tuple(str(i) for i in range(1, 10))
PLAYERS = [Player("A"), Player("B")]


def make_shot(down: tuple[str, ...] = (), **positions: tuple[float, float]) -> System:
    return _make_shot(OBJECT_BALLS, down, **positions)


def breaking_game() -> _NineBall:
    return _NineBall(players=list(PLAYERS))


def game_on(lowest: str = "1") -> _NineBall:
    """A game past the break, with player A at the table."""
    game = _NineBall(players=list(PLAYERS))
    game.shot_number = 1
    game.shot_constraints.hittable = (lowest,)
    game.shot_constraints.ball_in_hand = BallInHandOptions.NONE
    return game


def spotted_at(shot: System, ball_id: str) -> tuple[float, float]:
    x, y = shot.balls[ball_id].state.rvw[0, :2]
    return x, y


def test_legal_break_with_a_pocketed_ball_keeps_the_table():
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    pocket(shot, "2", 0.4)

    game = breaking_game()
    game.process_and_advance(shot)

    assert game.shot_info.legal
    assert not game.shot_info.turn_over
    assert game.active_player.name == "A"
    assert game.shot_constraints.hittable == ("1",)
    assert game.shot_constraints.ball_in_hand is BallInHandOptions.NONE


def test_legal_break_without_a_pocketed_ball_passes_the_turn():
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    four_to_a_rail(shot)

    game = breaking_game()
    game.process_and_advance(shot)

    assert game.shot_info.legal
    assert game.shot_info.turn_over
    assert game.active_player.name == "B"
    assert game.shot_constraints.ball_in_hand is BallInHandOptions.NONE


def test_break_short_of_the_requirement_is_a_foul_with_ball_in_hand():
    """5.3(b): a foul, not a re-rack."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    rail(shot, "1", 0.5)

    game = breaking_game()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.ILLEGAL_BREAK
    assert game.active_player.name == "B"
    assert game.shot_constraints.ball_in_hand is BallInHandOptions.ANYWHERE


def test_break_must_contact_the_one_first():
    """3.2 applies to the break too."""
    shot = make_shot()
    hit(shot, "cue", "2", 0.1)
    four_to_a_rail(shot)

    game = breaking_game()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.WRONG_BALL_FIRST


def test_nine_on_the_break_wins():
    """5.5: the 9 legally pocketed on any shot wins the rack."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    pocket(shot, "9", 0.4)

    game = breaking_game()
    game.process_and_advance(shot)

    assert game.shot_info.game_over
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "A"


def test_nine_on_a_break_scratch_is_spotted_and_play_continues():
    """5.6."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    pocket(shot, "9", 0.4)
    pocket(shot, "cue", 0.5)

    game = breaking_game()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert not game.shot_info.game_over
    assert shot.balls["9"].state.s == const.stationary
    assert spotted_at(shot, "9") == pytest.approx(foot_spot(shot))
    assert game.active_player.name == "B"
    assert game.shot_constraints.ball_in_hand is BallInHandOptions.ANYWHERE


def test_cue_ball_off_the_table_is_a_scratch():
    """3.1."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    rail(shot, "1", 0.5)
    off_table(shot, "cue", 1.0)

    game = game_on()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.SCRATCH
    assert game.shot_constraints.ball_in_hand is BallInHandOptions.ANYWHERE
    assert shot.balls["cue"].state.s == const.stationary


def test_object_ball_off_the_table_is_a_foul_and_is_not_spotted():
    """3.5: only the 9 is ever spotted."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    pocket(shot, "1", 0.4)
    off_table(shot, "2", 0.6)

    game = game_on()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.BALL_OFF_TABLE
    assert shot.balls["2"].state.s == const.off_table
    assert game.shot_constraints.hittable == ("3",)


def test_nine_off_the_table_is_spotted():
    """5.6."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    rail(shot, "1", 0.5)
    off_table(shot, "9", 0.6)

    game = game_on()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert not game.shot_info.game_over
    assert shot.balls["9"].state.s == const.stationary
    assert spotted_at(shot, "9") == pytest.approx(foot_spot(shot))


def test_spotted_nine_is_the_next_object_ball_when_it_was_the_last():
    """A 9 fouled in as the last ball comes back and is the ball on."""
    shot = make_shot(down=("1", "2", "3", "4", "5", "6", "7", "8"))
    hit(shot, "cue", "9", 0.1)
    pocket(shot, "9", 0.4)
    pocket(shot, "cue", 0.5)

    game = game_on("9")
    game.process_and_advance(shot)

    assert not game.shot_info.game_over
    assert game.shot_constraints.hittable == ("9",)
    assert game.active_player.name == "B"


def test_legally_pocketing_the_nine_wins():
    shot = make_shot(down=("1", "2", "3", "4", "5", "6", "7", "8"))
    hit(shot, "cue", "9", 0.1)
    pocket(shot, "9", 0.4)

    game = game_on("9")
    game.process_and_advance(shot)

    assert game.shot_info.game_over
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "A"


def test_no_rail_after_contact_is_a_foul():
    """3.3."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)

    game = game_on()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.NO_RAIL


def foul_shot() -> System:
    return make_shot()


def legal_miss() -> System:
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    rail(shot, "1", 0.5)
    return shot


def test_three_consecutive_fouls_lose_the_rack():
    """3.13, 5.8: the second foul is announced, the third loses."""
    game = game_on()

    game.process_and_advance(foul_shot())
    game.process_and_advance(legal_miss())
    game.process_and_advance(foul_shot())
    assert not game.shot_info.game_over
    assert any("two fouls" in entry["msg"] for entry in game.log.msgs)

    game.process_and_advance(legal_miss())
    game.process_and_advance(foul_shot())

    assert game.shot_info.game_over
    assert game.shot_info.reason == Reason.THREE_FOULS
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "B"


def test_a_legal_shot_resets_the_foul_count():
    game = game_on()

    game.process_and_advance(foul_shot())
    game.process_and_advance(legal_miss())
    game.process_and_advance(foul_shot())
    game.process_and_advance(legal_miss())
    game.process_and_advance(legal_miss())
    game.process_and_advance(legal_miss())
    game.process_and_advance(foul_shot())

    assert not game.shot_info.game_over
    assert game.consecutive_fouls["A"] == 1

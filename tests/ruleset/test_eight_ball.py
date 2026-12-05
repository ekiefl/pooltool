"""8-ball under the UPA rules, checked on hand-built shots.

Section numbers refer to the UPA 8-Ball Rules, 2026 edition.
"""

import pytest
from ruleset._helpers import L, W, four_to_a_rail, hit, off_table, pocket, rail
from ruleset._helpers import make_shot as _make_shot

import pooltool.constants as const
from pooltool.objects import BallParams
from pooltool.ruleset.datatypes import BallInHandOptions, Player, ShotConstraints
from pooltool.ruleset.eight_ball import BallGroup, Reason, _EightBall
from pooltool.ruleset.utils import (
    get_out_of_play_ball_ids,
    head_string,
    is_ball_pocketed,
)
from pooltool.system.datatypes import System

OBJECT_BALLS = tuple(str(i) for i in range(1, 16))
PLAYERS = [Player("A"), Player("B")]
PARAMS_R = BallParams.default().R


def make_shot(down: tuple[str, ...] = (), **positions: tuple[float, float]) -> System:
    return _make_shot(OBJECT_BALLS, down, **positions)


def breaking_game() -> _EightBall:
    return _EightBall(players=list(PLAYERS))


def game_on(
    hittable: tuple[str, ...],
    ball_call: str | None = None,
    pocket_call: str | None = None,
    ball_in_hand: BallInHandOptions = BallInHandOptions.NONE,
    three_foul_rule: bool = True,
) -> _EightBall:
    """A game past the break, with player A at the table."""
    game = _EightBall(players=list(PLAYERS), three_foul_rule=three_foul_rule)
    game.breaking = False
    game.shot_constraints = ShotConstraints(
        ball_in_hand=ball_in_hand,
        movable=[],
        cueable=["cue"],
        hittable=hittable,
        call_shot=True,
        ball_call=ball_call,
        pocket_call=pocket_call,
    )
    return game


def test_legal_break_with_a_pocketed_ball_keeps_the_table():
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    pocket(shot, "1", 0.4)

    game = breaking_game()
    game.process_and_advance(shot)

    assert game.shot_info.legal
    assert not game.shot_info.turn_over
    assert not game.shot_info.rerack
    assert game.active_player.name == "A"
    assert not game.breaking
    assert game.shot_constraints.hittable == BallGroup.UNDECIDED.balls
    assert game.shot_constraints.call_shot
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


def test_illegal_break_is_reracked_and_the_opponent_breaks():
    """3.0: fewer than four balls to a rail and nothing pocketed."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    rail(shot, "1", 0.5)
    shot.balls["1"].state.rvw[0, :2] = (0.3, 0.3)

    game = breaking_game()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.ILLEGAL_BREAK
    assert game.shot_info.rerack
    assert game.breaking
    assert game.active_player.name == "B"
    assert game.shot_constraints == game.initial_shot_constraints()
    assert all(ball.state.s == const.stationary for ball in shot.balls.values())
    assert shot.balls["8"].state.rvw[0, 1] > 0.7 * L
    assert shot.balls["cue"].state.rvw[0, 1] < head_string(shot)


def test_scratch_on_a_legal_break_gives_ball_in_hand_behind_the_line():
    """3.0, Foul On Break."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    four_to_a_rail(shot)
    pocket(shot, "cue", 1.0)

    game = breaking_game()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.SCRATCH
    assert not game.shot_info.rerack
    assert not game.breaking
    assert game.active_player.name == "B"
    assert game.shot_constraints.ball_in_hand is BallInHandOptions.BEHIND_LINE
    assert shot.balls["cue"].state.s == const.stationary


def test_ball_off_the_table_on_the_break_is_a_foul_and_stays_down():
    """3.0 break fouls and 7.5: the ball is pocketed, not spotted."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    four_to_a_rail(shot)
    off_table(shot, "9", 1.0)

    game = breaking_game()
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.BALL_OFF_TABLE
    assert game.shot_constraints.ball_in_hand is BallInHandOptions.BEHIND_LINE
    assert shot.balls["9"].state.s == const.off_table
    assert "9" in get_out_of_play_ball_ids(shot)


def test_eight_on_the_break_wins():
    """4.1."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    pocket(shot, "8", 0.4)

    game = breaking_game()
    game.process_and_advance(shot)

    assert game.shot_info.game_over
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "A"


def test_eight_on_the_break_with_a_scratch_loses():
    """4.2."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    pocket(shot, "8", 0.4)
    pocket(shot, "cue", 0.5)

    game = breaking_game()
    game.process_and_advance(shot)

    assert game.shot_info.game_over
    assert not game.shot_info.rerack
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "B"


def test_eight_off_the_table_on_the_break_loses():
    """7.5 note: removing the 8-ball from the table loses the game."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    four_to_a_rail(shot)
    off_table(shot, "8", 1.0)

    game = breaking_game()
    game.process_and_advance(shot)

    assert game.shot_info.game_over
    assert game.shot_info.reason == Reason.EIGHT_BALL_OFF_TABLE
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "B"


def test_respotted_cue_ball_avoids_a_ball_on_the_head_spot():
    shot = make_shot(**{"1": (W / 2, L / 4)})
    hit(shot, "cue", "1", 0.1)
    rail(shot, "1", 0.5)
    pocket(shot, "cue", 1.0)

    game = game_on(BallGroup.SOLIDS.balls, "1", "lb")
    game.process_and_advance(shot)

    x, y = shot.balls["cue"].state.rvw[0, :2]
    assert shot.balls["cue"].state.s == const.stationary
    assert x == pytest.approx(W / 2)
    assert y == pytest.approx(L / 4 - 2 * PARAMS_R, abs=1e-3)


def test_cue_ball_off_the_table_is_a_scratch():
    """7.2."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    rail(shot, "1", 0.5)
    off_table(shot, "cue", 1.0)

    game = game_on(BallGroup.SOLIDS.balls, "1", "lb")
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.SCRATCH
    assert game.shot_constraints.ball_in_hand is BallInHandOptions.ANYWHERE
    assert shot.balls["cue"].state.s == const.stationary


def test_object_ball_off_the_table_is_a_foul_that_counts_as_pocketed():
    """7.5: the shooter's own ball off the table still comes off their count."""
    shot = make_shot()
    hit(shot, "cue", "1", 0.1)
    pocket(shot, "1", 0.4)
    off_table(shot, "2", 0.6)

    game = game_on(BallGroup.SOLIDS.balls, "1", "lb")
    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.BALL_OFF_TABLE
    assert game.shot_info.turn_over
    assert game.shot_info.score["A"] == 2
    assert shot.balls["2"].state.s == const.off_table


def test_balls_off_the_table_clear_a_group():
    shot = make_shot(down=("1", "2", "3", "4", "5", "6"))
    hit(shot, "cue", "7", 0.1)
    off_table(shot, "7", 0.5)

    assert BallGroup.SOLIDS.cont(shot, "7") is BallGroup.EIGHT
    assert BallGroup.STRIPES.next(shot) is BallGroup.EIGHT


def test_eight_off_the_table_loses():
    """7.5 note."""
    shot = make_shot(down=(*BallGroup.SOLIDS.balls,))
    hit(shot, "cue", "8", 0.1)
    off_table(shot, "8", 0.5)

    game = game_on(BallGroup.EIGHT.balls, "8", "lb")
    game.process_and_advance(shot)

    assert game.shot_info.game_over
    assert game.shot_info.reason == Reason.EIGHT_BALL_OFF_TABLE
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "B"


@pytest.mark.parametrize(
    "y, legal",
    [(L / 8, False), (L / 4, True), (L / 2, True)],
)
def test_first_contact_must_be_beyond_the_head_string_after_a_break_foul(
    y: float, legal: bool
):
    """3.0, Foul On Break: a ball resting on the head string is beyond it."""
    shot = make_shot(**{"1": (W / 4, y)})
    hit(shot, "cue", "1", 0.1)
    rail(shot, "1", 0.5)

    game = game_on(BallGroup.UNDECIDED.balls, "1", "lb", BallInHandOptions.BEHIND_LINE)
    game.process_and_advance(shot)

    assert game.shot_info.legal == legal
    if not legal:
        assert game.shot_info.reason == Reason.BALL_IN_KITCHEN


def test_kitchen_rule_does_not_apply_with_ball_in_hand_anywhere():
    shot = make_shot(**{"1": (W / 4, L / 8)})
    hit(shot, "cue", "1", 0.1)
    rail(shot, "1", 0.5)

    game = game_on(BallGroup.UNDECIDED.balls, "1", "lb", BallInHandOptions.ANYWHERE)
    game.process_and_advance(shot)

    assert game.shot_info.legal


def foul_shot() -> System:
    return make_shot()


def legal_miss() -> System:
    shot = make_shot()
    hit(shot, "cue", "9", 0.1)
    rail(shot, "9", 0.5)
    return shot


def call(game: _EightBall, ball_id: str) -> None:
    game.shot_constraints.ball_call = ball_id
    game.shot_constraints.pocket_call = "lb"


def test_three_consecutive_fouls_lose_the_game():
    """8.2: the second foul is announced, the third loses."""
    game = game_on(BallGroup.UNDECIDED.balls, "1", "lb")

    game.process_and_advance(foul_shot())
    call(game, "9")
    game.process_and_advance(legal_miss())
    call(game, "1")
    game.process_and_advance(foul_shot())
    assert not game.shot_info.game_over
    assert any("two fouls" in entry["msg"] for entry in game.log.msgs)

    call(game, "9")
    game.process_and_advance(legal_miss())
    call(game, "1")
    game.process_and_advance(foul_shot())

    assert game.shot_info.game_over
    assert game.shot_info.reason == Reason.THREE_FOULS
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "B"


def test_a_legal_shot_resets_the_foul_count():
    game = game_on(BallGroup.UNDECIDED.balls, "1", "lb")

    game.process_and_advance(foul_shot())
    call(game, "9")
    game.process_and_advance(legal_miss())
    call(game, "1")
    game.process_and_advance(foul_shot())
    call(game, "9")
    game.process_and_advance(legal_miss())

    call(game, "1")
    game.process_and_advance(legal_miss())
    call(game, "9")
    game.process_and_advance(legal_miss())
    call(game, "1")
    game.process_and_advance(foul_shot())

    assert not game.shot_info.game_over
    assert game.consecutive_fouls["A"] == 1


def test_three_foul_rule_can_be_turned_off():
    game = game_on(BallGroup.UNDECIDED.balls, "1", "lb", three_foul_rule=False)

    for _ in range(3):
        call(game, "1")
        game.process_and_advance(foul_shot())
        call(game, "9")
        game.process_and_advance(legal_miss())

    assert not game.shot_info.game_over
    assert game.consecutive_fouls["A"] == 3


def test_is_ball_pocketed_matches_the_whole_id():
    shot = make_shot()
    pocket(shot, "11", 0.4)

    assert is_ball_pocketed(shot, "11")
    assert not is_ball_pocketed(shot, "1")


def test_eight_ball_win_after_opponent_foul_scores_eight():
    """Score uses the current shot's legality, not the previous shot's."""
    game = game_on(BallGroup.STRIPES.balls, "9", "lb")
    game.active_idx = 1
    game.turn_number = 1

    # B fouls with all of A's solids already down.
    game.process_and_advance(make_shot(down=BallGroup.SOLIDS.balls))
    assert game.active_player.name == "A"
    assert game.shot_constraints.hittable == BallGroup.EIGHT.balls

    call(game, "8")
    shot = make_shot(down=BallGroup.SOLIDS.balls)
    hit(shot, "cue", "8", 0.1)
    pocket(shot, "8", 0.4, pocket_id="lb")
    game.process_and_advance(shot)

    assert game.shot_info.legal
    assert game.shot_info.game_over
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "A"
    assert game.shot_info.score["A"] == 8


def test_scratch_pocketing_called_eight_after_legal_shot_scores_seven():
    """A foul on the 8-ball must not award the 8th point even after a legal shot."""
    game = game_on(BallGroup.SOLIDS.balls, "7", "lb")

    clear_shot = make_shot(down=("1", "2", "3", "4", "5", "6"))
    hit(clear_shot, "cue", "7", 0.1)
    pocket(clear_shot, "7", 0.4, pocket_id="lb")
    game.process_and_advance(clear_shot)
    assert game.active_player.name == "A"
    assert game.shot_constraints.hittable == BallGroup.EIGHT.balls

    call(game, "8")
    scratch_shot = make_shot(down=BallGroup.SOLIDS.balls)
    hit(scratch_shot, "cue", "8", 0.1)
    pocket(scratch_shot, "8", 0.4, pocket_id="lb")
    pocket(scratch_shot, "cue", 0.6, pocket_id="rb")
    game.process_and_advance(scratch_shot)

    assert not game.shot_info.legal
    assert game.shot_info.game_over
    assert game.shot_info.winner is not None
    assert game.shot_info.winner.name == "B"
    assert game.shot_info.score["A"] == 7


def test_uncalled_shot_on_eight_is_foul_without_raising():
    game = game_on(BallGroup.EIGHT.balls, None, None)
    shot = make_shot(down=BallGroup.SOLIDS.balls)
    hit(shot, "cue", "8", 0.1)
    rail(shot, "8", 0.4)

    game.process_and_advance(shot)

    assert not game.shot_info.legal
    assert game.shot_info.reason == Reason.NOT_CALLED
    assert game.shot_info.score["A"] == 7

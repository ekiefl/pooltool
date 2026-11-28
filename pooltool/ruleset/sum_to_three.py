"""Sum to three, a two-ball carom game of pooltool's own

A cue ball and one object ball on a pocketless table. A stroke scores a point when the
cue ball contacts the object ball and the two balls together touch a cushion exactly
three times during the stroke. The shooter keeps the table after a point and quits
after anything else. The first player to the winning total wins.

A ball that leaves the table is a foul: the stroke scores nothing, the inning ends, and
the ball goes back to its starting spot. The cue ball starts on the head spot and the
object ball on the foot spot. A ball whose spot is taken by the other ball goes to the
other ball's spot instead, which the other ball has by then left free.
"""

from __future__ import annotations

from collections import Counter

from pooltool.events.datatypes import EventType
from pooltool.events.filter import by_ball, by_type, filter_events, filter_type
from pooltool.ruleset.datatypes import (
    BallInHandOptions,
    Player,
    Ruleset,
    ShotConstraints,
    ShotInfo,
)
from pooltool.ruleset.utils import (
    foot_spot,
    get_off_table_ball_ids_during_shot,
    head_spot,
    is_ball_occupying,
    respot,
)
from pooltool.system.datatypes import System
from pooltool.utils.strenum import StrEnum

CUE = "cue"
OBJECT = "object"
CUSHIONS = [EventType.BALL_LINEAR_CUSHION, EventType.BALL_CIRCULAR_CUSHION]


class Reason(StrEnum):
    NONE = ""
    BALLS_OUTSIDE = "Ball(s) off the table"


def is_point(shot: System) -> bool:
    """The cue ball met the object ball and the balls touched cushions three times"""
    ball_hits = filter_type(shot.events, EventType.BALL_BALL)
    if not len(ball_hits):
        return False

    cushion_hits = filter_events(shot.events, by_type(CUSHIONS), by_ball([CUE, OBJECT]))

    return len(cushion_hits) == 3


def is_legal(shot: System) -> tuple[bool, str]:
    """A ball leaving the table is the one foul the game has"""
    if len(get_off_table_ball_ids_during_shot(shot)):
        return False, Reason.BALLS_OUTSIDE

    return True, Reason.NONE


def is_turn_over(shot: System, legal: bool) -> bool:
    return not legal or not is_point(shot)


def is_game_over(
    score: Counter, active: Player, turn_over: bool, win_condition: int
) -> bool:
    if turn_over:
        return False

    return score[active.name] == win_condition


def spots(shot: System) -> dict[str, tuple[float, float]]:
    """Each ball's starting spot"""
    return {CUE: head_spot(shot), OBJECT: foot_spot(shot)}


def spot_jumped_balls(shot: System, ball_ids: list[str]) -> None:
    """Return balls that left the table to their spots

    A ball whose spot is taken by the other ball goes to the other ball's spot.
    """
    ball_spots = spots(shot)
    for ball_id in ball_ids:
        x, y = ball_spots[ball_id]
        occupant = is_ball_occupying(shot, ball_id, x, y)
        if occupant is not None:
            x, y = ball_spots[occupant]
        respot(shot, ball_id, x, y)


class _SumToThree(Ruleset):
    def __init__(self, *args, win_condition: int = 10, **kwargs):
        self.win_condition = win_condition
        Ruleset.__init__(self, *args, **kwargs)

    def build_shot_info(self, shot: System) -> ShotInfo:
        legal, reason = is_legal(shot)
        turn_over = is_turn_over(shot, legal)
        score = self.get_score(self.score, turn_over)
        game_over = is_game_over(
            score,
            self.active_player,
            turn_over,
            self.win_condition,
        )

        return ShotInfo(
            player=self.active_player,
            legal=legal,
            reason=reason,
            turn_over=turn_over,
            game_over=game_over,
            winner=self.active_player if game_over else None,
            score=score,
        )

    def initial_shot_constraints(self) -> ShotConstraints:
        return ShotConstraints(
            ball_in_hand=BallInHandOptions.NONE,
            movable=[],
            cueable=[CUE],
            hittable=(OBJECT,),
            call_shot=False,
        )

    def next_shot_constraints(self, shot: System) -> ShotConstraints:
        return self.shot_constraints

    def get_score(self, score: Counter, turn_over: bool) -> Counter:
        if turn_over:
            return score

        score[self.active_player.name] += 1
        return score

    def respot_balls(self, shot: System) -> None:
        """Spot the balls that left the table; nothing else ever moves"""
        jumped = get_off_table_ball_ids_during_shot(shot)
        if len(jumped):
            spot_jumped_balls(shot, jumped)

    def process_shot(self, shot: System):
        """Override process_shot to add log messages"""
        super().process_shot(shot)

        if not self.shot_info.legal:
            self.log.add_msg(f"Foul! {self.shot_info.reason}", sentiment="bad")

        if self.shot_info.turn_over:
            self.log.add_msg(f"{self.last_player.name} is up!", sentiment="good")

    def copy(self) -> _SumToThree:
        raise NotImplementedError("SumToThree copy needs to be implemented")

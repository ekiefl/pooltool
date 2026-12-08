"""Three-cushion billiards under the UMB World Rules of Carom Billiard

The rules follow the Union Mondiale de Billard's *World Rules of Carom Billiard*
(https://www.umb-carom.org/sport/rules), which the UMB World Championship and World
Cup regulations incorporate by reference. Article numbers in this module refer to that
document.

Shots the player must declare or elect, such as the options when balls are in contact
(Article 27), and fouls about the stroke itself (push-throughs, touched balls, playing
before the balls are at rest) have no counterpart in the simulation.
"""

from __future__ import annotations

from collections import Counter

from pooltool.events.datatypes import Event, EventType
from pooltool.events.filter import by_ball, by_time, by_type, filter_events
from pooltool.ruleset.datatypes import (
    BallInHandOptions,
    Player,
    Ruleset,
    ShotConstraints,
    ShotInfo,
)
from pooltool.ruleset.utils import (
    center_spot,
    foot_spot,
    get_id_of_first_ball_hit,
    get_off_table_ball_ids_during_shot,
    head_spot,
    is_ball_occupying,
    respot,
)
from pooltool.system.datatypes import System
from pooltool.utils.strenum import StrEnum

RED = "red"


class Reason(StrEnum):
    NONE = ""
    BALLS_OUTSIDE = "Ball(s) off the table"
    RED_NOT_FIRST = "The opening stroke must be played directly on the red"


def _other(cue: str, event: Event) -> str:
    for id in event.ids:
        if id != cue:
            return id

    raise ValueError(f"Event {event} does not involve a ball other than '{cue}'")


def is_point(shot: System) -> bool:
    """Whether the stroke made a cannon with three cushions (Articles 24 and 83)

    The cue ball must contact both other balls, with at least three cushion contacts
    before it first touches the second of them. Contacts with the same cushion count
    separately.
    """
    cue_id = shot.cue.cue_ball_id

    # Get collisions of the cue ball with the object balls.
    cb_ob_collisions = filter_events(
        shot.events,
        by_type(EventType.BALL_BALL),
        by_ball(cue_id),
    )

    hit_ob_ids = set()
    for event in cb_ob_collisions:
        hit_ob_ids.add(_other(cue_id, event))

        if len(hit_ob_ids) == 2:
            # This is the first (and perhaps only) instance of the cue ball hitting the
            # second object ball.
            second_ob_collision = event
            break
    else:
        # Both object balls were not contacted by the cue ball. No point.
        return False

    # Both balls have been hit by the object ball. But were at least 3 cushions
    # contacted before the second object ball was first hit? If yes, point, otherwise
    # no.

    cushion_hits = filter_events(
        shot.events,
        by_type([EventType.BALL_LINEAR_CUSHION, EventType.BALL_CIRCULAR_CUSHION]),
        by_ball(cue_id),
        by_time(second_ob_collision.time, after=False),
    )

    return len(cushion_hits) >= 3


def is_legal(shot: System, opening: bool) -> tuple[bool, str]:
    """Returns whether the stroke was legal, and the reason if not

    A ball leaving the table is a foul (Article 41.1). The opening stroke must be
    played directly on the red (Article 23.3).
    """
    if len(get_off_table_ball_ids_during_shot(shot)):
        return False, Reason.BALLS_OUTSIDE

    if opening and get_id_of_first_ball_hit(shot, cue=shot.cue.cue_ball_id) != RED:
        return False, Reason.RED_NOT_FIRST

    return True, Reason.NONE


def is_turn_over(shot: System, legal: bool) -> bool:
    """A cannon counts only without a foul (Article 24.3); otherwise the player quits"""
    return not legal or not is_point(shot)


def is_game_over(
    score: Counter, active: Player, turn_over: bool, win_condition: int
) -> bool:
    if turn_over:
        return False

    return score[active.name] == win_condition


def next_cue(current_cue: str, num_players: int) -> str:
    assert current_cue in ("white", "yellow", "red")
    assert num_players in (2, 3)

    if num_players == 3:
        return {"white": "yellow", "yellow": "red", "red": "white"}[current_cue]

    return "white" if current_cue == "yellow" else "yellow"


def spots(shot: System) -> dict[str, tuple[float, float]]:
    """Each ball's spot for the shooter at the table (Article 27.3 b)

    The red goes on the top spot, the shooter's ball on the central spot of the
    starting line and the opponent's ball on the spot in the middle of the table.
    """
    shooter = shot.cue.cue_ball_id
    (opponent,) = [ball_id for ball_id in shot.balls if ball_id not in (RED, shooter)]
    return {
        RED: foot_spot(shot),
        shooter: head_spot(shot),
        opponent: center_spot(shot),
    }


def spot_jumped_balls(shot: System, ball_ids: list[str]) -> None:
    """Return balls that left the table to their spots (Articles 27.3 b and 28.1 b)

    Only the balls that left the table are spotted. When a ball's spot is occupied or
    hidden by another ball, it takes the spot belonging to that ball.
    """
    ball_spots = spots(shot)
    for ball_id in sorted(ball_ids, key=list(ball_spots).index):
        target = ball_id
        tried: set[str] = set()
        while True:
            x, y = ball_spots[target]
            occupant = is_ball_occupying(shot, ball_id, x, y)
            if occupant is None:
                respot(shot, ball_id, x, y)
                break
            assert occupant not in tried, "Every spot is occupied"
            tried.add(occupant)
            target = occupant


class _ThreeCushion(Ruleset):
    def __init__(self, *args, win_condition: int = 10, **kwargs):
        self.win_condition = win_condition
        Ruleset.__init__(self, *args, **kwargs)

    def build_shot_info(self, shot: System) -> ShotInfo:
        legal, reason = is_legal(shot, opening=self.shot_number == 0)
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
            cueable=["white"],
            hittable=(RED,),
            call_shot=False,
        )

    def next_shot_constraints(self, shot: System) -> ShotConstraints:
        cueable = self.shot_constraints.cueable
        assert cueable is not None

        if self.shot_info.turn_over:
            cueable = [next_cue(cueable[0], len(self.players))]

        return ShotConstraints(
            ball_in_hand=BallInHandOptions.NONE,
            movable=[],
            cueable=cueable,
            hittable=(),
            call_shot=False,
        )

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

    def copy(self) -> _ThreeCushion:
        raise NotImplementedError("ThreeCushion copy needs to be implemented")

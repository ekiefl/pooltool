"""9-ball under the WPA Rules of Play

The rules follow chapter 5 of the World Pool-Billiards Association's *Rules of Play*
(effective 2026-10-21), the ruleset of the World Pool Championship and the other World
Nineball Tour events, available at https://wpapool.com/rules-of-play/. Section numbers
in this module refer to that document.

The World Nineball Tour's event rules change only equipment, racking and conduct, so
none of them appear here. The optional three-point break regulation (5.3(c)) is not
applied, since on tour a referee judges the break instead. The push out (5.4) needs the
shooter to declare it and is not implemented. Scoring is an APA-style points tally and
has no bearing on who wins the rack.
"""

from __future__ import annotations

import copy
from collections import Counter

import attrs

from pooltool.events.datatypes import EventType
from pooltool.events.filter import by_ball, by_time, by_type, filter_events
from pooltool.ruleset.datatypes import (
    BallInHandOptions,
    Player,
    Ruleset,
    ShotConstraints,
    ShotInfo,
)
from pooltool.ruleset.utils import (
    StateProbe,
    balls_that_hit_cushion,
    foot_spot,
    get_lowest_ball,
    get_off_table_ball_ids_during_shot,
    get_pocketed_ball_ids_during_shot,
    head_spot,
    is_ball_hit,
    is_ball_off_table,
    is_ball_pocketed,
    is_lowest_hit_first,
    is_numbered_ball_pocketed,
    spot_ball,
)
from pooltool.system.datatypes import System
from pooltool.utils.strenum import StrEnum


class Reason(StrEnum):
    NONE = ""
    SCRATCH = "Cue ball scratched!"
    NO_BALL_HIT = "No ball contacted"
    WRONG_BALL_FIRST = "Lowest ball not hit first"
    ILLEGAL_BREAK = "No ball pocketed and fewer than 4 balls driven to a rail"
    NO_RAIL = "Cushion not contacted after first contact"
    BALL_OFF_TABLE = "Ball driven off the table"
    THREE_FOULS = "Three consecutive fouls!"


def _is_scratch(shot: System) -> bool:
    """Cue ball pocketed or driven off the table (3.1)"""
    return is_ball_pocketed(shot, "cue") or is_ball_off_table(shot, "cue")


def is_break_requirement_met(shot: System) -> bool:
    """A ball pocketed, or at least four object balls driven to a rail (5.3(b))"""
    ball_pocketed = bool(len(get_pocketed_ball_ids_during_shot(shot, {"cue"})))
    enough_cushions = len(balls_that_hit_cushion(shot, exclude={"cue"})) >= 4
    return ball_pocketed or enough_cushions


def _is_cushion_hit_after_first_contact(shot: System) -> bool:
    first_contact_event = filter_events(
        shot.events,
        by_ball("cue"),
        by_type(EventType.BALL_BALL),
    )

    if not len(first_contact_event):
        return False

    first_contact_event = first_contact_event[0]

    post_first_contact_cushion_hits = filter_events(
        shot.events,
        by_time(first_contact_event.time),
        by_type([EventType.BALL_LINEAR_CUSHION, EventType.BALL_CIRCULAR_CUSHION]),
    )

    return bool(len(post_first_contact_cushion_hits))


def is_legal(shot: System, break_shot: bool) -> tuple[bool, str]:
    """Returns whether or not a shot is legal, and the reason

    The standard fouls of 5.7 that a simulation can judge: a scratch (3.1), wrong ball
    first (3.2), no rail after contact (3.3) and a ball driven off the table (3.5). On
    the break the rail requirement is four object balls to a rail unless a ball is
    pocketed (5.3(b)). Only the first foul found is reported.
    """
    if _is_scratch(shot):
        return False, Reason.SCRATCH
    if not is_ball_hit(shot):
        return False, Reason.NO_BALL_HIT
    if not is_lowest_hit_first(shot):
        return False, Reason.WRONG_BALL_FIRST
    if break_shot and not is_break_requirement_met(shot):
        return False, Reason.ILLEGAL_BREAK
    if (
        not break_shot
        and not _is_cushion_hit_after_first_contact(shot)
        and not is_numbered_ball_pocketed(shot)
    ):
        return False, Reason.NO_RAIL
    if len(get_off_table_ball_ids_during_shot(shot, {"cue"})):
        return False, Reason.BALL_OFF_TABLE

    return True, Reason.NONE


def is_turn_over(shot: System, legal: bool) -> bool:
    """The shooter stays at the table only after legally pocketing a ball (5.5)"""
    if not legal:
        return True

    ids = get_pocketed_ball_ids_during_shot(shot, exclude={"cue"})

    return not len(ids)


def is_game_over(shot: System, legal: bool) -> bool:
    """Legally pocketing the 9-ball on any shot, the break included, wins (5.5)"""
    if not legal:
        return False

    return is_ball_pocketed(shot, "9")


def needs_spotting(shot: System, legal: bool) -> bool:
    """Whether the 9-ball was pocketed on a foul or driven off the table (5.6)"""
    return (is_ball_pocketed(shot, "9") and not legal) or is_ball_off_table(shot, "9")


class _NineBall(Ruleset):
    def __init__(self, players: list[Player] | None = None) -> None:
        self.consecutive_fouls: Counter[str] = Counter()
        Ruleset.__init__(self, players)

    def process_shot(self, shot: System):
        """Override process_shot to track fouls and add log messages"""
        super().process_shot(shot)

        self._count_foul()

        ball_ids = get_pocketed_ball_ids_during_shot(shot, exclude={"cue"})
        if len(ball_ids):
            sentiment = "neutral" if self.shot_info.turn_over else "good"
            self.log.add_msg(
                f"Ball(s) potted: {', '.join(ball_ids)}", sentiment=sentiment
            )

        ball_ids = get_off_table_ball_ids_during_shot(shot, exclude={"cue"})
        if len(ball_ids):
            self.log.add_msg(
                f"Ball(s) off the table: {', '.join(ball_ids)}", sentiment="bad"
            )

        if not self.shot_info.legal:
            self.log.add_msg(f"Illegal shot! {self.shot_info.reason}", sentiment="bad")

        if self.shot_info.turn_over and not self.shot_info.game_over:
            self.log.add_msg(f"{self.last_player.name} is up!", sentiment="good")

    def _count_foul(self) -> None:
        """Track consecutive fouls within the rack (3.13)

        The referee must warn a shooter on two fouls; the warning is given through the
        log.
        """
        name = self.active_player.name
        if self.shot_info.legal:
            self.consecutive_fouls[name] = 0
            return

        self.consecutive_fouls[name] += 1
        if self.consecutive_fouls[name] == 2:
            self.log.add_msg(
                f"Warning: {name} is on two fouls. A third loses the rack.",
                sentiment="bad",
            )

    def _is_third_foul(self, legal: bool) -> bool:
        return not legal and self.consecutive_fouls[self.active_player.name] == 2

    def build_shot_info(self, shot: System) -> ShotInfo:
        legal, reason = is_legal(shot, break_shot=self.shot_number == 0)
        game_over = is_game_over(shot, legal)

        if self._is_third_foul(legal):
            game_over = True
            reason = Reason.THREE_FOULS

        turn_over = is_turn_over(shot, legal)
        winner = None
        if game_over:
            winner = self.active_player if legal else self.last_player
        score = self.get_score(shot, legal)

        return ShotInfo(
            player=self.active_player,
            legal=legal,
            reason=reason,
            turn_over=turn_over,
            game_over=game_over,
            winner=winner,
            score=score,
        )

    def initial_shot_constraints(self) -> ShotConstraints:
        return ShotConstraints(
            ball_in_hand=BallInHandOptions.BEHIND_LINE,
            movable=["cue"],
            cueable=["cue"],
            hittable=("1",),
            call_shot=False,
        )

    def next_shot_constraints(self, shot: System) -> ShotConstraints:
        """Constraints for the next shot

        Every foul gives ball in hand anywhere on the table (5.7). The hittable ball is
        the lowest one on the table after any spotting.
        """
        return ShotConstraints(
            ball_in_hand=(
                BallInHandOptions.NONE
                if self.shot_info.legal
                else BallInHandOptions.ANYWHERE
            ),
            movable=[] if self.shot_info.legal else ["cue"],
            cueable=["cue"],
            hittable=(get_lowest_ball(shot, when=StateProbe.CURRENT).id,),
            call_shot=False,
        )

    def get_score(self, shot: System, legal: bool) -> Counter:
        """APA-style point awards

        This doesn't mean much, because the winner is determined by who sinks the
        9-ball, not who has more points
        """
        if not legal:
            # No points earned for either player on an illegal shot
            return self.score

        points = 0
        for ball_id in get_pocketed_ball_ids_during_shot(shot):
            assert ball_id != "cue", "Legal shot has cue ball in pocket?"
            points += 2 if ball_id == "9" else 1

        points_this_turn = Counter({self.active_player.name: points})
        return self.score + points_this_turn

    def respot_balls(self, shot: System) -> None:
        """Respot the cue after a foul, and spot the 9-ball if it left play on one

        The 9-ball is the only object ball ever spotted (5.6). A ball driven off the
        table otherwise stays out of play (3.5).
        """
        if not self.shot_info.legal:
            spot_ball(shot, "cue", head_spot(shot), False)

        if needs_spotting(shot, self.shot_info.legal):
            spot_ball(shot, "9", foot_spot(shot), True)

    def copy(self) -> _NineBall:
        game = _NineBall()
        game.score = copy.deepcopy(self.score)
        game.consecutive_fouls = copy.deepcopy(self.consecutive_fouls)
        game.shot_number = self.shot_number
        game.turn_number = self.turn_number
        game.shot_constraints = attrs.evolve(self.shot_constraints)
        if hasattr(game, "shot_info"):
            game.shot_info = attrs.evolve(self.shot_info)
        game.players = self.players
        game.active_idx = self.active_idx
        game.log = self.log.copy()
        return game

"""8-ball under the UPA rules

The rules follow the United States Professional Poolplayers Association's *Official UPA
Rulebook for Amateur 8-Ball*, 2026 edition, available at
https://upatour.com/8-ball-rules/ and as a PDF at
https://upatour.com/wp-content/uploads/2026/01/8-Ball-Rules-Official-2026.pdf. Section
numbers in this module refer to that document.

Where the rulebook relies on the players, the simulation takes the strict reading:
every shot after the break must be called (6.0 lets obvious shots go uncalled), and a
shooter whose turn would continue cannot declare a safety (9.9). Rules about the
shooter's body, equipment, coaching, the shot clock and disputes have no counterpart
here. The three-consecutive-fouls rule (8.2) is marked pro-only by the UPA; it is on by
default and the log carries the required warning after the second foul.
"""

from __future__ import annotations

from collections import Counter

from pooltool.events.datatypes import EventType
from pooltool.events.filter import by_ball, by_time, by_type, filter_events
from pooltool.game.datatypes import GameType
from pooltool.layouts import get_rack
from pooltool.ruleset.datatypes import (
    BallInHandOptions,
    Player,
    Ruleset,
    ShotConstraints,
    ShotInfo,
)
from pooltool.ruleset.utils import (
    balls_that_hit_cushion,
    get_id_of_first_ball_hit,
    get_off_table_ball_ids_during_shot,
    get_out_of_play_ball_ids,
    get_pocketed_ball_ids_during_shot,
    head_spot,
    is_ball_hit,
    is_ball_off_table,
    is_ball_pocketed,
    is_ball_pocketed_in_pocket,
    is_beyond_head_string_at_start,
    is_numbered_ball_pocketed,
    is_shot_called_if_required,
    is_target_group_hit_first,
    respot,
    spot_ball,
)
from pooltool.system.datatypes import System
from pooltool.utils.strenum import StrEnum, auto


class Reason(StrEnum):
    NONE = ""
    ILLEGAL_BREAK = "Illegal break: no ball pocketed and fewer than 4 balls to a rail"
    SCRATCH = "Cue ball scratched!"
    NO_BALL_HIT = "No ball contacted"
    BAD_HIT = "First contact wasn't made with target balls"
    BALL_IN_KITCHEN = "Object ball behind the head string after a break foul"
    NO_RAIL = "Cushion not contacted after first contact"
    BALL_OFF_TABLE = "Ball driven off the table"
    NOT_CALLED = "Shot not called, but it was required!"
    EIGHT_BALL_FOUL = "8-ball sunk illegally (out of turn, wrong pocket or on a foul)!"
    EIGHT_BALL_OFF_TABLE = "8-ball driven off the table!"
    THREE_FOULS = "Three consecutive fouls!"


def is_break_requirement_met(shot: System) -> bool:
    """Whether a numbered ball was pocketed or four were driven to a rail (3.0)"""
    numbered_pocketed = bool(len(get_pocketed_ball_ids_during_shot(shot, {"cue"})))
    enough_cushions = len(balls_that_hit_cushion(shot, exclude={"cue"})) >= 4
    return numbered_pocketed or enough_cushions


def _is_scratch(shot: System) -> bool:
    """Cue ball pocketed or driven off the table (7.2)"""
    return is_ball_pocketed(shot, "cue") or is_ball_off_table(shot, "cue")


def _is_legal_break(shot: System) -> tuple[bool, str]:
    """Legality of the break (3.0)

    An unmet break requirement is an illegal break, which is re-racked rather than
    penalized with ball in hand. A break that meets the requirement can still carry a
    break foul: a scratch, or a numbered ball leaving the table.
    """
    if not is_break_requirement_met(shot):
        return False, Reason.ILLEGAL_BREAK
    if _is_scratch(shot):
        return False, Reason.SCRATCH
    if len(get_off_table_ball_ids_during_shot(shot, {"cue"})):
        return False, Reason.BALL_OFF_TABLE
    return True, Reason.NONE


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


def _is_first_contact_in_kitchen(shot: System, constraints: ShotConstraints) -> bool:
    """Whether a shot from behind the head string hit a ball that was also behind it

    After a break foul the incoming player has ball in hand behind the head string and
    must shoot an object ball beyond it (3.0, Foul On Break).
    """
    if constraints.ball_in_hand is not BallInHandOptions.BEHIND_LINE:
        return False

    first_hit = get_id_of_first_ball_hit(shot, cue="cue")
    if first_hit is None:
        return False

    return not is_beyond_head_string_at_start(shot, first_hit)


def _is_8_ball_pocketed_incorrectly(shot: System, constraints: ShotConstraints) -> bool:
    """Whether the 8-ball was pocketed out of turn or in the wrong pocket (8.0)"""
    if not is_ball_pocketed(shot, "8"):
        return False

    if "8" not in constraints.hittable:
        return True

    ball_id, pocket_id = filter_events(
        shot.events,
        by_type(EventType.BALL_POCKET),
        by_ball("8"),
    )[0].ids

    assert ball_id == "8"

    return pocket_id != constraints.pocket_call


def get_next_hittable_balls(
    shot: System, constraints: ShotConstraints, info: ShotInfo
) -> tuple[str, ...]:
    turn_over = info.turn_over
    curr_group = BallGroup.get(constraints.hittable)
    ball_call = constraints.ball_call

    if turn_over:
        return curr_group.next(shot).balls

    return curr_group.cont(shot, ball_call).balls


def is_legal(
    shot: System,
    constraints: ShotConstraints,
    break_shot: bool,
) -> tuple[bool, str]:
    """Returns whether or not a shot is legal, and the reason

    Ball in hand fouls are sections 7.2 to 7.5 of the rulebook; only the first one found
    is reported (7.0). Pocketing the 8-ball on a foul, out of turn or in the wrong
    pocket, or driving it off the table, loses the game (4.2, 7.5, 8.0).
    """
    if is_ball_off_table(shot, "8"):
        return False, Reason.EIGHT_BALL_OFF_TABLE

    if break_shot:
        return _is_legal_break(shot)

    cushion_after_contact = _is_cushion_hit_after_first_contact(shot)
    ball_pocketed = is_numbered_ball_pocketed(shot)

    reason = Reason.NONE
    legal = True
    if _is_scratch(shot):
        legal = False
        reason = Reason.SCRATCH
    elif not is_ball_hit(shot):
        legal = False
        reason = Reason.NO_BALL_HIT
    elif not is_target_group_hit_first(shot, constraints.hittable, "cue"):
        legal = False
        reason = Reason.BAD_HIT
    elif _is_first_contact_in_kitchen(shot, constraints):
        legal = False
        reason = Reason.BALL_IN_KITCHEN
    elif not cushion_after_contact and not ball_pocketed:
        legal = False
        reason = Reason.NO_RAIL
    elif len(get_off_table_ball_ids_during_shot(shot, {"cue"})):
        legal = False
        reason = Reason.BALL_OFF_TABLE
    elif not is_shot_called_if_required(constraints):
        legal = False
        reason = Reason.NOT_CALLED

    if _is_8_ball_pocketed_incorrectly(shot, constraints):
        legal = False
        reason = Reason.EIGHT_BALL_FOUL

    return legal, reason


def is_turn_over(shot: System, constraints: ShotConstraints, legal: bool) -> bool:
    if not legal:
        return True

    ids = get_pocketed_ball_ids_during_shot(shot)
    assert "cue" not in ids, "Legal shot has cue in pocket?"

    if not constraints.call_shot:
        return not any(ball_id in constraints.hittable for ball_id in ids)

    assert constraints.ball_call is not None
    assert constraints.pocket_call is not None

    return not is_ball_pocketed_in_pocket(
        shot, constraints.ball_call, constraints.pocket_call
    )


def is_game_over(shot: System) -> bool:
    """Whether the 8-ball left play, by pocket or over the rail (4.0, 7.5, 8.0)"""
    return is_ball_pocketed(shot, "8") or is_ball_off_table(shot, "8")


def decide_winner(
    game_over: bool, legal: bool, active: Player, other: Player
) -> Player | None:
    if not game_over:
        return None

    return active if legal else other


class _EightBall(Ruleset):
    """8-ball under the UPA rules

    Args:
        players:
            The players, in shooting order.
        three_foul_rule:
            Whether three consecutive fouls by a player lose the game (8.2). The UPA
            applies this in pro play only.
    """

    def __init__(
        self, players: list[Player] | None = None, three_foul_rule: bool = True
    ) -> None:
        self.breaking = True
        self.three_foul_rule = three_foul_rule
        self.consecutive_fouls: Counter[str] = Counter()
        Ruleset.__init__(self, players)

    @property
    def active_group(self) -> BallGroup:
        return BallGroup.get(self.shot_constraints.hittable)

    def process_shot(self, shot: System):
        """Override process_shot to track fouls and add log messages"""
        super().process_shot(shot)

        if self.shot_info.rerack:
            self.log.add_msg(
                f"{self.shot_info.reason}. Re-rack, {self.last_player.name} breaks.",
                sentiment="bad",
            )
            return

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
            shooting = self.active_group.next(shot)
            self.log.add_msg(
                f"{self.last_player.name} is up! Aiming at: {shooting}",
                sentiment="good",
            )

    def _count_foul(self) -> None:
        """Track consecutive fouls for the three-foul rule (8.2)

        The rulebook requires the opponent to warn the shooter after the second foul;
        the warning is given through the log.
        """
        name = self.active_player.name
        if self.shot_info.legal:
            self.consecutive_fouls[name] = 0
            return

        self.consecutive_fouls[name] += 1
        if self.three_foul_rule and self.consecutive_fouls[name] == 2:
            self.log.add_msg(
                f"Warning: {name} is on two fouls. A third loses the game.",
                sentiment="bad",
            )

    def _is_third_foul(self, legal: bool) -> bool:
        return (
            self.three_foul_rule
            and not legal
            and self.consecutive_fouls[self.active_player.name] == 2
        )

    def build_shot_info(self, shot: System) -> ShotInfo:
        legal, reason = is_legal(shot, self.shot_constraints, self.breaking)
        rerack = self.breaking and not is_break_requirement_met(shot)
        game_over = is_game_over(shot)

        if not rerack and not game_over and self._is_third_foul(legal):
            game_over = True
            reason = Reason.THREE_FOULS

        turn_over = is_turn_over(shot, self.shot_constraints, legal)
        winner = decide_winner(game_over, legal, self.active_player, self.last_player)
        score = self.get_score(shot, legal)

        return ShotInfo(
            player=self.active_player,
            legal=legal,
            reason=reason,
            turn_over=turn_over,
            game_over=game_over,
            winner=winner,
            score=score,
            rerack=rerack and not game_over,
        )

    def initial_shot_constraints(self) -> ShotConstraints:
        return ShotConstraints(
            ball_in_hand=BallInHandOptions.BEHIND_LINE,
            movable=["cue"],
            cueable=["cue"],
            hittable=BallGroup.UNDECIDED.balls,
            call_shot=False,
        )

    def next_shot_constraints(self, shot: System) -> ShotConstraints:
        """Constraints for the next shot

        After an illegal break the opponent breaks a fresh rack. A foul on a legal break
        gives ball in hand behind the head string (3.0); any later foul gives ball in
        hand anywhere (7.0).
        """
        if self.shot_info.rerack:
            return self.initial_shot_constraints()

        was_break = self.breaking
        self.breaking = False

        if self.shot_info.legal:
            ball_in_hand = BallInHandOptions.NONE
            movable = []
        elif was_break:
            ball_in_hand = BallInHandOptions.BEHIND_LINE
            movable = ["cue"]
        else:
            ball_in_hand = BallInHandOptions.ANYWHERE
            movable = ["cue"]

        hittable = get_next_hittable_balls(shot, self.shot_constraints, self.shot_info)

        return ShotConstraints(
            ball_in_hand=ball_in_hand,
            movable=movable,
            cueable=["cue"],
            hittable=hittable,
            call_shot=True,
        )

    def get_score(self, shot: System, legal: bool) -> Counter:
        """How many stripes/solids are down?

        Balls driven off the table count as pocketed (7.5).
        """
        other_group = self.active_group.next(shot)

        if self.active_group is BallGroup.UNDECIDED:
            # No points before solids/stripes is determined
            assert other_group is BallGroup.UNDECIDED
            return Counter()

        out_of_play = get_out_of_play_ball_ids(shot)
        num_stripes = sum(ball in BallGroup.STRIPES.balls for ball in out_of_play)
        num_solids = sum(ball in BallGroup.SOLIDS.balls for ball in out_of_play)

        if self.active_group is BallGroup.SOLIDS:
            return Counter(
                {
                    self.active_player.name: num_solids,
                    self.last_player.name: num_stripes,
                }
            )
        elif self.active_group is BallGroup.STRIPES:
            return Counter(
                {
                    self.active_player.name: num_stripes,
                    self.last_player.name: num_solids,
                }
            )
        elif self.active_group is BallGroup.EIGHT:
            if num_solids == 7:
                num_active = num_solids
                num_other = num_stripes
            else:
                num_active = num_stripes
                num_other = num_solids

            ball_call = self.shot_constraints.ball_call
            pocket_call = self.shot_constraints.pocket_call

            if (
                legal
                and ball_call == "8"
                and pocket_call is not None
                and is_ball_pocketed_in_pocket(shot, ball_call, pocket_call)
            ):
                num_active += 1

            return Counter(
                {self.active_player.name: num_active, self.last_player.name: num_other}
            )
        else:
            raise NotImplementedError(f"Unknown: {self.active_group}")

    def respot_balls(self, shot: System):
        """Re-rack after an illegal break, otherwise respot the cue after a foul

        The cue goes on the head spot, or the nearest free spot toward the head rail,
        which keeps it in the kitchen after a break foul. No object ball is ever
        spotted: a ball driven off the table stays out of play (7.5).
        """
        if self.shot_info.rerack:
            rerack(shot)
            return

        if not self.shot_info.legal:
            spot_ball(shot, "cue", head_spot(shot), False)

    def copy(self) -> _EightBall:
        raise NotImplementedError("EightBall copy needs to be implemented")


def rerack(shot: System) -> None:
    """Return every ball to a fresh rack, with the cue ball behind the head string"""
    rack = get_rack(GameType.EIGHTBALL, shot.table)
    assert set(rack) == set(shot.balls), "Shot balls do not match an 8-ball rack"

    for ball_id, racked in rack.items():
        respot(shot, ball_id, racked.state.rvw[0, 0], racked.state.rvw[0, 1])


class BallGroup(StrEnum):
    SOLIDS = auto()
    STRIPES = auto()
    UNDECIDED = auto()
    EIGHT = auto()

    @property
    def balls(self) -> tuple[str, ...]:
        """Return the ball IDs associated to a BallGroup"""
        return _group_to_balls_dict[self]

    def next(self, shot: System) -> BallGroup:
        """Get next player's ball-group"""
        if self is BallGroup.UNDECIDED:
            return BallGroup.UNDECIDED

        out_of_play = get_out_of_play_ball_ids(shot)
        stripes_done = sum(ball in BallGroup.STRIPES.balls for ball in out_of_play) == 7
        solids_done = sum(ball in BallGroup.SOLIDS.balls for ball in out_of_play) == 7

        if self is BallGroup.STRIPES:
            return BallGroup.SOLIDS if not solids_done else BallGroup.EIGHT

        if self is BallGroup.SOLIDS:
            return BallGroup.STRIPES if not stripes_done else BallGroup.EIGHT

        if self is BallGroup.EIGHT:
            if stripes_done and solids_done:
                # Both players on 8-ball
                return BallGroup.EIGHT
            elif stripes_done:
                return BallGroup.SOLIDS
            elif solids_done:
                return BallGroup.STRIPES
            else:
                raise ValueError(
                    "Currently BallGroup.EIGHT, but neither solids nor stripes are done"
                )

        raise NotImplementedError(f"{self} unknown to method `other`.")

    def cont(self, shot: System, ball_call: str | None) -> BallGroup:
        """Get the same player's ball-group for next shot"""
        if ball_call is None:
            # This is the break shot (it's illegal not to call a ball on every shot
            # except the break). Solids/stripes is yet to be determined.
            assert self is BallGroup.UNDECIDED
            return self

        if self is BallGroup.EIGHT:
            # Player remains on EIGHT until end of game (this clause would never be met
            # under standard circumstances, since when the player is on EIGHT, they
            # either end their turn, or win the game)
            return self

        stripes = BallGroup.STRIPES.balls
        solids = BallGroup.SOLIDS.balls

        if self is BallGroup.UNDECIDED:
            # The player potted a called ball, solidifying stripes/solids
            assert ball_call is not None
            if ball_call in stripes:
                group = BallGroup.STRIPES
            elif ball_call in solids:
                group = BallGroup.SOLIDS
            else:
                raise ValueError(
                    "Cannot call anything but STRIPES or SOLIDS when UNDECIDED"
                )
        else:
            # Player was on stripes/solids and continues to be on stripes/solids
            group = self

        # At this point, group is either SOLIDS or STRIPES
        assert group in (BallGroup.SOLIDS, BallGroup.STRIPES)

        # Upgrade group to EIGHT if all balls have been potted
        out_of_play = get_out_of_play_ball_ids(shot)
        if group is BallGroup.STRIPES:
            stripes_done = sum(ball in stripes for ball in out_of_play) == 7
            group = BallGroup.EIGHT if stripes_done else group
        elif group is BallGroup.SOLIDS:
            solids_done = sum(ball in solids for ball in out_of_play) == 7
            group = BallGroup.EIGHT if solids_done else group

        return group

    @classmethod
    def get(cls, balls: tuple[str, ...]) -> BallGroup:
        return _balls_to_group_dict[balls]


_group_to_balls_dict: dict[BallGroup, tuple[str, ...]] = {
    BallGroup.SOLIDS: tuple(str(i) for i in range(1, 8)),
    BallGroup.STRIPES: tuple(str(i) for i in range(9, 16)),
    BallGroup.UNDECIDED: tuple(str(i) for i in range(1, 16) if i != 8),
    BallGroup.EIGHT: ("8",),
}

_balls_to_group_dict: dict[tuple[str, ...], BallGroup] = {
    v: k for k, v in _group_to_balls_dict.items()
}

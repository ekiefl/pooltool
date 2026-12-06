from __future__ import annotations

from collections import Counter

import pooltool.constants as const
from pooltool.ruleset.datatypes import (
    BallInHandOptions,
    Ruleset,
    ShotConstraints,
    ShotInfo,
)
from pooltool.ruleset.utils import (
    get_pocketed_ball_ids_during_shot,
    head_spot,
    spot_ball,
)
from pooltool.system.datatypes import System


class _RulelessMode(Ruleset):
    def build_shot_info(self, shot: System) -> ShotInfo:
        return ShotInfo(
            player=self.active_player,
            legal=True,
            reason="",
            turn_over=False,
            game_over=False,
            winner=None,
            score=Counter(),
        )

    def initial_shot_constraints(self) -> ShotConstraints:
        return ShotConstraints(
            ball_in_hand=BallInHandOptions.ANYWHERE,
            movable=None,
            cueable=None,
            hittable=(),
            call_shot=False,
        )

    def next_shot_constraints(self, shot: System) -> ShotConstraints:
        return self.initial_shot_constraints()

    def respot_balls(self, shot: System):
        """Return the cued ball to the head spot if it left play; nothing else moves"""
        cue_ball = shot.balls[shot.cue.cue_ball_id]
        if cue_ball.state.s in const.out_of_play:
            spot_ball(shot, cue_ball.id, head_spot(shot), False)

    def process_shot(self, shot: System):
        """Override process_shot to add log messages"""
        super().process_shot(shot)

        ball_ids = get_pocketed_ball_ids_during_shot(shot)
        if len(ball_ids):
            self.log.add_msg(
                f"Ball(s) potted: {', '.join(ball_ids)}", sentiment="neutral"
            )

    def copy(self) -> _RulelessMode:
        raise NotImplementedError("RulelessMode copy needs to be implemented")

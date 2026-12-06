from collections.abc import Iterator

import pytest

import pooltool.constants as c
from pooltool.ani.collision import cue_avoid
from pooltool.ani.globals import Global
from pooltool.ani.modes.pick_ball import cueable_balls
from pooltool.ani.scene import SceneController
from pooltool.game.datatypes import GameType
from pooltool.ruleset import get_ruleset
from pooltool.ruleset.datatypes import Ruleset


@pytest.fixture
def balls_on_table(scene: SceneController) -> SceneController:
    """The scene with every ball resting on the table."""
    for ball in scene.balls.values():
        ball._ball.state.s = c.stationary
    return scene


@pytest.fixture
def game() -> Iterator[Ruleset]:
    """Nine ball with rules enforced, so only the cue ball can be cued."""
    previous = Global.game
    Global.game = get_ruleset(GameType.NINEBALL, enforce_rules=True)()
    yield Global.game
    Global.game = previous


def _ids(scene: SceneController) -> set[str]:
    return {ball._ball.id for ball in cueable_balls(scene)}


def test_rules_restrict_cueable_balls(balls_on_table: SceneController, game: Ruleset):
    assert _ids(balls_on_table) == {"cue"}


def test_no_rules_make_every_ball_on_the_table_cueable(
    balls_on_table: SceneController, game: Ruleset
):
    Global.game = get_ruleset(GameType.NINEBALL, enforce_rules=False)()
    assert _ids(balls_on_table) == set(balls_on_table.balls)


def test_balls_off_the_table_are_not_cueable(
    balls_on_table: SceneController, game: Ruleset
):
    Global.game = get_ruleset(GameType.NINEBALL, enforce_rules=False)()
    balls_on_table.balls["1"]._ball.state.s = c.pocketed
    assert _ids(balls_on_table) == {"cue"}


def test_refocusing_the_cue_keeps_the_node_cue_avoidance_watches(
    balls_on_table: SceneController, game: Ruleset
):
    cue = balls_on_table.cue
    cue.init_focus(balls_on_table.balls["cue"])
    cue_avoid.init_collisions()

    cue.init_focus(balls_on_table.balls["1"])

    focus = cue.get_node("cue_stick_focus")
    assert cue_avoid.avoid_nodes["cue_stick_focus"] == focus
    assert focus.getPos() == balls_on_table.balls["1"].get_node("pos").getPos()
    assert cue.get_node("cue_stick").getParent() == focus

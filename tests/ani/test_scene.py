from collections.abc import Callable, Iterator

import numpy as np
import pytest

from pooltool import aim
from pooltool.ani.animate import Interface
from pooltool.ani.camera import cam
from pooltool.ani.collision import cue_avoid
from pooltool.ani.globals import Global
from pooltool.ani.scene import SceneController, visual
from pooltool.evolution.engine import SimulationEngine
from pooltool.evolution.event_based.simulate import simulate
from pooltool.objects.ball.datatypes import Ball
from pooltool.objects.cue.datatypes import Cue
from pooltool.objects.table.datatypes import Table
from pooltool.objects.table.specs import TableType
from pooltool.system.datatypes import System, multisystem


def _rolled_in(engine: SimulationEngine, table: Table) -> System:
    """A lone cue ball rolled from the middle of the table into the top right corner"""
    ball = Ball.create("cue", xy=(table.w / 2, table.l / 2))
    shot = System(cue=Cue(cue_ball_id="cue"), table=table, balls=(ball,))
    pocket = table.pockets["rt"].center
    shot.strike(V0=2.0, phi=aim.at_pos(shot, np.array([pocket[0], pocket[1], 0.0])))
    simulate(shot, engine=engine, inplace=True)
    return shot


@pytest.fixture
def open_scene(
    interface: Interface,
) -> Iterator[Callable[[list[System]], SceneController]]:
    """Open a scene of systems, showing the first"""

    def _open(systems: list[System]) -> SceneController:
        multisystem.reset()
        for system in systems:
            multisystem.append(system)
        interface.create_scene()
        cue_avoid.init_collisions()
        return visual

    yield _open

    Global.mode_mgr.end_mode()
    interface.close_scene()


def test_a_ball_pocketed_last_ends_the_playback_in_its_pocket(
    open_scene: Callable[[list[System]], SceneController], engine: SimulationEngine
):
    shot = _rolled_in(engine, Table.default())
    assert shot.balls["cue"].state.rvw[0][2] < 0
    scene = open_scene([shot])

    scene.build_shot_animation(animate_stroke=False)
    assert scene.playback is not None
    scene.playback.seek(scene.playback.duration)

    assert scene.balls["cue"].get_render_state()[2] < 0


def test_switching_to_a_shot_on_another_table_draws_that_table_under_the_camera(
    open_scene: Callable[[list[System]], SceneController], engine: SimulationEngine
):
    pool = _rolled_in(engine, Table.default())
    snooker = _rolled_in(engine, Table.default(TableType.SNOOKER))
    scene = open_scene([pool, snooker])

    scene.switch_rendered_system(1)

    tables = Global.render.find("scene").findAllMatches("table")
    assert tables.getNumPaths() == 1
    assert tables[0] == scene.table.get_node("table")
    assert scene.table._table.table_type is TableType.SNOOKER
    assert cam.fixation.getParent() == scene.table.get_node("table")
    assert scene.environment is not None


def test_switching_between_shots_on_one_table_keeps_the_drawn_table(
    open_scene: Callable[[list[System]], SceneController], engine: SimulationEngine
):
    first = _rolled_in(engine, Table.default())
    second = first.copy()
    second.table.pockets["rt"].contains.clear()
    assert first.table != second.table
    scene = open_scene([first, second])
    table, environment = scene.table, scene.environment

    scene.switch_rendered_system(1)

    assert scene.table is table
    assert scene.environment is environment

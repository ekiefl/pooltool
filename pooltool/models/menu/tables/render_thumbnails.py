"""Render the table thumbnails shown on the New Game screen.

Run from the repository root (needs a display; on a headless machine use
``xvfb-run -a``):

    python pooltool/models/menu/tables/render_thumbnails.py

One PNG per table model is written next to this script, named after the model
(``TableModelDescr.name``), at 360 x 225 pixels.
"""

from __future__ import annotations

import sys
from pathlib import Path

from panda3d.core import Filename, PNMImage, loadPrcFileData

loadPrcFileData("", "win-size 1440 900\nsync-video false\naudio-library-name null")

from pooltool.ani.animate import Game
from pooltool.ani.camera import cam
from pooltool.ani.globals import Global
from pooltool.ani.hud import hud
from pooltool.ani.scene import visual
from pooltool.game.datatypes import GameType
from pooltool.layouts import get_rack
from pooltool.objects.cue.datatypes import Cue
from pooltool.objects.table.collection import TableName, prebuilt_specs
from pooltool.objects.table.datatypes import Table
from pooltool.system.datatypes import System

OUT_DIR = Path(__file__).parent
SIZE = (360, 225)

TABLES: dict[TableName, GameType] = {
    TableName.SEVEN_FOOT_SHOWOOD: GameType.NINEBALL,
    TableName.SNOOKER_GENERIC: GameType.SNOOKER,
    TableName.CAROM_TOURNAMENT: GameType.THREECUSHION,
    TableName.CAROM_BLACK_ASH_FLUTED: GameType.THREECUSHION,
    TableName.CAROM_ANTHRACITE_CURVED: GameType.THREECUSHION,
    TableName.CAROM_BLACK_FRAME_V_LEGS: GameType.THREECUSHION,
}


def render(game: Game, name: TableName, game_type: GameType) -> Path:
    table = Table.from_table_specs(prebuilt_specs(name))
    balls = get_rack(game_type=game_type, table=table, spacing_factor=1e-3)
    cue = Cue.from_game_type(game_type)
    cue.cue_ball_id = next(iter(balls))
    game.attach_system(System(table=table, balls=balls, cue=cue))
    game.create_scene()
    visual.cue.hide()
    if cam.fixation_object is not None:
        cam.fixation_object.hide()

    # Look at the table centre from a corner, slightly above
    cam.rotate(phi=-118, theta=40)
    cam.node.setX(1.55 * table.l + 0.9)

    for _ in range(4):
        game.taskMgr.step()

    assert game.win is not None
    img = PNMImage()
    game.win.getScreenshot(img)
    small = PNMImage(*SIZE)
    small.gaussianFilterFrom(1.0, img)

    assert table.model_descr is not None
    path = OUT_DIR / f"{table.model_descr.name}.png"
    small.write(Filename.fromOsSpecific(str(path)))

    game.close_scene()
    return path


def main() -> None:
    game = Game()
    game.setFrameRateMeter(False)
    Global.mode_mgr.end_mode()
    hud.destroy()
    for name, game_type in TABLES.items():
        print(render(game, name, game_type))
    sys.exit(0)


if __name__ == "__main__":
    main()

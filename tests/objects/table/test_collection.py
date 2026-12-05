import numpy as np
import pytest
from direct.showbase.Loader import Loader as ShowBaseLoader
from panda3d.core import Filename, Loader, NodePath

from pooltool.game.datatypes import GameType
from pooltool.objects.table.collection import (
    TABLE_SPECS,
    TableName,
    default_specs_from_game_type,
    default_specs_from_table_type,
)
from pooltool.objects.table.datatypes import Table
from pooltool.objects.table.specs import BilliardTableSpecs, TableModelDescr, TableType

CAROM_TABLES = [
    TableName.CAROM_TOURNAMENT,
    TableName.CAROM_BLACK_ASH_FLUTED,
    TableName.CAROM_ANTHRACITE_CURVED,
    TableName.CAROM_BLACK_FRAME_V_LEGS,
]


def _load(path: str) -> NodePath:
    ShowBaseLoader._loadPythonFileTypes()
    return NodePath(
        Loader.get_global_ptr().load_sync(Filename.from_os_specific(str(path)))
    )


@pytest.mark.parametrize("name", list(TableName))
def test_every_prebuilt_table_has_its_model(name: TableName):
    descr = TABLE_SPECS[name].model_descr
    assert descr.get_path(use_pbr=False)
    assert descr.get_path(use_pbr=True)


@pytest.mark.parametrize("name", CAROM_TABLES)
def test_carom_tables_are_regulation_billiard_tables(name: TableName):
    specs = TABLE_SPECS[name]
    assert isinstance(specs, BilliardTableSpecs)
    assert specs.table_type == TableType.BILLIARD
    assert (specs.l, specs.w) == pytest.approx((2.84, 1.42))
    assert specs.model_descr != TableModelDescr.null()


def test_carom_tables_have_their_own_models():
    names = {TABLE_SPECS[name].model_descr.name for name in CAROM_TABLES}
    assert len(names) == len(CAROM_TABLES)


def test_three_cushion_is_played_on_the_tournament_carom_table():
    tournament = TABLE_SPECS[TableName.CAROM_TOURNAMENT]
    assert default_specs_from_game_type(GameType.THREECUSHION) == tournament
    assert default_specs_from_table_type(TableType.BILLIARD) == tournament


@pytest.mark.parametrize("name", CAROM_TABLES)
def test_carom_table_models_fit_the_simulated_table(name: TableName):
    """The model's cloth is the playing surface and its legs stand on the floor"""
    specs = TABLE_SPECS[name]
    assert isinstance(specs, BilliardTableSpecs)
    table = Table.prebuilt(name)
    model = _load(specs.model_descr.get_path())
    low, high = (np.array(point) for point in model.getTightBounds())

    # Centred on the playing surface, the frame outside the cushions
    assert (low[0] + high[0]) / 2 == pytest.approx(table.w / 2, abs=1e-4)
    assert (low[1] + high[1]) / 2 == pytest.approx(table.l / 2, abs=1e-4)
    assert -low[0] > specs.cushion_width + 0.07
    assert -low[1] > specs.cushion_width + 0.07
    assert -low[0] < 0.3

    # Rail top 8 mm above the cushion nose (the diamonds stand 0.5 mm proud of it),
    # base on the floor
    cushion_height = max(s.p1[2] for s in table.cushion_segments.linear.values())
    assert high[2] == pytest.approx(cushion_height + 0.008 + 0.0005, abs=1e-4)
    assert low[2] == pytest.approx(-table.height, abs=1e-4)

    # The cloth is at z = 0 over the whole playing surface
    cloth = model.find("**/cloth")
    assert not cloth.isEmpty()
    cloth_low, cloth_high = cloth.getTightBounds()
    assert cloth_low[2] == pytest.approx(0.0, abs=1e-6)
    assert cloth_low[0] < 0.0 and cloth_high[0] > table.w
    assert cloth_low[1] < 0.0 and cloth_high[1] > table.l

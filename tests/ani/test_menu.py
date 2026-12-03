from collections.abc import Iterator

import pytest

from pooltool.ani.animate import Interface
from pooltool.ani.constants import model_dir
from pooltool.ani.globals import Global
from pooltool.ani.menu import MenuRegistry
from pooltool.ani.menu.menus.game_setup import (
    CAROM_TABLES,
    GAME_ORDER,
    table_for,
    tables_for,
)
from pooltool.ani.ui.controls import AIMING, COLUMNS, NOW
from pooltool.game.datatypes import GameType
from pooltool.objects.table.collection import TableName, prebuilt_specs


@pytest.mark.parametrize("game_type", list(GameType))
def test_every_game_type_offers_tables(game_type: GameType):
    tables = tables_for(game_type)
    assert tables
    assert game_type in GAME_ORDER


@pytest.mark.parametrize("game_type", list(GameType))
def test_offered_tables_are_finished_and_have_thumbnails(game_type: GameType):
    for name in tables_for(game_type):
        assert "work in progress" not in name
        model = prebuilt_specs(name).model_descr.name
        assert (model_dir / "menu" / "tables" / f"{model}.png").exists()


def test_carom_games_offer_the_four_carom_tables_in_order():
    for game_type in (GameType.THREECUSHION, GameType.SUMTOTHREE):
        assert tables_for(game_type) == CAROM_TABLES
    assert CAROM_TABLES[0] == TableName.CAROM_TOURNAMENT


def test_pool_and_snooker_only_offer_their_own_table():
    assert tables_for(GameType.NINEBALL) == [TableName.SEVEN_FOOT_SHOWOOD]
    assert tables_for(GameType.EIGHTBALL) == [TableName.SEVEN_FOOT_SHOWOOD]
    assert tables_for(GameType.SNOOKER) == [TableName.SNOOKER_GENERIC]


def test_switching_game_keeps_a_fitting_table_and_replaces_one_that_does_not():
    assert (
        table_for(GameType.SUMTOTHREE, TableName.CAROM_ANTHRACITE_CURVED)
        == TableName.CAROM_ANTHRACITE_CURVED
    )
    assert (
        table_for(GameType.NINEBALL, TableName.CAROM_ANTHRACITE_CURVED)
        == TableName.SEVEN_FOOT_SHOWOOD
    )
    assert (
        table_for(GameType.THREECUSHION, TableName.SNOOKER_GENERIC)
        == TableName.CAROM_TOURNAMENT
    )


def test_controls_list_the_keys_missing_from_the_old_help():
    aiming = {control.keys: control.text for control in AIMING.controls}
    assert "Leave aiming" in aiming[("V",)]
    assert aiming[("Space",)] == "Shoot now"
    assert ("J", "K") in aiming

    all_keys = {
        control.keys
        for column in COLUMNS
        for group in column
        for control in group.controls
    }
    assert ("1",) in all_keys
    assert ("2",) in all_keys
    assert ("P", "N") in all_keys
    # The debugger is for developers
    assert ("I",) not in all_keys


def test_aim_mode_highlights_the_aiming_keys():
    _title, group, keys = NOW["aim"]
    assert group is AIMING
    assert any(control.keys == ("V",) for control in keys)


@pytest.fixture
def menus(interface: Interface) -> Iterator[None]:
    MenuRegistry.hide_all()
    yield
    MenuRegistry.hide_all()


def _current() -> str:
    menu = MenuRegistry.get_current_menu()
    assert menu is not None
    return menu.name


@pytest.mark.usefixtures("menus")
def test_escape_in_a_sub_menu_goes_back_instead_of_quitting():
    MenuRegistry.show_menu("main_menu")
    MenuRegistry.show_menu("settings")
    assert _current() == "settings"

    menu = MenuRegistry.get_current_menu()
    assert menu is not None
    menu.on_key("escape")
    assert _current() == "main_menu"


@pytest.mark.usefixtures("menus")
def test_back_returns_to_the_menu_a_screen_was_opened_from():
    MenuRegistry.reset("pause")
    MenuRegistry.show_menu("settings")
    MenuRegistry.back()
    assert _current() == "pause"

    # Without history, Back leads to the main menu
    MenuRegistry.reset("controls")
    MenuRegistry.back()
    assert _current() == "main_menu"


@pytest.mark.usefixtures("menus")
def test_escape_in_main_menu_without_a_game_asks_before_quitting():
    MenuRegistry.reset("main_menu")
    menu = MenuRegistry.get_current_menu()
    assert menu is not None
    menu.on_key("escape")
    assert menu.dialog is not None

    # A second Escape cancels the question
    menu.on_key("escape")
    assert menu.dialog is None
    assert _current() == "main_menu"


@pytest.mark.usefixtures("menus")
def test_escape_in_pause_menu_resumes_the_game():
    received: list[str] = []
    Global.base.accept("resume-game", lambda: received.append("resume-game"))
    try:
        MenuRegistry.reset("pause")
        menu = MenuRegistry.get_current_menu()
        assert menu is not None
        menu.on_key("escape")
        Global.base.messenger.send("noop")  # events are delivered synchronously
        assert received == ["resume-game"]
    finally:
        Global.base.ignore("resume-game")


@pytest.mark.usefixtures("menus")
@pytest.mark.parametrize(
    "name", ["main_menu", "game_setup", "settings", "controls", "pause"]
)
def test_every_menu_can_be_shown_and_hidden(name: str):
    MenuRegistry.reset(name)
    menu = MenuRegistry.get_current_menu()
    assert menu is not None and menu.root is not None
    MenuRegistry.hide_all()
    assert menu.root is None

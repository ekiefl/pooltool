from pooltool.ani.menu._registry import MenuNavigator, MenuRegistry, game_in_progress
from pooltool.ani.menu.menus.controls import ControlsMenu
from pooltool.ani.menu.menus.game_setup import GameSetupMenu
from pooltool.ani.menu.menus.main_menu import MainMenu
from pooltool.ani.menu.menus.pause import PauseMenu
from pooltool.ani.menu.menus.settings import SettingsMenu

MenuRegistry.register(ControlsMenu)
MenuRegistry.register(GameSetupMenu)
MenuRegistry.register(MainMenu)
MenuRegistry.register(PauseMenu)
MenuRegistry.register(SettingsMenu)

__all__ = [
    "MenuNavigator",
    "MenuRegistry",
    "game_in_progress",
]

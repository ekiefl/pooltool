import sys
from collections.abc import Callable
from typing import ClassVar

from pooltool.ani.globals import Global
from pooltool.ani.menu._base import BaseMenu
from pooltool.system.datatypes import multisystem


def game_in_progress() -> bool:
    """Whether a game is loaded that can be resumed"""
    return Global.game is not None and len(multisystem) > 0


class MenuRegistry:
    _menus: ClassVar[dict[str, type[BaseMenu]]] = {}
    _current_menu: ClassVar[BaseMenu | None] = None
    _history: ClassVar[list[str]] = []

    @classmethod
    def register(cls, menu_class: type[BaseMenu]) -> None:
        cls._menus[menu_class.name] = menu_class

    @classmethod
    def get_menu_class(cls, name: str) -> type[BaseMenu]:
        if name not in cls._menus:
            raise KeyError(f"Menu '{name}' not registered")
        return cls._menus[name]

    @classmethod
    def create_menu(cls, name: str) -> BaseMenu:
        menu_class = cls.get_menu_class(name)
        return menu_class()

    @classmethod
    def show_menu(cls, name: str, remember: bool = True) -> None:
        """Show a menu. With `remember`, the current menu is where Back returns to."""
        if cls._current_menu:
            if remember and cls._current_menu.name != name:
                cls._history.append(cls._current_menu.name)
            cls._current_menu.hide()

        cls._current_menu = cls.create_menu(name)
        assert cls._current_menu is not None
        cls._current_menu.show()

    @classmethod
    def back(cls) -> None:
        """Return to the menu this one was opened from (the main menu by default)"""
        name = cls._history.pop() if cls._history else "main_menu"
        cls.show_menu(name, remember=False)

    @classmethod
    def reset(cls, name: str) -> None:
        """Show a menu and forget the navigation history"""
        cls._history.clear()
        cls.show_menu(name, remember=False)

    @classmethod
    def hide_all(cls) -> None:
        if cls._current_menu:
            cls._current_menu.hide()
            cls._current_menu = None
        cls._history.clear()

    @classmethod
    def get_current_menu(cls) -> BaseMenu | None:
        return cls._current_menu


class MenuNavigator:
    @staticmethod
    def go_to_menu(menu_name: str) -> Callable[[], None]:
        def navigate():
            MenuRegistry.show_menu(menu_name)

        return navigate

    @staticmethod
    def back() -> None:
        MenuRegistry.back()

    @staticmethod
    def quit_application() -> None:
        sys.exit()

    @staticmethod
    def start_game() -> None:
        """Start a new game with the current settings, ending any game in progress"""
        Global.base.messenger.send("start-new-game")

    @staticmethod
    def resume_game() -> None:
        Global.base.messenger.send("resume-game")

    @staticmethod
    def restart_game() -> None:
        Global.base.messenger.send("restart-game")

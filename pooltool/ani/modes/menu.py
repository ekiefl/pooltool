from typing import ClassVar

import pooltool.ani.tasks as tasks
from pooltool.ani.action import Action
from pooltool.ani.menu import MenuRegistry
from pooltool.ani.modes.datatypes import BaseMode, Mode
from pooltool.ani.mouse import MouseMode, mouse

#: Keys the menus react to. Everything else is done with the mouse.
MENU_KEYS = ("escape", "enter", "arrow_up", "arrow_down", "n", "h")


class MenuMode(BaseMode):
    name = Mode.menu
    default_keymap: ClassVar[dict[Action, bool]] = {
        Action.exit: False,
    }

    def enter(self, menu: str | None = None):
        """Show a menu

        Args:
            menu:
                The menu to show, forgetting where earlier menus were opened from. If
                None, the current menu is shown again, or the main menu if there is none.
        """
        mouse.mode(MouseMode.ABSOLUTE)

        current_menu = MenuRegistry.get_current_menu()
        if menu is not None:
            MenuRegistry.reset(menu)
        elif current_menu:
            MenuRegistry.show_menu(current_menu.name, remember=False)
        else:
            MenuRegistry.show_menu("main_menu")

        for key in MENU_KEYS:
            tasks.register_event(key, self.on_key, [key])

    def exit(self):
        MenuRegistry.hide_all()

    def on_key(self, key: str) -> None:
        current_menu = MenuRegistry.get_current_menu()
        if current_menu is None:
            return
        handler = getattr(current_menu, "on_key", None)
        if handler is not None:
            handler(key)
        elif key == "escape":
            MenuRegistry.back()

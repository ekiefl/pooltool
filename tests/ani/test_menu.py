from collections.abc import Iterator

import pytest

from pooltool.ani.animate import Interface
from pooltool.ani.menu import MenuRegistry
from pooltool.ani.menu._datatypes import MenuInput


@pytest.fixture
def menus(interface: Interface) -> Iterator[type[MenuRegistry]]:
    yield MenuRegistry
    MenuRegistry.hide_all()


def _first_input() -> MenuInput:
    menu = MenuRegistry.get_current_menu()
    assert menu is not None
    return next(e for e in menu.elements.elements if isinstance(e, MenuInput))


def test_focusing_an_input_after_leaving_a_menu_with_a_focused_input(
    interface: Interface, menus: type[MenuRegistry]
):
    menus.show_menu("settings")
    _first_input().direct_entry["focus"] = True
    interface.task_mgr.step()

    menus.show_menu("main_menu")
    menus.show_menu("settings")
    entry = _first_input()
    entry.direct_entry["focus"] = True
    interface.task_mgr.step()

    assert entry.has_focus

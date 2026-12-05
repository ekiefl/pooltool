"""The frame every menu screen is drawn in: sidebar, content panel, keyboard focus"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence

import attrs
from direct.gui.DirectGui import DirectFrame
from direct.gui.OnscreenImage import OnscreenImage
from panda3d.core import NodePath, TransparencyAttrib

import pooltool
from pooltool.ani.constants import logo_paths, model_dir
from pooltool.ani.globals import Global
from pooltool.ani.menu._widgets import ConfirmDialog, Focusable, NavItem
from pooltool.ani.ui import theme
from pooltool.utils import panda_path

MENU_ASSETS = model_dir / "menu"

SIDEBAR_WIDTH = 206.0
PANEL_X, PANEL_Y = 224.0, 18.0
PANEL_W, PANEL_H = theme.WIDTH - PANEL_X - 18.0, theme.HEIGHT - 2 * PANEL_Y


@attrs.define
class NavSpec:
    """One sidebar entry"""

    text: str
    command: Callable[[], None]
    keys: Sequence[str] = ()
    sub: str | None = None
    active: bool = False
    separator_before: bool = False
    focus: bool = False


def _set_hud_visible(visible: bool) -> None:
    from pooltool.ani.hud import hud

    hud.set_visible(visible)


class BaseMenu(ABC):
    """A menu screen

    Subclasses build their content in :meth:`build` and may override the key handlers.
    ``backdrop`` decides whether pooltool's background image covers the scene (main
    menu, settings, ...) or the game stays visible behind the menu (pause menu).
    """

    name: str = "_base"
    backdrop: bool = True

    @property
    def show_hud(self) -> bool:
        """Whether the game's HUD stays visible behind this menu"""
        return not self.backdrop

    def __init__(self) -> None:
        if self.name == "_base":
            raise NotImplementedError(
                f"{self.__class__.__name__} must declare a `name` class attribute."
            )
        self.root: NodePath | None = None
        self.background: DirectFrame | None = None
        self.focusables: list[Focusable] = []
        self.focus_index: int | None = None
        self.dialog: ConfirmDialog | None = None

    # ---------------------------------------------------------------- lifecycle

    def show(self) -> None:
        if self.backdrop:
            self._create_backdrop()
        _set_hud_visible(self.show_hud)
        self.root = theme.layout_root(f"menu_{self.name}")
        self.focusables = []
        self.focus_index = None
        self.build()

    def hide(self) -> None:
        if self.dialog is not None:
            self.dialog.destroy()
            self.dialog = None
        if self.root is not None:
            self.root.removeNode()
            self.root = None
        if self.background is not None:
            self.background.removeNode()
            self.background = None

    def rebuild(self) -> None:
        """Draw the menu again, e.g. after its state changed"""
        focus = self.focus_index
        if self.root is not None:
            self.root.removeNode()
        self.root = theme.layout_root(f"menu_{self.name}")
        self.focusables = []
        self.focus_index = None
        self.build()
        if focus is not None and focus < len(self.focusables):
            self.set_focus(focus)

    @abstractmethod
    def build(self) -> None:
        pass

    def _create_backdrop(self) -> None:
        self.background = DirectFrame(
            frameColor=(0, 0, 0, 1),
            frameSize=(-1, 1, -1, 1),
            parent=Global.render2d,
        )
        self.background.setImage(panda_path(MENU_ASSETS / "menu_background.jpeg"))
        logo = OnscreenImage(
            image=panda_path(logo_paths["default"]),
            pos=(0, 0, 0.65),
            parent=self.background,
            scale=(1.4 * 0.25, 1, 1.4 * 0.22),
        )
        logo.setTransparency(TransparencyAttrib.MAlpha)

    # ----------------------------------------------------------------- building

    def sidebar(
        self,
        items: Sequence[NavSpec],
        title: str = "pooltool",
        subtitle: str | None = None,
        footer: Sequence[tuple[Sequence[str], str]] = (),
        width: float = SIDEBAR_WIDTH,
    ) -> list[NavItem]:
        """Draw the dark sidebar on the left with its entries"""
        assert self.root is not None
        theme.rect(self.root, 0, 0, width, theme.HEIGHT, theme.SIDEBAR)
        theme.rect(self.root, width - 1, 0, 1, theme.HEIGHT, (1, 1, 1, 0.06))

        if subtitle is None:
            subtitle = f"v{pooltool.__version__}"
        theme.label(self.root, title, 20, 40, 15, theme.TEXT, "semibold")
        theme.label(self.root, subtitle, 20, 56, 10.5, theme.TEXT_DIM)

        y = 76.0 + 13 * subtitle.count("\n")
        navs: list[NavItem] = []
        for spec in items:
            if spec.separator_before:
                theme.rect(self.root, 20, y + 8, width - 40, 1, theme.LINE)
                y += 17
            item = NavItem(
                self.root,
                0,
                y,
                width,
                spec.text,
                spec.command,
                spec.keys,
                spec.sub,
                active=spec.active,
            )
            self.add_focusable(item)
            if spec.focus:
                self.set_focus(len(self.focusables) - 1)
            navs.append(item)
            y += item.height

        x = 20.0
        for keys, text in footer:
            x += theme.keys_row(self.root, keys, x, theme.HEIGHT - 36) + 6
            theme.label(self.root, text, x, theme.HEIGHT - 22.5, 10.5, theme.TEXT_FAINT)
            x += theme.text_width(text, 10.5) + 12
        return navs

    def panel(self, title: str, subtitle: str = "") -> NodePath:
        """Draw the content panel right of the sidebar. Children use panel coordinates."""
        assert self.root is not None
        node = self.root.attachNewNode("panel")
        node.setPos(PANEL_X, 0, -PANEL_Y)
        theme.rect(node, 0, 0, PANEL_W, PANEL_H, theme.PANEL)
        theme.label(node, title, 22, 38, 16, theme.TEXT, "semibold")
        if subtitle:
            x = 22 + theme.text_width(title, 16, "semibold") + 10
            theme.label(node, subtitle, x, 38, 11, theme.TEXT_DIM)
        return node

    def bottom_bar(self, panel: NodePath) -> float:
        """Draw the separator of the bottom bar; returns the y of the bar's centre"""
        theme.rect(panel, 0, PANEL_H - 56, PANEL_W, 1, theme.LINE)
        return PANEL_H - 28

    # -------------------------------------------------------------------- focus

    def add_focusable(self, item: Focusable) -> None:
        self.focusables.append(item)

    def set_focus(self, index: int | None) -> None:
        if self.focus_index is not None and self.focus_index < len(self.focusables):
            self.focusables[self.focus_index].set_focus(False)
        self.focus_index = index
        if index is not None:
            self.focusables[index].set_focus(True)

    def move_focus(self, step: int) -> None:
        if not self.focusables:
            return
        if self.focus_index is None:
            index = 0 if step > 0 else len(self.focusables) - 1
        else:
            index = (self.focus_index + step) % len(self.focusables)
        self.set_focus(index)

    # --------------------------------------------------------------------- keys

    def on_key(self, key: str) -> None:
        if self.dialog is not None:
            self.dialog.on_key(key)
            return

        if key == "escape":
            self.on_escape()
        elif key == "arrow_up":
            self.move_focus(-1)
        elif key == "arrow_down":
            self.move_focus(1)
        elif key == "enter":
            self.on_enter()
        else:
            self.on_other_key(key)

    def on_escape(self) -> None:
        from pooltool.ani.menu._registry import MenuNavigator

        MenuNavigator.back()

    def on_enter(self) -> None:
        if self.focus_index is not None:
            self.focusables[self.focus_index].activate()

    def on_other_key(self, key: str) -> None:
        pass

    # ------------------------------------------------------------------- dialog

    def ask_quit(self) -> None:
        from pooltool.ani.menu._registry import MenuNavigator, game_in_progress

        message = (
            "The game in progress will be lost."
            if game_in_progress()
            else "See you at the table."
        )
        self.confirm("Quit pooltool?", message, "Quit", MenuNavigator.quit_application)

    def confirm(
        self, title: str, message: str, confirm_text: str, command: Callable[[], None]
    ) -> None:
        def _closed() -> None:
            self.dialog = None

        self.dialog = ConfirmDialog(title, message, confirm_text, command, _closed)

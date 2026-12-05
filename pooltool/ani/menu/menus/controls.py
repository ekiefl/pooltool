from pooltool.ani.menu._base import BaseMenu
from pooltool.ani.menu._registry import game_in_progress
from pooltool.ani.ui.controls import draw_controls


class ControlsMenu(BaseMenu):
    """All controls, as in the in-game overlay (key H)"""

    name: str = "controls"

    @property
    def backdrop(self) -> bool:  # type: ignore[override]
        # Over a paused game, show the table behind the list
        return not game_in_progress()

    @property
    def show_hud(self) -> bool:
        return False

    def build(self) -> None:
        assert self.root is not None
        draw_controls(self.root, None, ("Esc", "back"))

    def on_other_key(self, key: str) -> None:
        if key == "h":
            self.on_escape()

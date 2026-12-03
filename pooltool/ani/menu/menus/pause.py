from pooltool.ani.globals import Global
from pooltool.ani.menu._base import BaseMenu, NavSpec
from pooltool.ani.menu._registry import MenuNavigator
from pooltool.ani.ui import theme


class PauseMenu(BaseMenu):
    """Shown over the game when Esc is pressed. The game waits until Resume."""

    name: str = "pause"
    backdrop: bool = False

    def build(self) -> None:
        assert self.root is not None
        # Dim the game a little so the menu reads as on top of it
        theme.rect(self.root, 0, 0, theme.WIDTH, theme.HEIGHT, (0, 0, 0, 0.3))
        items = [
            NavSpec("Resume", MenuNavigator.resume_game, keys=("Esc",), focus=True),
            NavSpec("Restart", self.ask_restart),
            NavSpec("Controls", MenuNavigator.go_to_menu("controls"), keys=("H",)),
            NavSpec("Settings", MenuNavigator.go_to_menu("settings")),
            NavSpec(
                "Main Menu",
                MenuNavigator.go_to_menu("main_menu"),
                separator_before=True,
            ),
            NavSpec("Quit", self.ask_quit),
        ]
        self.sidebar(
            items,
            title="Paused",
            subtitle=Global.game_label.replace(" · ", "\n"),
            footer=[(("↑", "↓"), "select"), (("Enter",), "open")],
            width=226,
        )

    def ask_restart(self) -> None:
        self.confirm(
            "Restart this game?",
            "The current game and its shots will be lost.",
            "Restart",
            MenuNavigator.restart_game,
        )

    def on_escape(self) -> None:
        MenuNavigator.resume_game()

    def on_other_key(self, key: str) -> None:
        if key == "h":
            MenuNavigator.go_to_menu("controls")()

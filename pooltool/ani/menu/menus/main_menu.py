from pooltool.ani.globals import Global
from pooltool.ani.menu._base import BaseMenu, NavSpec
from pooltool.ani.menu._registry import MenuNavigator, MenuRegistry, game_in_progress


def game_summary() -> str:
    """Short description of the game in progress, e.g. 'Nine Ball · 2 : 1'"""
    label = Global.game_label.split(" · ")[0]
    game = Global.game
    if game is None:
        return label
    scores = [str(game.score[player.name]) for player in game.players]
    if scores:
        label = f"{label} · {' : '.join(scores)}" if label else " : ".join(scores)
    return label


class MainMenu(BaseMenu):
    name: str = "main_menu"

    def build(self) -> None:
        items = []
        if game_in_progress():
            items.append(
                NavSpec(
                    "Resume",
                    MenuNavigator.resume_game,
                    keys=("Esc",),
                    sub=game_summary(),
                    focus=True,
                )
            )
        items += [
            NavSpec(
                "Play",
                MenuNavigator.go_to_menu("game_setup"),
                keys=("N",),
                focus=not game_in_progress(),
            ),
            NavSpec("Settings", MenuNavigator.go_to_menu("settings")),
            NavSpec("Quit", self.ask_quit, separator_before=True),
        ]
        self.sidebar(items, footer=[(("↑", "↓"), "select"), (("Enter",), "open")])

    def ask_quit(self) -> None:
        message = (
            "The game in progress will be lost."
            if game_in_progress()
            else "See you at the table."
        )
        self.confirm("Quit pooltool?", message, "Quit", MenuNavigator.quit_application)

    def on_escape(self) -> None:
        if game_in_progress():
            MenuNavigator.resume_game()
        else:
            self.ask_quit()

    def on_other_key(self, key: str) -> None:
        if key == "n":
            MenuRegistry.show_menu("game_setup")

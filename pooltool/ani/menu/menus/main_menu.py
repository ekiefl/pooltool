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


def _sibling(name: str):
    """Switch between the screens of the sidebar without stacking them for Back"""

    def navigate() -> None:
        MenuRegistry.show_menu(name, remember=False)

    return navigate


def main_nav(menu: BaseMenu, active: str | None = None) -> list[NavSpec]:
    """The sidebar entries of the main menu and the screens opened from it"""
    on_main = active is None
    items = []
    if game_in_progress():
        items.append(
            NavSpec(
                "Resume",
                MenuNavigator.resume_game,
                keys=("Esc",) if on_main else (),
                sub=game_summary(),
                focus=on_main,
            )
        )
    items += [
        NavSpec(
            "Play",
            MenuNavigator.go_to_menu("game_setup")
            if on_main
            else _sibling("game_setup"),
            keys=("N",),
            active=active == "game_setup",
            focus=on_main and not game_in_progress(),
        ),
        NavSpec(
            "Settings",
            MenuNavigator.go_to_menu("settings") if on_main else _sibling("settings"),
            active=active == "settings",
        ),
        NavSpec(
            "Controls",
            MenuNavigator.go_to_menu("controls"),
            keys=("H",),
        ),
        NavSpec("Quit", menu.ask_quit, separator_before=True),
    ]
    return items


class MainMenu(BaseMenu):
    name: str = "main_menu"

    def build(self) -> None:
        self.sidebar(
            main_nav(self), footer=[(("↑", "↓"), "select"), (("Enter",), "open")]
        )

    def on_escape(self) -> None:
        if game_in_progress():
            MenuNavigator.resume_game()
        else:
            self.ask_quit()

    def on_other_key(self, key: str) -> None:
        if key == "n":
            MenuRegistry.show_menu("game_setup")
        elif key == "h":
            MenuRegistry.show_menu("controls")

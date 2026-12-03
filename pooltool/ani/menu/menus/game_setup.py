from __future__ import annotations

from collections.abc import Callable

import attrs
from panda3d.core import NodePath, Texture

from pooltool.ani.constants import model_dir
from pooltool.ani.globals import Global
from pooltool.ani.menu._base import PANEL_W, BaseMenu
from pooltool.ani.menu._registry import MenuNavigator
from pooltool.ani.menu._widgets import Checkbox, Focusable, TextButton
from pooltool.ani.menu.menus.main_menu import main_nav
from pooltool.ani.ui import theme
from pooltool.config import GameplayConfig, SettingsMetadata, settings
from pooltool.game.datatypes import GameType
from pooltool.objects.table.collection import TableName, prebuilt_specs
from pooltool.utils import panda_path

CAROM_TABLES = [
    TableName.CAROM_TOURNAMENT,
    TableName.CAROM_BLACK_ASH_FLUTED,
    TableName.CAROM_ANTHRACITE_CURVED,
    TableName.CAROM_BLACK_FRAME_V_LEGS,
]

#: The tables offered for each game type, the default first. Tables that are still a
#: work in progress are not offered.
GAME_TABLES: dict[GameType, list[TableName]] = {
    GameType.EIGHTBALL: [TableName.SEVEN_FOOT_SHOWOOD],
    GameType.NINEBALL: [TableName.SEVEN_FOOT_SHOWOOD],
    GameType.SNOOKER: [TableName.SNOOKER_GENERIC],
    GameType.THREECUSHION: CAROM_TABLES,
    GameType.SUMTOTHREE: CAROM_TABLES,
}

#: Order of the game type cards
GAME_ORDER = [
    GameType.EIGHTBALL,
    GameType.NINEBALL,
    GameType.SNOOKER,
    GameType.THREECUSHION,
    GameType.SUMTOTHREE,
]

THUMBNAIL_DIR = model_dir / "menu" / "tables"

WHITE = (0.95, 0.94, 0.91, 1.0)
YELLOW = (0.95, 0.76, 0.19, 1.0)
RED = (0.78, 0.19, 0.18, 1.0)
BLACK = (0.08, 0.08, 0.08, 1.0)

# Decorative ball symbols per game: (colour, number shown on a white dot or None)
GAME_ICONS: dict[
    GameType, list[tuple[tuple[float, float, float, float], str | None]]
] = {
    GameType.EIGHTBALL: [(BLACK, "8")],
    GameType.NINEBALL: [(YELLOW, "9")],
    GameType.SNOOKER: [(RED, None), (RED, None), (BLACK, None)],
    GameType.THREECUSHION: [(WHITE, None), (YELLOW, None), (RED, None)],
    GameType.SUMTOTHREE: [(WHITE, None), (YELLOW, None), (RED, None)],
}


def tables_for(game_type: GameType) -> list[TableName]:
    return GAME_TABLES.get(game_type, [])


def table_for(game_type: GameType, current: TableName) -> TableName:
    """Keep the current table if it suits the game type, otherwise use the default"""
    tables = tables_for(game_type)
    if current in tables:
        return current
    return tables[0] if tables else current


def table_title(name: TableName) -> str:
    """Name shown on a table card, e.g. 'Black Ash Fluted' for a carom table"""
    title = str(name)
    if name in CAROM_TABLES and name != TableName.CAROM_TOURNAMENT:
        title = title.removeprefix("Carom ")
    return title


def table_detail(game_type: GameType, name: TableName) -> str:
    if tables_for(game_type) and name == tables_for(game_type)[0]:
        return "Default"
    specs = prebuilt_specs(name)
    kind = "Carom" if name in CAROM_TABLES else "Table"
    return f"{kind} · {specs.l:.2f} × {specs.w:.2f} m"


def _description(field_name: str) -> str:
    field = attrs.fields_dict(GameplayConfig)[field_name]
    return SettingsMetadata(**field.metadata).description


def _load_thumbnail(name: TableName) -> Texture | None:
    path = THUMBNAIL_DIR / f"{prebuilt_specs(name).model_descr.name}.png"
    if not path.exists():
        return None
    texture = Global.loader.loadTexture(panda_path(path))
    texture.setMinfilter(Texture.FTLinearMipmapLinear)
    return texture


class Card(Focusable):
    """A selectable card. Selected cards get a violet border and a check badge."""

    def __init__(
        self,
        parent: NodePath,
        x: float,
        y: float,
        w: float,
        h: float,
        command: Callable[[], None],
        selected: bool,
    ):
        self.command = command
        self.selected = selected
        normal = theme.VIOLET_BG if selected else theme.CARD
        hover = (0.545, 0.361, 0.965, 0.32) if selected else theme.CARD_HOVER
        self.button = theme.button(parent, x, y, w, h, command, normal, hover)
        if selected:
            theme.outline(self.button, x, y, w, h, theme.VIOLET_LIGHT, 2)
        else:
            theme.outline(self.button, x, y, w, h, theme.BORDER)
        self.focus_ring = theme.outline(
            self.button, x - 3, y - 3, w + 6, h + 6, theme.VIOLET_PALE, 1
        )
        self.focus_ring.hide()
        self.x, self.y, self.w, self.h = x, y, w, h

    def badge(self, x: float, y: float) -> None:
        if self.selected:
            theme.disc(self.button, x, y, 15, theme.VIOLET)
            theme.label(
                self.button, "✓", x, y + 3.6, 9.5, (1, 1, 1, 1), "semibold", "center"
            )

    def set_focus(self, focused: bool) -> None:
        self.focus_ring.show() if focused else self.focus_ring.hide()

    def activate(self) -> None:
        self.command()


class GameSetupMenu(BaseMenu):
    name: str = "game_setup"

    def build(self) -> None:
        assert self.root is not None
        gameplay = settings.gameplay
        game_type = gameplay.game_type
        table = table_for(game_type, gameplay.table_name)
        if table != gameplay.table_name:
            self._write(table_name=table)

        self.sidebar(main_nav(self, active=self.name))
        panel = self.panel("New Game")

        # 1 Game type
        y = 76.0
        self._step(panel, 1, "Game type", y)
        y += 14
        n = len(GAME_ORDER)
        gap = 8.0
        w = (PANEL_W - 44 - gap * (n - 1)) / n
        for i, gt in enumerate(GAME_ORDER):
            x = 22 + i * (w + gap)
            card = Card(panel, x, y, w, 58, self._select_game(gt), gt == game_type)
            icons = GAME_ICONS[gt]
            icon_w = 13 * len(icons) + 3 * (len(icons) - 1)
            ix = x + w / 2 - icon_w / 2 + 6.5
            for color, number in icons:
                theme.disc(card.button, ix, y + 20, 13, color)
                if number is not None:
                    theme.disc(card.button, ix, y + 20, 7, (1, 1, 1, 1))
                    theme.label(
                        card.button,
                        number,
                        ix,
                        y + 22.1,
                        5.5,
                        (0.1, 0.1, 0.1, 1),
                        "semibold",
                        "center",
                    )
                ix += 16
            theme.label(
                card.button,
                str(gt),
                x + w / 2,
                y + 44,
                11.5,
                theme.TEXT,
                "medium",
                "center",
            )
            card.badge(x + w - 11, y + 11)
            self.add_focusable(card)

        # 2 Table
        y += 58 + 26
        tables = tables_for(game_type)
        note = f"{len(tables)} tables for {game_type}" if len(tables) > 1 else ""
        self._step(panel, 2, "Table", y, note)
        y += 14
        gap = 10.0
        w = (PANEL_W - 44 - gap * 3) / 4
        image_h = w / 1.6
        for i, name in enumerate(tables):
            x = 22 + i * (w + gap)
            card = Card(
                panel, x, y, w, image_h + 34, self._select_table(name), name == table
            )
            texture = _load_thumbnail(name)
            image = theme.rect(
                card.button, x + 1, y + 1, w - 2, image_h - 1, (1, 1, 1, 1)
            )
            if texture is not None:
                image.setTexture(texture)
            else:
                image.setColor(0.2, 0.2, 0.25, 1)
            theme.label(
                card.button,
                table_title(name),
                x + 8,
                y + image_h + 15,
                11,
                theme.TEXT,
                "medium",
            )
            theme.label(
                card.button,
                table_detail(game_type, name),
                x + 8,
                y + image_h + 28,
                9.5,
                theme.TEXT_FAINT,
            )
            card.badge(x + w - 12, y + 12)
            self.add_focusable(card)

        # 3 Options
        y += image_h + 34 + 26
        self._step(panel, 3, "Options", y)
        y += 16
        col_w = (PANEL_W - 44 - 26) / 2
        rules = Checkbox(
            panel,
            22,
            y,
            col_w,
            "Enforce Rules",
            _description("enforce_rules"),
            gameplay.enforce_rules,
            lambda v: self._write(enforce_rules=v),
        )
        physics = Checkbox(
            panel,
            22 + col_w + 26,
            y,
            col_w,
            "3D Physics",
            _description("three_dimensional"),
            gameplay.three_dimensional,
            lambda v: self._write(three_dimensional=v),
        )
        self.add_focusable(rules)
        self.add_focusable(physics)

        # Bottom bar
        bar_y = self.bottom_bar(panel)
        back = TextButton(
            panel, 22, bar_y - 17, "Back", MenuNavigator.back, keys=("Esc",)
        )
        start = TextButton(
            panel,
            PANEL_W - 22,
            bar_y - 19,
            "Start Game",
            MenuNavigator.start_game,
            keys=("Enter",),
            style="primary",
            height=38,
            size=13.5,
            align_right=True,
        )
        summary_x = start.x - 14
        theme.label(
            panel,
            f"{game_type}",
            summary_x,
            bar_y - 3,
            11,
            theme.TEXT,
            "medium",
            "right",
        )
        theme.label(
            panel,
            f"on {table_title(table)}",
            summary_x,
            bar_y + 11,
            10.5,
            theme.TEXT_DIM,
            align="right",
        )
        self.add_focusable(back)
        self.add_focusable(start)
        self.start_index = len(self.focusables) - 1

    def _step(
        self, panel: NodePath, number: int, text: str, y: float, note: str = ""
    ) -> None:
        theme.disc(panel, 30.5, y - 4, 17, (1, 1, 1, 0.13))
        theme.label(
            panel, str(number), 30.5, y - 0.4, 10, theme.TEXT, "semibold", "center"
        )
        theme.label(panel, text, 45, y, 11.5, theme.TEXT, "semibold")
        if note:
            x = 45 + theme.text_width(text, 11.5, "semibold") + 8
            theme.label(panel, f"· {note}", x, y, 11.5, theme.TEXT_DIM)

    def _write(self, **values) -> None:
        with settings.write() as s:
            for key, value in values.items():
                setattr(s.gameplay, key, value)

    def _select_game(self, game_type: GameType) -> Callable[[], None]:
        def select() -> None:
            table = table_for(game_type, settings.gameplay.table_name)
            self._write(game_type=game_type, table_name=table)
            self.rebuild()

        return select

    def _select_table(self, name: TableName) -> Callable[[], None]:
        def select() -> None:
            self._write(table_name=name)
            self.rebuild()

        return select

    def on_enter(self) -> None:
        # Enter starts the game, unless the keyboard focus is on something else
        if self.focus_index is None:
            MenuNavigator.start_game()
        else:
            super().on_enter()

from __future__ import annotations

from collections.abc import Callable

import attrs
from panda3d.core import NodePath

from pooltool.ani.globals import Global
from pooltool.ani.menu._base import PANEL_W, BaseMenu
from pooltool.ani.menu._registry import MenuNavigator
from pooltool.ani.menu._widgets import Checkbox, Focusable, TextButton, wrap_lines
from pooltool.ani.menu.menus.main_menu import main_nav
from pooltool.ani.ui import theme
from pooltool.config import DisplayType, GraphicsConfig, SettingsMetadata, settings

#: Which graphics settings go in which group, and the column of each group
GROUPS: list[tuple[str, int, list[str]]] = [
    ("Scene", 0, ["room", "floor", "table"]),
    ("Display", 0, ["hud", "fps"]),
    (
        "Rendering",
        1,
        ["shader", "lights", "shadows", "physical_based_rendering", "debug"],
    ),
]

MIN_FPS = 5
FPS_STEP = 5


def _metadata(field: attrs.Attribute) -> SettingsMetadata:
    return SettingsMetadata(**field.metadata)


def _write_graphics(name: str, value) -> None:
    with settings.write() as s:
        setattr(s.graphics, name, value)


class Stepper(Focusable):
    """An integer with − and + buttons, its label and explanation to the right"""

    def __init__(
        self,
        parent: NodePath,
        x: float,
        y: float,
        w: float,
        text: str,
        description: str,
        value: int,
        on_change: Callable[[int], None],
    ):
        self.value = value
        self.on_change = on_change
        box_w = 70.0
        theme.outline(parent, x, y - 2, box_w, 22, (1, 1, 1, 0.28))
        self.minus = theme.button(parent, x + 1, y - 1, 21, 20, lambda: self.step(-1))
        self.plus = theme.button(
            parent, x + box_w - 22, y - 1, 21, 20, lambda: self.step(1)
        )
        theme.label(
            self.minus, "−", x + 11.5, y + 13, 12, theme.TEXT_DIM, align="center"
        )
        theme.label(
            self.plus, "+", x + box_w - 11.5, y + 13, 12, theme.TEXT_DIM, align="center"
        )
        theme.rect(parent, x + 22, y - 1, 1, 20, (1, 1, 1, 0.2))
        theme.rect(parent, x + box_w - 23, y - 1, 1, 20, (1, 1, 1, 0.2))
        self.value_node = theme.label(
            parent,
            str(value),
            x + box_w / 2,
            y + 12.5,
            11.5,
            theme.TEXT,
            "medium",
            "center",
        )
        theme.label(parent, text, x + box_w + 10, y + 13, 12, theme.TEXT, "medium")
        lines = wrap_lines(description, w - box_w - 10, 10.5)
        for i, line in enumerate(lines):
            theme.label(
                parent, line, x + box_w + 10, y + 28 + 14 * i, 10.5, theme.TEXT_DIM
            )
        self.height = 20 + 14 * len(lines)
        self.focus_ring = theme.outline(
            parent, x - 3, y - 5, box_w + 6, 28, theme.VIOLET_PALE
        )
        self.focus_ring.hide()

    def step(self, direction: int) -> None:
        self.value = max(MIN_FPS, self.value + direction * FPS_STEP)
        self.value_node.node().setText(str(self.value))  # type: ignore[attr-defined]
        self.on_change(self.value)

    def set_focus(self, focused: bool) -> None:
        self.focus_ring.show() if focused else self.focus_ring.hide()

    def activate(self) -> None:
        self.step(1)


class SettingsMenu(BaseMenu):
    name: str = "settings"

    def build(self) -> None:
        self.sidebar(main_nav(self, active=self.name))
        panel = self.panel("Settings", "Saved automatically")

        fields = {
            field.name: field
            for field in attrs.fields(GraphicsConfig)
            if _metadata(field).display_type != DisplayType.NONE
        }
        placed = {name for _, _, names in GROUPS for name in names}
        groups = list(GROUPS)
        if other := [name for name in fields if name not in placed]:
            groups.append(("Other", 1, other))

        col_w = (PANEL_W - 44 - 28) / 2
        column_y = [62.0, 62.0]
        for title, column, names in groups:
            names = [name for name in names if name in fields]
            if not names:
                continue
            x = 22 + column * (col_w + 28)
            y = column_y[column]
            theme.label(panel, title, x, y + 12, 11.5, theme.TEXT, "semibold")
            theme.rect(panel, x, y + 19, col_w, 1, theme.LINE)
            y += 32
            for name in names:
                y += self._add_row(panel, fields[name], x, y, col_w) + 14
            column_y[column] = y + 10

        bar_y = self.bottom_bar(panel)
        back = TextButton(
            panel, 22, bar_y - 17, "Back", MenuNavigator.back, keys=("Esc",)
        )
        restore = TextButton(
            panel,
            PANEL_W - 22,
            bar_y - 17,
            "Restore defaults",
            self.ask_restore,
            align_right=True,
        )
        self.add_focusable(back)
        self.add_focusable(restore)

    def _add_row(
        self, panel: NodePath, field: attrs.Attribute, x: float, y: float, w: float
    ) -> float:
        metadata = _metadata(field)
        value = getattr(settings.graphics, field.name)

        if metadata.display_type == DisplayType.CHECKBOX:
            item = Checkbox(
                panel,
                x,
                y,
                w,
                metadata.display_name,
                metadata.description,
                bool(value),
                lambda v, name=field.name: _write_graphics(name, v),
            )
        elif metadata.display_type == DisplayType.INTEGER and field.name == "fps":
            item = Stepper(
                panel,
                x,
                y,
                w,
                metadata.display_name,
                metadata.description,
                int(value),
                self._set_fps,
            )
        else:
            # Not offered in the menu (yet); show the value read-only
            theme.label(panel, f"{metadata.display_name}: {value}", x, y + 13, 12)
            return 20

        self.add_focusable(item)
        return item.height

    @staticmethod
    def _set_fps(value: int) -> None:
        _write_graphics("fps", value)
        Global.clock.setFrameRate(value)

    def ask_restore(self) -> None:
        self.confirm(
            "Restore default settings?",
            "All graphics settings go back to how pooltool ships them.",
            "Restore",
            self.restore_defaults,
        )

    def restore_defaults(self) -> None:
        with settings.write() as s:
            s.graphics = GraphicsConfig()
        Global.clock.setFrameRate(settings.graphics.fps)
        self.rebuild()

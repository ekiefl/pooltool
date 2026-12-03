"""Interactive building blocks of the menus, laid out in layout pixels"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from direct.gui.DirectGui import DirectButton
from panda3d.core import NodePath

from pooltool.ani.ui import theme


class Focusable:
    """Something the keyboard can move to and activate with Enter"""

    def set_focus(self, focused: bool) -> None:
        raise NotImplementedError

    def activate(self) -> None:
        raise NotImplementedError


class NavItem(Focusable):
    """An entry of the sidebar: a full-width row with a label and optional key hints"""

    HEIGHT = 40.0
    HEIGHT_WITH_SUB = 48.0

    def __init__(
        self,
        parent: NodePath,
        x: float,
        y: float,
        w: float,
        text: str,
        command: Callable[[], None],
        keys: Sequence[str] = (),
        sub: str | None = None,
        active: bool = False,
    ):
        self.command = command
        self.active = active
        self.height = self.HEIGHT_WITH_SUB if sub else self.HEIGHT

        self.button: DirectButton = theme.button(parent, x, y, w, self.height, command)
        self.accent = theme.rect(self.button, x, y, 3, self.height, theme.VIOLET_LIGHT)

        if sub:
            theme.label(self.button, text, x + 20, y + 21, 13.5, theme.TEXT, "medium")
            theme.label(self.button, sub, x + 20, y + 37, 10.5, theme.VIOLET_PALE)
        else:
            theme.label(
                self.button,
                text,
                x + 20,
                theme.baseline(y + self.height / 2, 13.5),
                13.5,
                theme.TEXT,
                "medium",
            )

        if keys:
            hint = theme.text_width(keys[0], 10, "semibold") + 10
            hint = max(hint, 19)
            theme.keys_row(
                self.button, keys, x + w - 16 - hint, y + self.height / 2 - 9.5
            )

        self.set_focus(False)

    def set_focus(self, focused: bool) -> None:
        if focused or self.active:
            theme.set_button_colors(
                self.button, theme.VIOLET_BG, (0.545, 0.361, 0.965, 0.34)
            )
            self.accent.show()
        else:
            theme.set_button_colors(self.button, theme.CLEAR, theme.HOVER)
            self.accent.hide()

    def activate(self) -> None:
        self.command()


class TextButton(Focusable):
    """A rectangular button with a label and an optional key hint

    ``style`` is ``"primary"`` (violet), ``"ghost"`` (outlined) or ``"ghost-light"``.
    """

    def __init__(
        self,
        parent: NodePath,
        x: float,
        y: float,
        text: str,
        command: Callable[[], None],
        keys: Sequence[str] = (),
        style: str = "ghost",
        height: float = 34.0,
        size: float = 12.0,
        align_right: bool = False,
    ):
        self.command = command
        self.style = style
        weight = "semibold" if style == "primary" else "medium"
        key_width = sum(theme.text_width(k, 10, "semibold") + 10 for k in keys)
        key_width = max(key_width, 19.0 * len(keys))
        text_w = theme.text_width(text, size, weight)
        pad = 16 if style == "primary" else 13
        gap = 9 if keys else 0
        width = pad * 2 + text_w + gap + key_width + 3 * max(0, len(keys) - 1)
        if align_right:
            x -= width
        self.x, self.y, self.width, self.height = x, y, width, height

        if style == "primary":
            normal, hover = theme.VIOLET_STRONG, (0.56, 0.4, 1.0, 1.0)
        else:
            normal, hover = theme.CLEAR, theme.HOVER
        self._normal, self._hover = normal, hover
        self.button = theme.button(parent, x, y, width, height, command, normal, hover)
        if style != "primary":
            self.border = theme.outline(
                self.button, x, y, width, height, (1, 1, 1, 0.24)
            )
        else:
            self.border = theme.outline(
                self.button, x, y, width, height, theme.VIOLET_PALE
            )
            self.border.hide()

        cursor = x + pad
        if style == "primary":
            theme.label(
                self.button,
                text,
                cursor,
                theme.baseline(y + height / 2, size),
                size,
                (1, 1, 1, 1),
                weight,
            )
            cursor += text_w + gap
            if keys:
                theme.keys_row(self.button, keys, cursor, y + height / 2 - 9.5)
        else:
            if keys:
                cursor += theme.keys_row(
                    self.button, keys, cursor, y + height / 2 - 9.5
                )
                cursor += gap
            theme.label(
                self.button,
                text,
                cursor,
                theme.baseline(y + height / 2, size),
                size,
                theme.TEXT,
                weight,
            )

    def set_focus(self, focused: bool) -> None:
        if self.style == "primary":
            self.border.show() if focused else self.border.hide()
        else:
            normal = theme.VIOLET_BG if focused else self._normal
            theme.set_button_colors(self.button, normal, self._hover)

    def activate(self) -> None:
        self.command()


class Checkbox(Focusable):
    """A real check box with its label and a visible explanation underneath"""

    def __init__(
        self,
        parent: NodePath,
        x: float,
        y: float,
        w: float,
        text: str,
        description: str,
        checked: bool,
        on_change: Callable[[bool], None],
    ):
        self.checked = checked
        self.on_change = on_change
        desc_lines = _wrap_lines(description, w - 26, 10.5)
        self.height = 20 + 14 * len(desc_lines) if description else 22

        self.button = theme.button(
            parent, x - 4, y - 4, w + 8, self.height + 6, self.toggle
        )
        self.box_x, self.box_y = x, y + 1
        self.box_frame = theme.outline(
            self.button, x, y + 1, 15, 15, (0.7, 0.7, 0.76, 1), 1.5
        )
        self.box_fill = theme.rect(self.button, x, y + 1, 15, 15, theme.VIOLET)
        self.tick = theme.label(
            self.button, "✓", x + 7.5, y + 13, 11, (1, 1, 1, 1), "semibold", "center"
        )
        theme.label(self.button, text, x + 24, y + 13, 12, theme.TEXT, "medium")
        for i, line in enumerate(desc_lines):
            theme.label(
                self.button, line, x + 24, y + 28 + 14 * i, 10.5, theme.TEXT_DIM
            )
        self._render()

    def _render(self) -> None:
        if self.checked:
            self.box_fill.show()
            self.tick.show()
            self.box_frame.hide()
        else:
            self.box_fill.hide()
            self.tick.hide()
            self.box_frame.show()

    def toggle(self) -> None:
        self.checked = not self.checked
        self._render()
        self.on_change(self.checked)

    def set_focus(self, focused: bool) -> None:
        theme.set_button_colors(
            self.button, theme.VIOLET_BG if focused else theme.CLEAR, theme.HOVER
        )

    def activate(self) -> None:
        self.toggle()


def _wrap_lines(
    text: str, width: float, size: float, weight: str = "regular"
) -> list[str]:
    """Split text into lines no wider than `width` layout pixels"""
    if not text:
        return []
    lines: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and theme.text_width(trial, size, weight) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


wrap_lines = _wrap_lines


class ConfirmDialog:
    """A small modal question with Cancel and a confirming button"""

    def __init__(
        self,
        title: str,
        message: str,
        confirm_text: str,
        on_confirm: Callable[[], None],
        on_close: Callable[[], None],
    ):
        self.on_confirm = on_confirm
        self.on_close = on_close

        self.root = theme.layout_root("confirm_dialog", sort=30)
        theme.blocker(self.root, (0, 0, 0, 0.5))

        w, h = 380.0, 148.0
        x, y = (theme.WIDTH - w) / 2, (theme.HEIGHT - h) / 2 - 10
        theme.rect(self.root, x, y, w, h, theme.DIALOG)
        theme.outline(self.root, x, y, w, h, theme.BORDER)
        theme.label(self.root, title, x + 22, y + 34, 15, theme.TEXT, "semibold")
        for i, line in enumerate(_wrap_lines(message, w - 44, 11.5)):
            theme.label(self.root, line, x + 22, y + 58 + 16 * i, 11.5, theme.TEXT_DIM)

        self.confirm = TextButton(
            self.root,
            x + w - 20,
            y + h - 52,
            confirm_text,
            self._confirm,
            keys=("Enter",),
            style="primary",
            align_right=True,
        )
        self.cancel = TextButton(
            self.root,
            self.confirm.x - 10,
            y + h - 50,
            "Cancel",
            self.close,
            keys=("Esc",),
            align_right=True,
        )

    def _confirm(self) -> None:
        self.destroy()
        self.on_close()
        self.on_confirm()

    def close(self) -> None:
        self.destroy()
        self.on_close()

    def on_key(self, key: str) -> None:
        if key == "escape":
            self.close()
        elif key == "enter":
            self._confirm()

    def destroy(self) -> None:
        if not self.root.isEmpty():
            self.root.removeNode()

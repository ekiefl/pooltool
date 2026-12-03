"""Look and building blocks shared by the menus and the in-game overlays.

Everything is laid out on a fixed grid of 880 x 550 "layout pixels" that spans the
whole window (pooltool keeps the window at an aspect ratio of 1.6). A node returned by
:func:`layout_root` is scaled so that its children can be placed in those pixels, with
x growing to the right and y growing *downwards* (so a node at layout pixel ``(x, y)``
sits at ``(x, 0, -y)``).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import cache

from direct.gui.DirectGui import DGG, DirectButton, DirectFrame
from panda3d.core import (
    CardMaker,
    NodePath,
    PNMImage,
    TextFont,
    TextNode,
    Texture,
    TransparencyAttrib,
)

from pooltool.ani.fonts import load_font
from pooltool.ani.globals import Global

Color = tuple[float, float, float, float]

#: Size of the layout grid, in layout pixels.
WIDTH = 880.0
HEIGHT = 550.0
#: One layout pixel in aspect2d units (aspect2d spans -1.6..1.6 by -1..1).
UNIT = 3.2 / WIDTH

# Colours. Selection and focus are violet; meaning never relies on red against green.
TEXT: Color = (0.93, 0.93, 0.95, 1.0)
TEXT_DIM: Color = (0.64, 0.64, 0.71, 1.0)
TEXT_FAINT: Color = (0.55, 0.55, 0.62, 1.0)
VIOLET: Color = (0.545, 0.361, 0.965, 1.0)
VIOLET_STRONG: Color = (0.486, 0.302, 1.0, 1.0)
VIOLET_LIGHT: Color = (0.655, 0.545, 0.98, 1.0)
VIOLET_PALE: Color = (0.77, 0.71, 0.99, 1.0)
VIOLET_BG: Color = (0.545, 0.361, 0.965, 0.26)
SIDEBAR: Color = (0.05, 0.05, 0.075, 0.9)
PANEL: Color = (0.066, 0.066, 0.094, 0.88)
DIALOG: Color = (0.09, 0.09, 0.12, 0.98)
LINE: Color = (1.0, 1.0, 1.0, 0.09)
HOVER: Color = (1.0, 1.0, 1.0, 0.08)
PRESS: Color = (1.0, 1.0, 1.0, 0.14)
CARD: Color = (1.0, 1.0, 1.0, 0.045)
CARD_HOVER: Color = (1.0, 1.0, 1.0, 0.09)
BORDER: Color = (1.0, 1.0, 1.0, 0.14)
BORDER_STRONG: Color = (1.0, 1.0, 1.0, 0.3)
CLEAR: Color = (0.0, 0.0, 0.0, 0.0)

FONTS = {
    "regular": "Inter-Regular",
    "medium": "Inter-Medium",
    "semibold": "Inter-SemiBold",
}


@cache
def font(weight: str = "regular") -> TextFont:
    """The UI font (Inter, SIL Open Font License) in one of three weights"""
    loaded = load_font(FONTS[weight])
    loaded.setPixelsPerUnit(64)
    return loaded


def layout_root(name: str, sort: int = 0) -> NodePath:
    """A node on aspect2d whose children are placed in layout pixels"""
    root = Global.aspect2d.attachNewNode(name)
    root.setPos(-1.6, 0, 1.0)
    root.setScale(UNIT)
    root.setTransparency(TransparencyAttrib.MAlpha)
    root.setBin("gui-popup", 10 + sort)
    root.setDepthTest(False)
    root.setDepthWrite(False)
    return root


def rect(
    parent: NodePath, x: float, y: float, w: float, h: float, color: Color
) -> NodePath:
    """A filled rectangle with its top left corner at (x, y)"""
    cm = CardMaker("rect")
    cm.setFrame(x, x + w, -(y + h), -y)
    node = parent.attachNewNode(cm.generate())
    node.setColor(*color)
    node.setTransparency(TransparencyAttrib.MAlpha)
    return node


def outline(
    parent: NodePath,
    x: float,
    y: float,
    w: float,
    h: float,
    color: Color,
    width: float = 1.0,
) -> NodePath:
    """The border of a rectangle, drawn inside (x, y, w, h)"""
    node = parent.attachNewNode("outline")
    rect(node, x, y, w, width, color)
    rect(node, x, y + h - width, w, width, color)
    rect(node, x, y + width, width, h - 2 * width, color)
    rect(node, x + w - width, y + width, width, h - 2 * width, color)
    return node


def label(
    parent: NodePath,
    text: str,
    x: float,
    y: float,
    size: float = 12.0,
    color: Color = TEXT,
    weight: str = "regular",
    align: str = "left",
    wrap: float | None = None,
) -> NodePath:
    """Text whose first baseline is at layout pixel (x, y)

    Args:
        wrap: Maximum line width in layout pixels. None means no wrapping.
    """
    node = TextNode("label")
    node.setFont(font(weight))
    node.setText(text)
    node.setTextColor(*color)
    node.setAlign(
        {"left": TextNode.ALeft, "center": TextNode.ACenter, "right": TextNode.ARight}[
            align
        ]
    )
    if wrap is not None:
        node.setWordwrap(wrap / size)
    path = parent.attachNewNode(node)
    path.setScale(size)
    path.setPos(x, 0, -y)
    return path


def text_width(text: str, size: float = 12.0, weight: str = "regular") -> float:
    """Width of a single line of text, in layout pixels"""
    node = TextNode("measure")
    node.setFont(font(weight))
    return node.calcWidth(text) * size


def baseline(y_center: float, size: float) -> float:
    """Baseline that vertically centres a line of text of `size` on `y_center`"""
    return y_center + 0.36 * size


def keycap(
    parent: NodePath,
    text: str,
    x: float,
    y: float,
    height: float = 19.0,
    size: float = 10.0,
    highlight: bool = False,
    on_light: bool = False,
) -> float:
    """Draw a key cap with its top left corner at (x, y). Returns its width."""
    width = max(height, text_width(text, size, "semibold") + 10)
    if on_light:
        fill, border, ink = (1, 1, 1, 1), (0.62, 0.62, 0.66, 1), (0.16, 0.16, 0.2, 1)
    elif highlight:
        fill, border, ink = (0.545, 0.361, 0.965, 0.3), VIOLET_PALE, TEXT
    else:
        fill, border, ink = (1, 1, 1, 0.07), (1, 1, 1, 0.4), TEXT
    rect(parent, x, y, width, height, fill)
    outline(parent, x, y, width, height, border)
    rect(parent, x + 1, y + height - 2, width - 2, 1, border)  # thicker bottom edge
    label(
        parent,
        text,
        x + width / 2,
        baseline(y + height / 2 - 0.5, size),
        size,
        ink,
        "semibold",
        "center",
    )
    return width


def mouse_icon(parent: NodePath, x: float, y: float, color: Color = TEXT_DIM) -> float:
    """A small mouse symbol with its top left corner at (x, y). Returns its width."""
    outline(parent, x, y, 10, 14, color, 1.2)
    rect(parent, x + 4.4, y + 2.5, 1.2, 3.5, color)
    return 10.0


@cache
def disc_texture() -> Texture:
    """A white, antialiased disc, for drawing balls and dots"""
    size = 64
    image = PNMImage(size, size, 4)
    image.fill(1, 1, 1)
    image.alphaFill(0)
    radius = size / 2 - 1
    for i in range(size):
        for j in range(size):
            d = ((i + 0.5 - size / 2) ** 2 + (j + 0.5 - size / 2) ** 2) ** 0.5
            image.setAlpha(i, j, max(0.0, min(1.0, radius - d + 0.5)))
    texture = Texture("disc")
    texture.load(image)
    texture.setMinfilter(Texture.FTLinearMipmapLinear)
    return texture


def disc(
    parent: NodePath, cx: float, cy: float, diameter: float, color: Color
) -> NodePath:
    """A filled circle centred on (cx, cy)"""
    node = rect(parent, cx - diameter / 2, cy - diameter / 2, diameter, diameter, color)
    node.setTexture(disc_texture())
    return node


def button(
    parent: NodePath,
    x: float,
    y: float,
    w: float,
    h: float,
    command: Callable[[], None] | None,
    normal: Color = CLEAR,
    hover: Color = HOVER,
    press: Color = PRESS,
) -> DirectButton:
    """An invisible-by-default clickable area. Draw its content as children."""
    widget = DirectButton(
        parent=parent,
        relief=DGG.FLAT,
        frameSize=(x, x + w, -(y + h), -y),
        frameColor=(normal, press, hover, normal),
        command=command,
        pressEffect=0,
        rolloverSound=None,
        clickSound=None,
    )
    widget.setTransparency(TransparencyAttrib.MAlpha)
    return widget


def set_button_colors(
    widget: DirectButton, normal: Color, hover: Color, press: Color = PRESS
) -> None:
    widget["frameColor"] = (normal, press, hover, normal)


def blocker(parent: NodePath, color: Color = CLEAR) -> DirectFrame:
    """A full-window frame that swallows clicks to whatever lies beneath it"""
    frame = DirectFrame(
        parent=parent,
        frameSize=(0, WIDTH, -HEIGHT, 0),
        frameColor=color,
        state=DGG.NORMAL,
    )
    frame.setTransparency(TransparencyAttrib.MAlpha)
    return frame


def keys_row(
    parent: NodePath,
    keys: Sequence[str],
    x: float,
    y: float,
    height: float = 19.0,
    size: float = 10.0,
    highlight: bool = False,
    gap: float = 3.0,
) -> float:
    """Key caps and mouse symbols in a row. Returns the total width.

    ``"mouse"`` draws the mouse symbol, ``"+"`` a small plus sign, anything else a cap.
    """
    cursor = x
    for key in keys:
        if key == "mouse":
            cursor += mouse_icon(parent, cursor + 1, y + (height - 14) / 2) + gap + 1
        elif key == "+":
            label(parent, "+", cursor, baseline(y + height / 2, 9), 9, TEXT_FAINT)
            cursor += 7 + gap / 2
        else:
            cursor += keycap(parent, key, cursor, y, height, size, highlight) + gap
    return cursor - x - gap

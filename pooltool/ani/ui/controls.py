"""The list of controls, shown in game (key H) and as the Controls page of the menu

Keys are written as tuples of tokens: ``"mouse"`` is drawn as a mouse symbol, ``"+"``
as a small plus, anything else as a key cap. "Key + mouse" means: hold the key and move
the mouse.
"""

from __future__ import annotations

import attrs
from panda3d.core import NodePath

from pooltool.ani.ui import theme


@attrs.define(frozen=True)
class Control:
    keys: tuple[str, ...]
    text: str


@attrs.define(frozen=True)
class ControlGroup:
    title: str
    controls: tuple[Control, ...]


def _c(keys: str, text: str) -> Control:
    return Control(tuple(keys.split()), text)


GENERAL = ControlGroup(
    "General",
    (
        _c("H", "Show / hide controls"),
        _c("Esc", "Pause menu"),
    ),
)

CAMERA = ControlGroup(
    "Camera",
    (
        _c("mouse", "Rotate"),
        _c("V + mouse", "Pan"),
        _c("LMB + mouse", "Zoom"),
        _c("1", "Save camera (release on a slot)"),
        _c("2", "Load camera (release on a slot)"),
    ),
)

AIMING = ControlGroup(
    "Aiming",
    (
        _c("A", "Enter aim mode"),
        _c("E + mouse", "Apply english"),
        _c("B + mouse", "Elevate cue"),
        _c("X + mouse", "Adjust power"),
        _c("F + mouse", "Precise aiming"),
        _c("T + mouse", "Raise head"),
        _c("J K", "Turn cue 2° (with F: 0.1°)"),
        _c("V", "Leave aiming, free view"),
        _c("Space", "Shoot now"),
        _c("S + mouse", "Stroke (mouse back, then forward)"),
    ),
)

AFTER_SHOT = ControlGroup(
    "After the shot",
    (
        _c("A", "Take next shot"),
        _c("Z", "Undo shot"),
        _c("R", "Replay"),
        _c("Space", "Pause / play"),
        _c("← →", "Rewind / forward (paused)"),
        _c("↓ ↑", "Slower / faster"),
        _c("P N", "Previous / next shot"),
    ),
)

SITUATIONAL = ControlGroup(
    "Situational",
    (
        _c("C", "Call shot: ball, then pocket"),
        _c("G", "Move ball (ball in hand)"),
        _c("Q", "Cue a different ball"),
    ),
)

COLUMNS: tuple[tuple[ControlGroup, ...], ...] = (
    (GENERAL, CAMERA, SITUATIONAL),
    (AIMING,),
    (AFTER_SHOT,),
)

#: For each mode: what it is called, the group it highlights, and the keys that are
#: most useful in it right now.
NOW: dict[str, tuple[str, ControlGroup, tuple[Control, ...]]] = {
    "aim": (
        "Aiming",
        AIMING,
        (
            _c("E mouse", "English"),
            _c("B mouse", "Elevate cue"),
            _c("X mouse", "Power"),
            _c("F mouse", "Precise aim"),
            _c("S mouse", "Stroke"),
            _c("Space", "Shoot"),
            _c("V", "Free view"),
        ),
    ),
    "view": (
        "Free view",
        CAMERA,
        (
            _c("mouse", "Rotate"),
            _c("V mouse", "Pan"),
            _c("LMB mouse", "Zoom"),
            _c("A", "Aim"),
            _c("Space", "Shoot"),
            _c("1", "Save camera"),
            _c("2", "Load camera"),
        ),
    ),
    "shot": (
        "Watching the shot",
        AFTER_SHOT,
        (
            _c("Space", "Pause / play"),
            _c("← →", "Rewind / forward"),
            _c("↓ ↑", "Slower / faster"),
            _c("R", "Replay"),
            _c("Z", "Undo"),
            _c("A", "Next shot"),
        ),
    ),
    "calculate": (
        "Calculating the shot",
        CAMERA,
        (
            _c("mouse", "Rotate"),
            _c("V mouse", "Pan"),
            _c("LMB mouse", "Zoom"),
        ),
    ),
}
for _mode, _title, _hint in (
    ("ball_in_hand", "Ball in hand", "Move the mouse, click to place the ball"),
    ("call_shot", "Calling the shot", "Click the ball, then the pocket"),
    ("pick_ball", "Picking a ball", "Click the ball to cue"),
):
    NOW[_mode] = (_title, SITUATIONAL, (Control(("mouse",), _hint),))


def draw_controls(
    root: NodePath, mode: str | None, closing_keys: tuple[str, str]
) -> None:
    """Draw the controls over the whole window

    Args:
        root: A layout root (see :func:`pooltool.ani.ui.theme.layout_root`).
        mode: The current mode. Its keys are shown first and its group is highlighted.
        closing_keys: The key and the word shown top right, e.g. ``("H", "close")``.
    """
    theme.rect(root, 0, 0, theme.WIDTH, theme.HEIGHT, (0.035, 0.035, 0.055, 0.86))

    now = NOW.get(mode) if mode is not None else None

    left, right = 26.0, theme.WIDTH - 26.0
    theme.label(root, "Controls", left, 34, 16, theme.TEXT, "semibold")
    if now is not None:
        chip = f"Now: {now[0]}"
        x = left + theme.text_width("Controls", 16, "semibold") + 12
        w = theme.text_width(chip, 11, "semibold") + 18
        theme.rect(root, x, 19, w, 20, (0.545, 0.361, 0.965, 0.38))
        theme.outline(root, x, 19, w, 20, theme.VIOLET_LIGHT)
        theme.label(root, chip, x + 9, 33, 11, theme.TEXT, "semibold")

    key, word = closing_keys
    word_w = theme.text_width(word, 11)
    theme.label(root, word, right, 33, 11, theme.TEXT_DIM, align="right")
    theme.keys_row(root, (key,), right - word_w - 6 - _cap_width(key), 19)

    top = 60.0
    if now is not None:
        top = _draw_now(root, now[2], left, 54, right - left) + 16

    highlighted = now[1] if now is not None else None
    col_gap = 16.0
    col_w = (right - left - 2 * col_gap) / 3
    for i, column in enumerate(COLUMNS):
        x = left + i * (col_w + col_gap)
        y = top
        for group in column:
            y = _draw_group(root, group, x, y, col_w, group is highlighted) + 12

    theme.label(
        root,
        "Key + mouse: hold the key and move the mouse.",
        left,
        theme.HEIGHT - 14,
        10,
        theme.TEXT_FAINT,
    )


def _cap_width(key: str) -> float:
    return max(19.0, theme.text_width(key, 10, "semibold") + 10)


def _draw_now(
    root: NodePath, controls: tuple[Control, ...], x: float, y: float, w: float
) -> float:
    """The strip with the keys of the current mode. Returns its bottom."""
    height = 62.0
    theme.rect(root, x, y, w, height, (0.545, 0.361, 0.965, 0.14))
    theme.outline(root, x, y, w, height, (0.655, 0.545, 0.98, 0.55))
    theme.label(
        root,
        "Keys you can use right now",
        x + 12,
        y + 18,
        10.5,
        theme.VIOLET_PALE,
        "semibold",
    )
    cursor = x + 12
    row_y = y + 29
    for control in controls:
        keys = tuple(k for k in control.keys)
        width = theme.keys_row(root, keys, cursor, row_y, 21, 11, highlight=True, gap=4)
        cursor += width + 6
        theme.label(
            root, control.text, cursor, theme.baseline(row_y + 10.5, 11.5), 11.5
        )
        cursor += theme.text_width(control.text, 11.5) + 18
    return y + height


def _draw_group(
    root: NodePath, group: ControlGroup, x: float, y: float, w: float, highlighted: bool
) -> float:
    """One titled group of controls. Returns its bottom."""
    row_h = 21.0
    height = 22 + row_h * len(group.controls)
    if highlighted:
        theme.rect(root, x - 5, y - 4, w + 10, height + 8, (0.545, 0.361, 0.965, 0.1))
        theme.outline(
            root, x - 5, y - 4, w + 10, height + 8, (0.655, 0.545, 0.98, 0.45)
        )
    title_color = theme.VIOLET_PALE if highlighted else theme.TEXT
    line_color = (0.655, 0.545, 0.98, 0.6) if highlighted else theme.LINE
    theme.label(root, group.title, x, y + 12, 11.5, title_color, "semibold")
    theme.rect(root, x, y + 17, w, 1, line_color)
    row_y = y + 22
    for control in group.controls:
        theme.keys_row(root, control.keys, x, row_y + 1, highlight=highlighted)
        theme.label(
            root,
            control.text,
            x + 76,
            theme.baseline(row_y + 10.5, 11),
            11,
            (0.9, 0.9, 0.93, 1),
        )
        row_y += row_h
    return y + height

import pytest

from pooltool.ruleset.datatypes import BallInHandOptions, ShotConstraints

BALLS = {"cue": None, "1": None, "2": None}


def _constraints(cueable: list[str] | None) -> ShotConstraints:
    return ShotConstraints(
        ball_in_hand=BallInHandOptions.NONE,
        movable=None,
        cueable=cueable,
        hittable=(),
        call_shot=False,
    )


def test_restricted_rules_dictate_the_cue_ball():
    assert _constraints(["2"]).cueball(BALLS, "1") == "2"


def test_unrestricted_rules_keep_the_current_cue_ball():
    assert _constraints(None).cueball(BALLS, "1") == "1"


@pytest.mark.parametrize(
    "balls, expected",
    [
        (BALLS, "cue"),
        ({"red": None, "white": None, "yellow": None}, "white"),
        ({"a": None, "b": None}, "a"),
    ],
)
def test_unrestricted_rules_fall_back_to_the_conventional_cue_ball(
    balls: dict[str, None], expected: str
):
    assert _constraints(None).cueball(balls, "missing") == expected

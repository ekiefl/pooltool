import attrs
import pytest

from pooltool.evolution.engine import SimulationEngine
from pooltool.physics.dimensionality import Dim
from pooltool.physics.resolve.resolver import default_resolver, default_resolver_2d


def test_default_engine_is_3d():
    engine = SimulationEngine()
    assert engine.is_3d is True
    assert engine.detector.is_3d is True


def test_2d_engine_defaults_to_2d_resolver():
    engine = SimulationEngine(is_3d=False)
    assert engine.resolver.ball_ball.dim == Dim.TWO
    assert engine.detector.is_3d is False


def test_3d_engine_with_all_2d_strategies_raises():
    with pytest.raises(ValueError, match="incompatible with is_3d=True"):
        SimulationEngine(resolver=default_resolver_2d())


def test_2d_engine_with_all_3d_strategies_raises():
    with pytest.raises(ValueError, match="incompatible with is_3d=False"):
        SimulationEngine(is_3d=False, resolver=default_resolver())


def test_validation_error_identifies_offending_strategy():
    with pytest.raises(ValueError, match=r"Resolver\."):
        SimulationEngine(resolver=default_resolver_2d())


def test_strategy_missing_dim_raises():
    @attrs.define
    class DummyBallBall:
        pass

    resolver = SimulationEngine().resolver
    resolver.ball_ball = DummyBallBall()  # type: ignore

    with pytest.raises(AttributeError, match="missing required 'dim'"):
        SimulationEngine(resolver=resolver)


def test_3d_engine_rejects_one_dim_two_strategy(engine: SimulationEngine):
    """Reverting one strategy to Dim.TWO causes validation to raise, naming it."""
    engine.resolver.ball_ball.dim = Dim.TWO

    with pytest.raises(ValueError, match=r"ball_ball.*incompatible with is_3d=True"):
        SimulationEngine(resolver=engine.resolver, is_3d=True)


def test_dim_both_strategy_accepted_in_2d():
    resolver = default_resolver_2d()
    resolver.ball_ball.dim = Dim.BOTH
    SimulationEngine(resolver=resolver, is_3d=False)


def test_dim_both_strategy_accepted_in_3d(engine: SimulationEngine):
    engine.resolver.ball_ball.dim = Dim.BOTH
    SimulationEngine(resolver=engine.resolver, is_3d=True)


@pytest.mark.parametrize("field", ["ball_table", "ball_off_table"])
def test_airborne_only_strategies_exempt_from_dim_validation(field: str):
    """Strategies for events that only airborne balls produce don't carry a `dim`
    attribute. The validator skips these fields in either mode via SKIP_DIMENSION."""
    assert not hasattr(getattr(default_resolver(), field), "dim")

    SimulationEngine(resolver=default_resolver())
    SimulationEngine(resolver=default_resolver_2d(), is_3d=False)


def test_detector_is_not_constructor_passable():
    """``detector`` is init=False on SimulationEngine."""
    with pytest.raises(TypeError):
        SimulationEngine(detector="anything")  # type: ignore[call-arg]

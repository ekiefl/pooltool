import pytest
from _helpers import make_engine

from pooltool.evolution.engine import SimulationEngine


@pytest.fixture
def engine() -> SimulationEngine:
    """The engine every simulation in the test suite runs on.

    Three-dimensional with the default 3D resolver, so the whole suite exercises the 3D
    code path. Tests about a particular dimensionality build their own engine.
    """
    return make_engine()

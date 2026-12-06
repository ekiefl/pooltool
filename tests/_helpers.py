"""Shared test helpers.

Plain functions (no pytest fixtures) that test modules import directly. Made
discoverable via ``pythonpath = ["tests"]`` in ``pyproject.toml``.
"""

from __future__ import annotations

from pooltool.evolution.engine import SimulationEngine
from pooltool.physics.resolve.resolver import default_resolver_3d


def make_engine() -> SimulationEngine:
    """The engine the test suite simulates with: three-dimensional, default 3D resolver.

    Tests take it through the ``engine`` fixture in ``tests/conftest.py``. This
    function exists for session-scoped fixtures, which cannot depend on a
    function-scoped one.
    """
    return SimulationEngine(is_3d=True, resolver=default_resolver_3d())

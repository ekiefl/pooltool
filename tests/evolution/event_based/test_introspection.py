import tempfile
from collections.abc import Callable
from pathlib import Path

import pytest

from pooltool.events import EventType, filter_type
from pooltool.evolution.engine import SimulationEngine
from pooltool.evolution.event_based.introspection import (
    SimulationSnapshotSequence,
    simulate_with_snapshots,
)
from pooltool.evolution.event_based.simulate import simulate
from pooltool.system.datatypes import System


def _flat_shot() -> System:
    return System.example()


def _jump_shot() -> System:
    system = System.example()
    system.cue.set_state(V0=3, theta=40)
    return system


def _off_table_shot() -> System:
    system = System.example()
    system.cue.set_state(V0=7, phi=60, theta=45)
    return system


@pytest.fixture(params=[_flat_shot, _jump_shot, _off_table_shot])
def system(request: pytest.FixtureRequest) -> System:
    shot_factory: Callable[[], System] = request.param
    return shot_factory()


def test_off_table_shot_leaves_the_table(engine: SimulationEngine):
    result = simulate(_off_table_shot(), engine=engine)
    assert len(filter_type(result.events, EventType.BALL_OFF_TABLE)) == 1


def test_simulate_with_snapshots_equivalence_with_simulate(
    system: System, engine: SimulationEngine
):
    """Tests that `simulates_with_snapshots` returns same thing as `simulate`."""
    result, _ = simulate_with_snapshots(system, engine=engine)
    assert result == simulate(system, engine=engine)


def test_snapshot_sequence_roundtrip(system: System, engine: SimulationEngine):
    with tempfile.TemporaryDirectory() as tmpdir:
        _, seq = simulate_with_snapshots(system, engine=engine)
        output = Path(tmpdir) / "seq.json"
        seq.save(output)
        assert seq == SimulationSnapshotSequence.load(output)


def test_selected_event_in_all_possible_events(
    system: System, engine: SimulationEngine
):
    _, seq = simulate_with_snapshots(system, engine=engine)

    for step in range(len(seq) - 1):
        snapshot = seq[step]
        all_events = snapshot.get_prospective_events()
        first_event = all_events[0]

        assert snapshot.next_event.event_type == first_event.event_type
        assert snapshot.next_event.time == first_event.time


def test_pre_evolve_equals_snapshot_system(system: System, engine: SimulationEngine):
    """pre_evolve_system should return the same system as stored in snapshot."""
    _, seq = simulate_with_snapshots(system, engine=engine)

    for step in range(len(seq)):
        snapshot = seq[step]
        pre_evolve = snapshot.pre_evolve_system()

        assert pre_evolve == snapshot.system
        assert pre_evolve is not snapshot.system


def test_post_evolve_advances_time(system: System, engine: SimulationEngine):
    """post_evolve_system should advance time to the selected event."""
    _, seq = simulate_with_snapshots(system, engine=engine)

    for step in range(len(seq)):
        snapshot = seq[step]
        event = snapshot.next_event
        post_evolve = snapshot.post_evolve_system(event)

        assert post_evolve.t == event.time


def test_post_resolve_of_n_equals_pre_evolve_of_n_plus_1(
    system: System, engine: SimulationEngine
):
    """post_resolve_system of step n should equal pre_evolve_system of step n+1."""
    _, seq = simulate_with_snapshots(system, engine=engine)

    for step in range(len(seq) - 1):
        current_snapshot = seq[step]
        next_snapshot = seq[step + 1]

        post_resolve = current_snapshot.post_resolve_system(current_snapshot.next_event)
        pre_evolve_next = next_snapshot.pre_evolve_system()

        assert post_resolve == pre_evolve_next


def test_system_state_progression(system: System, engine: SimulationEngine):
    """Test the full progression: pre_evolve -> post_evolve -> post_resolve."""
    _, seq = simulate_with_snapshots(system, engine=engine)

    for step in range(len(seq)):
        snapshot = seq[step]
        event = snapshot.next_event

        pre_evolve = snapshot.pre_evolve_system()
        post_evolve = snapshot.post_evolve_system(event)
        post_resolve = snapshot.post_resolve_system(event)

        assert pre_evolve.t <= post_evolve.t
        assert post_evolve.t == event.time
        assert post_resolve.t == event.time

        assert pre_evolve is not post_evolve
        assert post_evolve is not post_resolve

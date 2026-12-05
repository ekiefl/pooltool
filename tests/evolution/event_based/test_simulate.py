import attrs
import numpy as np
import pytest
from numpy.typing import NDArray

import pooltool.constants as const
import pooltool.physics as physics
import pooltool.ptmath as ptmath
from pooltool import aim, events
from pooltool.error import SimulateError
from pooltool.events import (
    Event,
    EventType,
    ball_ball_collision,
    ball_pocket_collision,
    null_event,
)
from pooltool.evolution.engine import SimulationEngine
from pooltool.evolution.event_based._utils import _system_has_energy
from pooltool.evolution.event_based.cache import CollisionCache, TransitionCache
from pooltool.evolution.event_based.detect import (
    EventDetector,
    get_next_ball_ball_event,
)
from pooltool.evolution.event_based.detect.ball_ball import ball_ball_collision_time_2d
from pooltool.evolution.event_based.simulate import simulate
from pooltool.objects import Ball, BilliardTableSpecs, Cue, Table
from pooltool.objects.ball.params import BallParams
from pooltool.objects.ball.sets import BallSet
from pooltool.ptmath.roots import quadratic
from pooltool.system import System
from tests.evolution.event_based.test_data import TEST_DIR


def test_simulate_inplace(engine: SimulationEngine):
    # First, we don't modify in place
    system = System.example()
    simulated_system = simulate(system, engine=engine, inplace=False)

    # The passed system is not simulated
    assert not system.simulated

    # The returned system is
    assert simulated_system.simulated

    # The passed system is not the returned system
    assert system is not simulated_system

    # Now, we modify in place
    system = System.example()
    simulated_system = simulate(system, engine=engine, inplace=True)

    # The passed system is simulated
    assert system.simulated

    # The returned system is simulated
    assert simulated_system.simulated

    # The passed system is the returned system
    assert system is simulated_system


def test_simulate_continuize(engine: SimulationEngine):
    system = System.example()
    simulate(system, engine=engine, inplace=True, continuous=False)

    # System is not continuized
    assert not system.continuized

    for ball in system.balls.values():
        # history_cts is empty
        assert len(ball.history_cts) == 0
        # history is not
        assert len(ball.history) > 0

    system = System.example()
    simulate(system, engine=engine, inplace=True, continuous=True)

    # System is continuized
    assert system.continuized

    for ball in system.balls.values():
        # history_cts is populated
        assert len(ball.history_cts) > 0
        # history is too
        assert len(ball.history) > 0


def test_case1(engine: SimulationEngine):
    """A case that once broke the game

    In this shot, the next event should be:

        <Event object at 0x7fe42a948b80>
         ├── type   : ball_ball
         ├── time   : 0.048943195
         └── agents : ['1', 'cue']
    """

    shot = System.load(TEST_DIR / "case1.msgpack")
    for ball in shot.balls.values():
        ball.state = ball.history[0]
    shot.reset_history()

    next_event = engine.detector.get_next_event(shot)

    expected = ball_ball_collision(
        shot.balls["1"], shot.balls["cue"], 0.048943195217641386
    )
    assert next_event.agents == expected.agents
    assert next_event.time == pytest.approx(expected.time, abs=1e-9)


def test_case2(engine: SimulationEngine):
    """A case that once broke the game

    In this shot, the next event should be:

        <Event object at 0x7fc1a3164a80>
         ├── type   : ball_pocket
         ├── time   : 0.089330336
         └── agents : ['8', 'lc']
    """
    shot = System.load(TEST_DIR / "case2.msgpack")

    next_event = engine.detector.get_next_event(shot)

    expected = ball_pocket_collision(
        shot.balls["8"], shot.table.pockets["lc"], 0.08933033587481054
    )

    assert next_event.agents == expected.agents
    assert next_event.time == pytest.approx(expected.time, abs=1e-9)


def test_case3(engine: SimulationEngine):
    """A case that once broke the game

    In this shot, the next event should be:

        <Event object at 0x7ff54a6bd940>
         ├── type   : ball_ball
         ├── time   : 0.000005810
         └── agents : ['2', '5']

    The other observed candidate was

        <Event object at 0x7ff54a70f840>
         ├── type   : ball_ball
         ├── time   : 0.000006211
         └── agents : ['6', '8']

    However, if this event is chosen, balls 2 and 5 end up intersecting.
    """

    shot = System.load(TEST_DIR / "case3.msgpack")

    ball1 = shot.balls["2"]
    ball2 = shot.balls["5"]

    event = engine.detector.get_next_event(shot)

    expected = pytest.approx(5.810383731499328e-06, abs=1e-9)
    calculated = ball_ball_collision_time_2d(
        rvw1=ball1.state.rvw,
        rvw2=ball2.state.rvw,
        s1=ball1.state.s,
        s2=ball2.state.s,
        mu1=(ball1.params.u_s if ball1.state.s == const.sliding else ball1.params.u_r),
        mu2=(ball2.params.u_s if ball2.state.s == const.sliding else ball2.params.u_r),
        m1=ball1.params.m,
        m2=ball2.params.m,
        g1=ball1.params.g,
        g2=ball2.params.g,
        R=ball1.params.R,
    )

    assert event.time == expected
    assert calculated == expected


def test_case4():
    """An UNSOLVED case that leads to a near-infinite event loop

    The infinite loop being:

        <Event object at 0x7f8714dbc5c0>
         ├── type   : ball_ball
         ├── time   : 6.991592338
         └── agents : ['5', '6']
        <Event object at 0x7f8714dbc440>
         ├── type   : sliding_rolling
         ├── time   : 6.991593919
         └── agents : ['6']
        <Event object at 0x7f8714db0700>
         ├── type   : sliding_rolling
         ├── time   : 6.991593919
         └── agents : ['5']
        <Event object at 0x7f8714dbc540>
         ├── type   : ball_ball
         ├── time   : 6.991709979
         └── agents : ['5', '7']
        <Event object at 0x7f8714db0a40>
         ├── type   : sliding_rolling
         ├── time   : 6.991710759
         └── agents : ['7']
        <Event object at 0x7f8714db0d80>
         ├── type   : rolling_stationary
         ├── time   : 6.991749764
         └── agents : ['7']
        <Event object at 0x7f8714db3200>
         ├── type   : ball_ball
         ├── time   : 6.991835060
         └── agents : ['5', '6']
        (...)

    This is not caused by overlapping balls.

    Using sandbox/break_forever.py, it tends to happen every 200 breaks or so with a cut
    angle of 45 (and not once in 4500 shots with a cut angle of 0)
    """

    shot = System.load(TEST_DIR / "case4.msgpack")  # noqa F841

    # FIXME This will go on for a very, very, very long time. To introspect, add an
    # early break after 8 events. This represents one cycle of the loop
    # simulate(shot)


def _assert_rolling(rvw: NDArray[np.float64], R: float) -> None:
    assert np.isclose(physics.rel_velocity(rvw, R), 0).all()


def test_grazing_ball_ball_collision():
    """A very narrow hit

    In this example, a cue ball is hit in the direction pictured below. In one case, phi
    is just short of 90 degrees, resulting in no collision. In the second case, phi is
    just long of 90 degrees, resulting in a collision. Our quartic solvers must be able
    to distinguish between these two scenarios.

            , - ~  ,         |
        , '          ' ,
      ,                  ,   |
     ,                    ,
    ,                      , |
    ,          one         ,
    ,                      , |
     ,                    ,
      ,                  ,   |
        ,               '             , - ~  ,
          ' - , _ , - '      |    , '          ' ,
                                ,         ^        ,
                             | ,          |         ,
                              ,           |          ,
                             |,          cue         ,
                              ,                      ,
                             | ,                    ,
                                ,                  ,
                             |    ,               '
                                    ' - , _ , - '
                             |
    """
    template = System(
        cue=Cue.default(),
        table=(table := Table.default()),
        balls={
            "1": (ball := Ball.create("1", xy=(table.w / 2, table.l / 2))),
            "cue": Ball.create(
                "cue", xy=(table.w / 2 + 2 * ball.params.R, table.l / 2 - 1)
            ),
        },
    )

    def _move_cue(system: System, phi: float) -> None:
        v = np.array(
            [
                0.5 * np.cos(phi * np.pi / 180),
                0.5 * np.sin(phi * np.pi / 180),
                0,
            ]
        )
        w = ptmath.cross(np.array([0, 0, 1]), v) / ball.params.R

        system.balls["cue"].state.rvw[1] = v
        system.balls["cue"].state.rvw[2] = w
        system.balls["cue"].state.s = const.rolling

        # The cue is truly rolling
        _assert_rolling(system.balls["cue"].state.rvw, system.balls["cue"].params.R)

    for phi in np.linspace(89.999, 90.001, 20):
        system = template.copy()
        _move_cue(system, phi)

        ball1 = system.balls["cue"]
        ball2 = system.balls["1"]

        root = ball_ball_collision_time_2d(
            rvw1=ball1.state.rvw,
            rvw2=ball2.state.rvw,
            s1=ball1.state.s,
            s2=ball2.state.s,
            mu1=(
                ball1.params.u_s if ball1.state.s == const.sliding else ball1.params.u_r
            ),
            mu2=(
                ball2.params.u_s if ball2.state.s == const.sliding else ball2.params.u_r
            ),
            m1=ball1.params.m,
            m2=ball2.params.m,
            g1=ball1.params.g,
            g2=ball2.params.g,
            R=ball1.params.R,
        )

        if phi < 90:
            assert root == np.inf
        if phi > 90:
            assert root != np.inf


def test_almost_touching_ball_ball_collision():
    """A hit with two touching/almost touching balls

    In this example, a cue ball is hit into the 1 ball at point blank with various
    states and the existence of the collision is asserted.

            , - ~  ,                 , - ~  ,
        , '          ' ,         , '          ' ,
      ,                  ,     ,                  ,
     ,                    ,   ,                    ,
    ,                      , ,                      ,
    ,          one         , ,      <---cue         ,
    ,                      , ,                      ,
     ,                    ,   ,                    ,
      ,                  ,     ,                  ,
        ,               '        ,               '
          ' - , _ , - '            ' - , _ , - '
    """
    template = System(
        cue=Cue.default(),
        table=(table := Table.default()),
        balls={
            "1": (ball := Ball.create("1", xy=(table.w / 2, table.l / 2))),
            "cue": Ball.create(
                "cue", xy=(table.w / 2 + 2 * ball.params.R, table.l / 2)
            ),
        },
    )

    def _apply_parameters(system: System, V0: float, eps: float) -> None:
        rx = table.w / 2 + 2 * ball.params.R + eps
        v = np.array(
            [
                -V0,
                0,
                0,
            ]
        )
        w = ptmath.cross(np.array([0, 0, 1]), v) / ball.params.R

        system.balls["cue"].state.rvw[0, 0] = rx
        system.balls["cue"].state.rvw[1] = v
        system.balls["cue"].state.rvw[2] = w
        system.balls["cue"].state.s = const.rolling

        # The cue is truly rolling
        _assert_rolling(system.balls["cue"].state.rvw, ball.params.R)

    def true_time_to_collision(eps, V0, mu_r, g):
        """Return the correct time until collision

        Due to the specific setup, the real collision time is a simple high school
        physics problem:

        rx(t) = r0x - V0 * t + 1/2 * mu_r * g * t**2

        Solve for tf, where rx(tf) = 2 * R and r0x = 2 * R + eps
        """
        collision_time = np.inf
        for t in quadratic.solve(0.5 * mu_r * g, -V0, eps):
            if t.real >= 0 and t.real < collision_time:
                collision_time = t.real
        return collision_time

    V0 = 2
    for eps in np.logspace(-12, -1, 20):
        system = template.copy()
        _apply_parameters(system, V0, eps)

        ball1 = system.balls["cue"]
        ball2 = system.balls["1"]

        truth = true_time_to_collision(eps, V0, ball1.params.u_r, ball1.params.g)
        calculated = ball_ball_collision_time_2d(
            rvw1=ball1.state.rvw,
            rvw2=ball2.state.rvw,
            s1=ball1.state.s,
            s2=ball2.state.s,
            mu1=(
                ball1.params.u_s if ball1.state.s == const.sliding else ball1.params.u_r
            ),
            mu2=(
                ball2.params.u_s if ball2.state.s == const.sliding else ball2.params.u_r
            ),
            m1=ball1.params.m,
            m2=ball2.params.m,
            g1=ball1.params.g,
            g2=ball2.params.g,
            R=ball1.params.R,
        )

        diff = abs(calculated - truth)

        assert diff < 10e-12  # Less than 10 femptosecond difference


@pytest.mark.parametrize("is_3d", [True, False])
def test_ball_ball_collision_for_intersecting_balls(is_3d: bool):
    """Two already intersecting balls collide.

    Previously, intersecting balls were prevented from colliding to avoid perpetual
    internal collisions. Now, with the improved make_kiss implementation, intersecting
    balls are properly separated and collide normally.

    This test verifies that intersecting balls are detected as a collision at time ==
    shot.t

            , - ~  ,        , - ~  ,
        , '          ' ,, '          ' ,
      ,               ,   ,              ,
     ,               ,     ,              ,
    ,               ,       ,              ,
    ,          one  ,       , <--cue       ,
    ,               ,       ,              ,
     ,               ,     ,              ,
      ,               ,   ,              ,
        ,               ,               '
          ' - , _ , - '   ' - , _ , - '
    """

    system = System(
        cue=Cue.default(),
        table=(table := Table.from_table_specs(BilliardTableSpecs(l=10, w=10))),
        balls={
            "1": (ball := Ball.create("1", xy=(table.w / 2, table.l / 2))),
            "cue": Ball.create("cue", xy=(table.w / 2 + ball.params.R, table.l / 2)),
        },
    )

    v = np.array([-0.5, 0, 0])
    w = ptmath.cross(np.array([0, 0, 1]), v) / ball.params.R

    system.balls["cue"].state.rvw[1] = v
    system.balls["cue"].state.rvw[2] = w
    system.balls["cue"].state.s = const.rolling

    # The cue is truly rolling
    _assert_rolling(system.balls["cue"].state.rvw, system.balls["cue"].params.R)

    detector = EventDetector(is_3d=is_3d)
    assert detector.get_next_event(system).event_type == EventType.BALL_BALL
    collision_event = get_next_ball_ball_event(system, CollisionCache(), is_3d=is_3d)
    assert collision_event.time != np.inf
    assert collision_event.time == 0


def test_ball_history_immutability(engine: SimulationEngine):
    """Test that ball positions in history are not modified by resolver operations

    Ball histories should be immutable once recorded. Previously, evolve_ball_motion
    would return array references (not copies) for stationary/pocketed balls and
    dt=0 cases. When resolvers later modified these arrays in-place (e.g., make_kiss),
    historical states would be corrupted due to shared references.

    This test verifies the fix: evolve_ball_motion now always returns copies,
    ensuring history immutability.

    Test case uses System.example() where:
    - Ball '1' starts stationary
    - Cue ball hits ball '1' at t≈0.33 (3rd event)
    - Ball '1's position at t=0 must remain unchanged after collision
    """
    system = System.example()

    ball_1_initial_position = system.balls["1"].state.rvw[0].copy()

    simulated = simulate(system, engine=engine, inplace=False)

    assert len(simulated.balls["1"].history) > 0

    ball_1_history_t0_position = simulated.balls["1"].history[0].rvw[0]

    np.testing.assert_array_equal(
        ball_1_history_t0_position,
        ball_1_initial_position,
        err_msg="Ball '1' position at t=0 was modified by make_kiss during collision",
    )


def test_system_has_energy(engine: SimulationEngine):
    system = System.example()
    assert not _system_has_energy(system)

    # We change the cue stick parameters, but energy is only calculated for balls.
    system.strike(V0=4)
    assert not _system_has_energy(system)

    # After simulation, the balls have no energy because they come to a rest
    simulate(system, engine=engine, inplace=True)
    assert not _system_has_energy(system)

    # If we change to an intermediate state, there is energy in the system
    event_step = 3
    for ball in system.balls.values():
        ball.state = ball.history[event_step]
    assert _system_has_energy(system)

    # An airborne ball at apex (vz=0, KE=0) still has potential energy.
    system = System.example()
    ball = next(iter(system.balls.values()))
    ball.state.rvw[0, 2] = 0.3
    ball.state.rvw[1] = 0.0
    ball.state.rvw[2] = 0.0
    ball.state.s = const.airborne
    assert _system_has_energy(system)


def test_stick_ball_event_detection(engine: SimulationEngine):
    """Test that stick-ball events are properly detected as the first event

    When a system has:
    - t=0 (initial state)
    - No ball energy (all stationary)
    - Cue with V0 > 0 (ready to strike)

    The stick-ball collision should be detected as the next event by
    EventDetector.get_next_event(). This event should be:
    - At time t=0
    - Type STICK_BALL
    - Processed through the normal event resolution pipeline

    This validates the refactor that moved stick-ball detection from initialization
    into EventDetector.get_next_event(), treating it as a first-class event rather
    than a special case.
    """
    system = System.example()

    assert system.t == 0
    assert not _system_has_energy(system)
    assert system.cue.V0 > 0

    event = engine.detector.get_next_event(system)

    assert event.event_type == EventType.STICK_BALL
    assert event.time == 0
    assert event.ids == ("cue_stick", "cue")

    simulated = simulate(system, engine=engine, inplace=False)

    assert len(simulated.events) >= 2
    assert simulated.events[0].event_type == EventType.NONE
    assert simulated.events[0].time == 0
    assert simulated.events[1].event_type == EventType.STICK_BALL
    assert simulated.events[1].time == 0
    assert simulated.events[2].time > 0


def test_newtons_cradle_backspin(engine: SimulationEngine):
    """Test Newtons's cradle when incoming ball has backspin.

    This is a easier simulation scenario than test_newtons_cradle_rolling_spin because
    the incoming ball's spin, after the first collision, pulls it away from the line of
    centers, avoiding a chain of followup collisions that ultimately push the whole line
    of balls forwards.
    """
    # Create a newton's cradle system, where balls 1, 2, and 3 are in a line. the cue
    # ball is placed on the same line of centers some distance away and has momentum
    # towards the 1 ball.
    table = Table.default()
    ball_radius = BallParams.default().R

    balls = [
        Ball.create(
            str(i + 1),
            xy=(0.5 * table.w, 0.4 * table.l + 2 * i * ball_radius),
            ballset=BallSet("pooltool_pocket"),
        )
        for i in range(3)
    ]

    balls.append(
        Ball.create(
            "cue",
            xy=(0.5 * table.w, 0.1 * table.l),
            ballset=BallSet("pooltool_pocket"),
        )
    )

    system = System(
        balls=balls,
        table=table,
        cue=Cue.default(),
    )

    system.strike(V0=2, b=-0.5, phi=aim.at_ball(system, "1", cut=0))
    system = simulate(system, engine=engine, max_events=10)

    # Define a 1-millisecond window that starts from the first collision.
    first_collision = events.filter_type(system.events, EventType.BALL_BALL)[0]
    start_time = first_collision.time - 1e-9
    end_time = first_collision.time + 1e-3

    collision_chain = events.filter_events(
        system.events,
        events.by_time(start_time, after=True),
        events.by_time(end_time, after=False),
        events.by_type(EventType.BALL_BALL),
    )

    # The last ball should be involved in exactly one collision, since a near-elastic
    # collision should effectively halt the second-last ball while sending the last ball
    # flying away, precluding followup collisions.
    assert len(events.filter_ball(collision_chain, "3")) == 1

    # We don't assert how the second wave collision waves play out, but we know the
    # collision sequence up until the last ball is hit: a chain of events where momentum
    # is transfered sequentially through the line of balls.
    expected_collision_order = [{"cue", "1"}, {"1", "2"}, {"2", "3"}]

    assert len(collision_chain) >= len(expected_collision_order)

    for idx, expected in enumerate(expected_collision_order):
        actual = set(collision_chain[idx].ids)
        assert expected == actual


def test_newtons_cradle_rolling_spin(engine: SimulationEngine):
    """Test Newtons's cradle when incoming ball has rolling spin.

    This is a harder simulation scenario than test_newtons_cradle_backspin because the
    incoming ball's spin, after the first collision, triggers many followup collisions
    that ultimately push the who line of balls forwards.
    """
    # Create a newton's cradle system, where balls 1, 2, and 3 are in a line. the cue
    # ball is placed on the same line of centers some distance away and has momentum
    # towards the 1 ball.
    table = Table.default()
    ball_radius = BallParams.default().R

    balls = [
        Ball.create(
            str(i + 1),
            xy=(0.5 * table.w, 0.4 * table.l + 2 * i * ball_radius),
            ballset=BallSet("pooltool_pocket"),
        )
        for i in range(3)
    ]

    balls.append(
        Ball.create(
            "cue",
            xy=(0.5 * table.w, 0.1 * table.l),
            ballset=BallSet("pooltool_pocket"),
        )
    )

    system = System(
        balls=balls,
        table=table,
        cue=Cue.default(),
    )

    system.strike(V0=2, phi=aim.at_ball(system, "1", cut=0))
    simulate(system, engine=engine, inplace=True, max_events=10)

    # Define a 1-millisecond window that starts from the first collision.
    first_collision = events.filter_type(system.events, EventType.BALL_BALL)[0]
    start_time = first_collision.time - 1e-9
    end_time = first_collision.time + 1e-3

    collision_chain = events.filter_events(
        system.events,
        events.by_time(start_time, after=True),
        events.by_time(end_time, after=False),
        events.by_type(EventType.BALL_BALL),
    )

    # The last ball should be involved in exactly one collision, since a near-elastic
    # collision should effectively halt the second-last ball while sending the last ball
    # flying away, precluding followup collisions.
    assert len(events.filter_ball(collision_chain, "3")) == 1

    # We don't assert how the second wave collision waves play out, but we know the
    # collision sequence up until the last ball is hit: a chain of events where momentum
    # is transfered sequentially through the line of balls.
    expected_collision_order = [{"cue", "1"}, {"1", "2"}, {"2", "3"}]

    assert len(collision_chain) >= len(expected_collision_order)

    for idx, expected in enumerate(expected_collision_order):
        actual = set(collision_chain[idx].ids)
        assert expected == actual


@attrs.define
class CannedDetector:
    """A stand-in detector that serves a prescribed sequence of events."""

    events: list[Event]

    def get_next_event(
        self,
        shot: System,
        transition_cache: TransitionCache,
        collision_cache: CollisionCache,
    ) -> Event:
        return self.events.pop(0)


def engine_with_canned_events(
    engine: SimulationEngine, canned_events: list[Event]
) -> SimulationEngine:
    engine.detector = CannedDetector(canned_events)
    return engine


@pytest.mark.parametrize("event_time", [-1.0, -1e-13])
def test_simulate_rejects_event_scheduled_in_the_past(
    event_time: float, engine: SimulationEngine
) -> None:
    shot = System.example()
    engine = engine_with_canned_events(engine, [null_event(time=event_time)])

    with pytest.raises(SimulateError, match="before the current simulation time"):
        simulate(shot, engine=engine)

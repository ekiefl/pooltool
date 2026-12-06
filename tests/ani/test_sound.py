from collections.abc import Callable

import numpy as np
import pytest
from numpy.typing import NDArray
from panda3d.core import MovieAudio

import pooltool.ani.scene as scene_module
import pooltool.ani.sound as sound
import pooltool.constants as const
from pooltool.ani.animate import Interface
from pooltool.ani.scene import SceneController
from pooltool.config import Settings
from pooltool.events.datatypes import Event
from pooltool.events.factory import (
    ball_ball_collision,
    ball_circular_cushion_collision,
    ball_linear_cushion_collision,
    ball_pocket_collision,
    ball_table_collision,
    rolling_stationary_transition,
    stick_ball_collision,
)
from pooltool.objects.ball.datatypes import Ball
from pooltool.objects.cue.datatypes import Cue
from pooltool.objects.table.datatypes import Table
from pooltool.utils import panda_path

TABLE = Table.default()


def _ball(ball_id: str, xy: tuple[float, float], velocity: list[float]) -> Ball:
    ball = Ball.create(ball_id, xy=xy)
    ball.state.rvw[1] = velocity
    ball.state.s = const.sliding
    return ball


def _ball_ball(velocity1: list[float], velocity2: list[float]) -> Event:
    ball1 = _ball("1", (0.5, 0.5), velocity1)
    ball2 = _ball("2", (0.5, 0.5 + 2 * ball1.params.R), velocity2)
    return ball_ball_collision(ball1, ball2, 0.0, set_initial=True)


def _stick_ball(speed: float) -> Event:
    event = stick_ball_collision(Cue.default(), _ball("cue", (0.5, 0.5), [0, 0, 0]), 0)
    event.agents[1].set_final(_ball("cue", (0.5, 0.5), [speed, 0.0, 0.0]))
    return event


def _linear_cushion(into: float, along: float) -> Event:
    cushion = TABLE.cushion_segments.linear["3"]
    position = (cushion.p1 + cushion.p2) / 2
    ball = _ball("1", (position[0], position[1]), [0.0, 0.0, 0.0])
    normal = cushion.get_normal_xy(ball.state.rvw[0])
    tangent = np.array([-normal[1], normal[0], 0.0])
    ball.state.rvw[1] = -into * normal + along * tangent
    return ball_linear_cushion_collision(ball, cushion, 0.0, set_initial=True)


def _circular_cushion(into: float, along: float) -> Event:
    cushion = next(iter(TABLE.cushion_segments.circular.values()))
    ball = _ball("1", (cushion.center[0] + 0.1, cushion.center[1] + 0.1), [0, 0, 0])
    normal = cushion.get_normal_xy(ball.state.rvw[0])
    tangent = np.array([-normal[1], normal[0], 0.0])
    ball.state.rvw[1] = -into * normal + along * tangent
    return ball_circular_cushion_collision(ball, cushion, 0.0, set_initial=True)


def _pocket(velocity: list[float]) -> Event:
    pocket = next(iter(TABLE.pockets.values()))
    ball = _ball("1", (0.5, 0.5), velocity)
    return ball_pocket_collision(ball, pocket, 0.0, set_initial=True)


def _landing(velocity: list[float]) -> Event:
    return ball_table_collision(_ball("1", (0.5, 0.5), velocity), 0, set_initial=True)


@pytest.mark.parametrize(
    "event, expected",
    [
        (_stick_ball(2.5), 2.5),
        (_ball_ball([0.0, 1.0, 0.0], [0.0, -1.5, 0.0]), 2.5),
        (_ball_ball([3.0, 1.0, 0.0], [-2.0, 0.0, 0.0]), 1.0),
        (_linear_cushion(2.0, 3.0), 2.0),
        (_circular_cushion(1.5, 4.0), 1.5),
        (_pocket([0.3, 0.4, 0.0]), 0.5),
        (_landing([2.0, 0.0, -1.2]), 1.2),
    ],
)
def test_impact_speed(event: Event, expected: float):
    assert sound.impact_speed(event) == pytest.approx(expected)


def test_loudness_scales_with_impact_speed_up_to_full_volume():
    full = sound.BALL.full_volume_speed
    half = _ball_ball([0.0, full / 2, 0.0], [0.0, 0.0, 0.0])
    double = _ball_ball([0.0, 2 * full, 0.0], [0.0, 0.0, 0.0])
    assert sound.loudness(half) == pytest.approx(0.5)
    assert sound.loudness(double) == 1.0


@pytest.mark.parametrize(
    "event, audible",
    [
        (_ball_ball([0.0, 1.0, 0.0], [0.0, 0.0, 0.0]), True),
        (_ball_ball([1.0, 0.0, 0.0], [0.0, 0.0, 0.0]), False),
        (_landing([1.0, 0.0, -0.001]), False),
        (rolling_stationary_transition(_ball("1", (0.5, 0.5), [0, 0, 0]), 0.0), False),
    ],
)
def test_is_audible(event: Event, audible: bool):
    assert sound.is_audible(event) is audible


@pytest.fixture
def played(monkeypatch: pytest.MonkeyPatch) -> list[Event]:
    """The events played, in order"""
    played: list[Event] = []
    monkeypatch.setattr(sound, "play", lambda event, speed: played.append(event))
    return played


@pytest.fixture
def audio_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Default settings the scene reads in place of the ones on disk"""
    settings = Settings.default()
    monkeypatch.setattr(scene_module, "settings", settings)
    return settings


def _play_through(scene: SceneController, advance: Callable[[int], None]) -> None:
    playback = scene.playback
    assert playback is not None
    playback.play()
    while not playback.finished:
        advance(1)
        playback.tick()


def test_playback_plays_each_audible_event_of_the_shot(
    scene: SceneController,
    advance: Callable[[int], None],
    played: list[Event],
    audio_settings: Settings,
):
    scene.build_shot_animation()
    _play_through(scene, advance)

    audible = [e for e in scene.multisystem.active.events if sound.is_audible(e)]
    assert len(audible) > 1
    assert played == audible


def test_seeking_plays_nothing(
    scene: SceneController, played: list[Event], audio_settings: Settings
):
    scene.build_shot_animation()
    playback = scene.playback
    assert playback is not None

    playback.seek(playback.duration)
    playback.tick()

    assert played == []


def test_parallel_mode_plays_only_the_active_system(
    scene: SceneController,
    advance: Callable[[int], None],
    played: list[Event],
    audio_settings: Settings,
):
    scene.build_shot_animation()
    scene.enter_parallel_mode()
    assert scene.is_parallel_mode
    playback = scene.playback
    assert playback is not None
    playback.loop = False
    playback.restart()
    played.clear()
    _play_through(scene, advance)

    active = scene.multisystem[scene.active]
    assert played == [e for e in active.events if sound.is_audible(e)]


@pytest.mark.parametrize("volume, sound_effects", [(0.4, True), (1.0, False)])
def test_building_the_animation_applies_the_audio_settings(
    scene: SceneController,
    audio_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    volume: float,
    sound_effects: bool,
):
    configured: list[tuple[float, bool]] = []
    monkeypatch.setattr(
        sound, "configure", lambda volume, active: configured.append((volume, active))
    )
    audio_settings.audio.volume = volume
    audio_settings.audio.sound_effects = sound_effects

    scene.build_shot_animation()

    assert configured == [(volume, sound_effects)]


@pytest.mark.parametrize("factor", [0.5, 2.0])
def test_sounds_play_at_the_playback_speed(
    scene: SceneController,
    advance: Callable[[int], None],
    audio_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    factor: float,
):
    speeds: set[float] = set()
    monkeypatch.setattr(sound, "play", lambda event, speed: speeds.add(speed))
    scene.build_shot_animation()
    scene.change_speed(factor)
    playback = scene.playback
    assert playback is not None
    playback.loop = False
    playback.restart()
    _play_through(scene, advance)

    assert speeds == {factor}


def test_clip_is_played_at_the_playback_speed_from_the_event(
    monkeypatch: pytest.MonkeyPatch,
):
    plays: list[tuple[float, float, list[float]]] = []

    class Recorder:
        def play(
            self, volume: float, play_rate: float, position: NDArray[np.float64]
        ) -> None:
            plays.append((volume, play_rate, position.tolist()))

    monkeypatch.setattr(sound, "voices", lambda clip: Recorder())
    monkeypatch.setattr(sound, "PITCH_JITTER", 0.0)
    event = _landing([0.0, 0.0, -sound.LANDING.full_volume_speed / 2])

    sound.play(event, 0.25)

    R = event.get_ball("1").params.R
    assert plays == [(0.5, 0.25, [0.5, 0.5, R])]


def test_two_balls_are_heard_from_between_them():
    event = _ball_ball([0.0, 1.0, 0.0], [0.0, 0.0, 0.0])
    R = event.get_ball("1").params.R
    assert sound.position(event) == pytest.approx([0.5, 0.5 + R, R])


@pytest.mark.parametrize(
    "event, expected",
    [
        (_stick_ball(2.5), [0.5, 0.5]),
        (_pocket([0.3, 0.4, 0.0]), [0.5, 0.5]),
        (_landing([2.0, 0.0, -1.2]), [0.5, 0.5]),
    ],
)
def test_other_events_are_heard_from_their_ball(event: Event, expected: list[float]):
    assert sound.position(event)[:2] == pytest.approx(expected)


@pytest.mark.parametrize("name", sorted({clip.name for clip in sound.CLIPS.values()}))
def test_clips_are_mono_so_that_they_are_positioned(name: str):
    audio = MovieAudio.get(panda_path(sound.sound_dir / f"{name}.ogg")).open()
    assert audio.audio_channels() == 1


def test_the_camera_is_the_listener(interface: Interface):
    assert sound.listener().listener_target == interface.camera


def test_voices_take_turns(scene: SceneController):
    voices = sound.Voices(sound.BALL)
    assert len(voices.sounds) == sound.BALL.voices

    for turn in range(sound.BALL.voices + 1):
        assert voices.next == turn % sound.BALL.voices
        voices.play(1.0, 1.0, np.array([0.5, 0.5, 0.0]))

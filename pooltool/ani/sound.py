"""Sound effects for the events of a shot

Each kind of audible event has a clip, played as loud as the impact was hard, from
where on the table it happened. The camera is the listener, so an impact is quieter
the further it is from the camera, and is heard from the side it is on.
:func:`is_audible` and :func:`play` are the two halves of a playback hook: the first
picks the events worth hearing and the second plays one.
"""

from __future__ import annotations

import random
from functools import cache

import attrs
import numpy as np
from direct.showbase.Audio3DManager import Audio3DManager
from numpy.typing import NDArray
from panda3d.core import AudioSound

import pooltool.ptmath as ptmath
from pooltool.ani.constants import sound_dir
from pooltool.ani.globals import Global
from pooltool.events.datatypes import Event, EventType
from pooltool.utils import panda_path

MIN_LOUDNESS: float = 0.02
"""Events quieter than this are not played, such as the last bounces of a landing."""

PITCH_JITTER: float = 0.05
"""Each play is pitched up or down by at most this fraction, so repeats differ."""


REFERENCE_DISTANCE: float = 1.0
"""An impact this close to the camera, in metres, or closer, is heard at full volume."""

DROP_OFF: float = 0.3
"""How fast an impact quietens with distance from the camera.

Beyond the reference distance :math:`r`, an impact at distance :math:`d` is heard at
:math:`r / (r + k (d - r))` of its volume, where :math:`k` is this factor. At 1 the
volume is inversely proportional to distance, as in open air. It is lower so that
impacts stay audible from a camera zoomed far out.
"""


@attrs.define(frozen=True)
class Clip:
    """A sound file and how it is played

    Attributes:
        name:
            The stem of the clip's file in the sounds directory.
        voices:
            How many plays of the clip can overlap. Panda3D restarts a sound that is
            played while already playing, so each voice is a separate load of it.
        full_volume_speed:
            The impact speed, in m/s, at and above which the clip plays at full volume.
    """

    name: str
    voices: int
    full_volume_speed: float


CUE = Clip("cue", 2, 5.0)
BALL = Clip("ball", 8, 3.0)
CUSHION = Clip("cushion", 6, 3.0)
POCKET = Clip("pocket", 4, 2.0)
LANDING = Clip("cushion", 4, 1.5)

CLIPS: dict[EventType, Clip] = {
    EventType.STICK_BALL: CUE,
    EventType.BALL_BALL: BALL,
    EventType.BALL_LINEAR_CUSHION: CUSHION,
    EventType.BALL_CIRCULAR_CUSHION: CUSHION,
    EventType.BALL_POCKET: POCKET,
    EventType.BALL_TABLE: LANDING,
}


@cache
def listener() -> Audio3DManager:
    """The 3D audio of the sound effects, which keeps the camera as the listener"""
    audio3d = Audio3DManager(Global.base.sfxManagerList[0], Global.base.camera)
    audio3d.setDropOffFactor(DROP_OFF)
    return audio3d


class Voices:
    """The loaded copies of a clip, played in rotation

    A clip must be mono. Panda3D plays a stereo clip as it is, from nowhere.
    """

    def __init__(self, clip: Clip) -> None:
        path = panda_path(sound_dir / f"{clip.name}.ogg")
        self.sounds: list[AudioSound] = [
            listener().loadSfx(path) for _ in range(clip.voices)
        ]
        for sound in self.sounds:
            sound.set3dMinDistance(REFERENCE_DISTANCE)
        self.next: int = 0

    def play(
        self, volume: float, play_rate: float, position: NDArray[np.float64]
    ) -> None:
        """Play on the voice that has gone longest without playing

        Args:
            volume:
                The volume heard at the reference distance, from 0 to 1.
            play_rate:
                The factor the clip is sped up by.
            position:
                Where the sound comes from, in the coordinates of the scene.
        """
        sound = self.sounds[self.next]
        self.next = (self.next + 1) % len(self.sounds)
        sound.setVolume(volume)
        sound.setPlayRate(play_rate)
        sound.set3dAttributes(position[0], position[1], position[2], 0.0, 0.0, 0.0)
        sound.play()


@cache
def voices(clip: Clip) -> Voices:
    """The voices of ``clip``, loaded the first time they are asked for"""
    return Voices(clip)


def impact_speed(event: Event) -> float:
    """The speed, in m/s, at which the agents of an audible event meet

    Two balls meet at their closing speed along the line of centers. A ball meets a
    cushion at its horizontal speed into the cushion, and the table at its vertical
    speed, so glancing contact is slower than square contact. A cue strike is as fast
    as the ball it sends off, and a pocketed ball as fast as it enters the pocket.
    """
    if event.event_type == EventType.STICK_BALL:
        return ptmath.norm3d(event.get_ball(event.ids[1], initial=False).state.rvw[1])

    if event.event_type == EventType.BALL_BALL:
        rvw1 = event.get_ball(event.ids[0]).state.rvw
        rvw2 = event.get_ball(event.ids[1]).state.rvw
        line_of_centers = ptmath.unit_vector(rvw2[0] - rvw1[0])
        return abs(float(np.dot(rvw2[1] - rvw1[1], line_of_centers)))

    rvw = event.get_ball(event.ids[0]).state.rvw

    if event.event_type == EventType.BALL_POCKET:
        return ptmath.norm3d(rvw[1])

    if event.event_type == EventType.BALL_TABLE:
        return abs(float(rvw[1, 2]))

    normal = event.get_cushion(event.ids[1]).get_normal_xy(rvw[0])
    return abs(float(np.dot(rvw[1], normal)))


def loudness(event: Event) -> float:
    """How loud an audible event is, from 0 to 1 at its clip's full-volume speed"""
    return min(1.0, impact_speed(event) / CLIPS[event.event_type].full_volume_speed)


def is_audible(event: Event) -> bool:
    """Whether the event has a clip and is loud enough to be worth playing"""
    return event.event_type in CLIPS and loudness(event) >= MIN_LOUDNESS


def position(event: Event) -> NDArray[np.float64]:
    """Where an audible event happens, in the coordinates of the table

    Two balls meet midway between their centers. Every other event happens where its
    ball is.
    """
    if event.event_type == EventType.BALL_BALL:
        position1 = event.get_ball(event.ids[0]).state.rvw[0]
        position2 = event.get_ball(event.ids[1]).state.rvw[0]
        return (position1 + position2) / 2

    if event.event_type == EventType.STICK_BALL:
        return event.get_ball(event.ids[1], initial=False).state.rvw[0]

    return event.get_ball(event.ids[0]).state.rvw[0]


def configure(volume: float, active: bool) -> None:
    """Set the volume of every sound effect, and whether any are heard at all

    Args:
        volume:
            The volume a full-volume impact plays at, from 0 to 1.
        active:
            If False, playing a sound does nothing.
    """
    Global.base.enableSoundEffects(active)
    for manager in Global.base.sfxManagerList:
        manager.setVolume(volume)


def play(event: Event, speed: float) -> None:
    """Play the clip of an audible event from where the event happens

    The table sits at the origin of the scene, unrotated, so a position on the table
    is the same position in the scene.

    Args:
        event:
            An event for which :func:`is_audible` holds.
        speed:
            The playback speed, which the clip is sped up or slowed down by, so that
            slow motion sounds drawn out and low and fast motion short and high.
    """
    jitter = 1.0 + random.uniform(-PITCH_JITTER, PITCH_JITTER)
    voices(CLIPS[event.event_type]).play(
        loudness(event), speed * jitter, position(event)
    )

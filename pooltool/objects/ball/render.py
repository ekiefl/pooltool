from pathlib import Path

import numpy as np
from direct.interval.IntervalGlobal import (
    LerpFunc,
    LerpPosInterval,
    LerpPosQuatInterval,
    MetaInterval,
    Parallel,
    Sequence,
)
from numpy.typing import NDArray
from panda3d.core import (
    CollisionCapsule,
    CollisionNode,
    Quat,
    SamplerState,
    TransparencyAttrib,
)

import pooltool.ani.tasks as tasks
import pooltool.ani.utils as autils
import pooltool.constants as c
from pooltool.ani.constants import no_shadow, shadow_tag
from pooltool.ani.globals import Global
from pooltool.ani.off_table import FADE_START, TAIL_DURATION
from pooltool.ani.table_box import TableBox
from pooltool.objects.ball.datatypes import (
    Ball,
    BallHistory,
    BallOrientation,
    BallState,
)
from pooltool.objects.ball.sets import get_ballset
from pooltool.objects.cue.datatypes import Cue
from pooltool.objects.datatypes import Render
from pooltool.utils import panda_path

FALLBACK_ID = "cue"
FALLBACK_BALLSET = get_ballset("pooltool_pocket")
FALLBACK_PATH = FALLBACK_BALLSET.ball_path(FALLBACK_ID)


class BallRender(Render):
    def __init__(self, ball: Ball):
        self._ball = ball
        self.history: BallHistory = BallHistory()
        self.quats: NDArray[np.float64] = np.empty((0, 4))
        self.shadow_zs: NDArray[np.float64] = np.empty(0)
        self.left_table_at: float | None = None
        self.base_alpha: float = 1.0
        Render.__init__(self)

    @property
    def model_path(self) -> Path:
        ballset = self._ball.ballset
        return (
            ballset.ball_path(self._ball.id) if ballset is not None else FALLBACK_PATH
        )

    def init_sphere(self):
        """Initialize the ball's nodes

        The ball is tagged to cast no shadows from lights, since it draws its own.
        """
        position = (
            Global.render.find("scene")
            .find("table")
            .attachNewNode(f"ball_{self._ball.id}_position")
        )
        position.setTag(shadow_tag, no_shadow)
        ball_node = position.attachNewNode(f"ball_{self._ball.id}")

        sphere_node = Global.loader.loadModel(panda_path(self.model_path))
        sphere_node.reparentTo(position)

        if self._ball.ballset is None:
            tex = sphere_node.find_texture(FALLBACK_ID)
        else:
            tex = sphere_node.find_texture(self.model_path.stem)

        # https://discourse.panda3d.org/t/visual-artifact-at-poles-of-uv-sphere-gltf-format/27975/8
        tex.set_minfilter(SamplerState.FT_linear)

        sphere_node.setScale(self.get_scale_factor(sphere_node))
        position.setPos(*self._ball.state.rvw[0, :])

        self.nodes["sphere"] = sphere_node
        self.nodes["ball"] = ball_node
        self.nodes["pos"] = position
        self.nodes["shadow"] = self.init_shadow()

        self.set_orientation(self._ball.initial_orientation)

    def set_object_state_as_render_state(self, patch: bool = False):
        """Set the object position based on the rendered position

        NOTE:

        TL;DR The z-component of displacement is manually set to self._ball.params.R
        when `patch` is True

        This method contains an untruthful patch in order to prevent leaky float
        operations likely caused by an unavoidable mixup between single and double float
        precision:

        https://discourse.panda3d.org/t/precision-of-coordinates-in-panda3d/11247

        When the render state is fetched for a ball on the table, the z-component of the
        displacement should be exactly the ball's radius. However, the following
        assertion fails:

        >>> assert (diff := pos[2] - self._ball.params.R) == 0, f"{diff}"

        Propagated over several shots, dramatic z-drift is observed.

        The patch simply sets the object state z-component of displacement to the ball's
        radius. If this method is called with patch=True while the rendered ball is
        airborne, that would be very be problematic.
        """
        x, y, z = self.get_render_state()

        if patch:
            z = self._ball.params.R

        self._ball.state.rvw[0] = (x, y, z)

    def set_render_state_as_object_state(self):
        """Set rendered position based on the object's position (self.state.rvw[0,:])"""
        self.set_render_state(self._ball.state.rvw[0])

    def init_collision(self, cue: Cue):
        """Attach the solid that tells cue avoidance this ball may be in the stick's way

        The cue stick is represented by a zero-thickness segment along its axis, so the
        ball is inflated by the shaft radius at the tip: a segment touching a sphere of
        radius ``R + shaft_radius`` is equivalent to the real stick touching the real
        ball. The solid is a capsule (pill) of that radius stretched one ball radius
        above and below the center rather than a sphere, so a stick descending toward
        the ball is caught early. The capsule is just a trigger volume, not the actual
        avoidance volume.
        """
        R = self._ball.params.R
        collision_node = self.nodes["ball"].attachNewNode(
            CollisionNode(f"ball_csphere_{self._ball.id}")
        )
        collision_node.node().addSolid(
            CollisionCapsule(0, 0, -R, 0, 0, R, cue.specs.shaft_radius_at_tip + R)
        )

        self.nodes[f"ball_csphere_{self._ball.id}"] = collision_node

    def init_shadow(self):
        N = 20
        start, stop = 0.4, 0.9  # fraction of ball radius
        scales = np.linspace(start, stop, N)

        if (ballset := self._ball.ballset) is not None:
            shadow_path = ballset.ball_path("shadow")
        else:
            shadow_path = FALLBACK_BALLSET.ball_path("shadow")

        name = f"shadow_{self._ball.id}"
        shadow_node = Global.render.find("scene").find("table").attachNewNode(name)
        x, y, _ = self._ball.state.rvw[0]
        shadow_node.setPos(x, y, 0)

        # allow transparency of shadow to change
        shadow_node.setTransparency(TransparencyAttrib.MAlpha)

        # Shadows of different balls are coplanar on the table. If they wrote depth,
        # whichever drew first at a pixel would block the other's layers there, and
        # overlapping shadows would break up into patches. Without depth writes they
        # blend into one combined shadow, while balls and table (which do write
        # depth) still occlude them correctly.
        shadow_node.setDepthWrite(False)

        for i, scale in enumerate(scales):
            shadow_layer = Global.loader.loadModel(panda_path(shadow_path))
            shadow_layer.reparentTo(shadow_node)
            shadow_layer.setScale(self.get_scale_factor(shadow_layer) * scale)
            shadow_layer.setZ(0.0005 * (1 - i / N))
            shadow_layer.setAlphaScale(np.exp(-i / N))

        return shadow_node

    def get_scale_factor(self, node) -> float:
        """Find scale factor to match model size to ball's SI radius"""
        m, M = node.getTightBounds()
        model_R = (M - m)[0] / 2

        return self._ball.params.R / model_R

    def get_render_state(self) -> tuple[float, float, float]:
        """Return the position of the rendered ball"""
        x, y, z = self.nodes["pos"].getPos()
        return x, y, z

    def set_render_state(self, pos, quat=None) -> None:
        """Set the position (and quaternion) of the rendered ball

        Parameters
        ==========
        pos : length-3 iterable
        quat : length-4 iterable
        """

        self.nodes["pos"].setPos(*pos)
        self.nodes["shadow"].setPos(
            pos[0], pos[1], min(0, pos[2] - self._ball.params.R)
        )

        if quat is not None:
            self.nodes["pos"].setQuat(Quat(*quat))

    def set_render_state_from_history(self, i: int):
        """Set the position of the rendered ball based on an index into its history

        Parameters
        ==========
        i : int
            An index from the history. e.g. 0 refers to initial state, -1 refers to
            final state
        """
        x, y, z = self.history[i].rvw[0]
        self.set_render_state((x, y, z), self.quats[i])
        self.nodes["shadow"].setPos(x, y, self.shadow_zs[i])

    def set_history(
        self, history: BallHistory, box: TableBox, left_table_at: float | None
    ) -> None:
        """Set the history the ball is animated from, and what is derived from it

        Quaternions are not part of the state vector, so they are integrated here from
        the angular velocities along the history. The shadow heights are the surfaces
        under each position in the table box. ``left_table_at`` is the time the ball
        left the table, if it did during this history, which schedules its fade.
        """
        self.history = history
        self.left_table_at = left_table_at
        if history.empty:
            self.quats = np.empty((0, 4))
            self.shadow_zs = np.empty(0)
            return

        rvws, _, ts = history.vectorize()
        self.quats = autils.as_quaternion(rvws[:, 2, :], ts)
        self.shadow_zs = box.surface_heights(rvws[:, 0, :], self._ball.params.R)

    def get_playback_sequence(self, playback_speed: float, hold: float) -> MetaInterval:
        """Creates the motion sequences of the ball for a given playback speed

        Args:
            playback_speed:
                Simulation seconds per second of playback.
            hold:
                Seconds of playback the ball is pinned at its initial state before
                its motion starts, so that it sits still while the cue stroke plays.
        """
        if self.history.empty:
            return Sequence()

        rvws, motion_states, ts = self.history.vectorize()

        dts = np.diff(ts)
        playback_dts = dts / playback_speed

        # Get the trajectories
        xyzs = rvws[:, 0, :]
        ws = rvws[:, 2, :]

        if (xyzs == xyzs[0, :]).all() and (ws == ws[0, :]).all():
            # Ball has no motion. No need to create Lerp intervals
            return Sequence()

        xyzs = autils.get_list_of_Vec3s_from_array(xyzs)
        quats = self.quats.tolist()
        shadow_zs = self.shadow_zs.tolist()

        # Init the animation sequences
        ball_sequence = Sequence()
        shadow_sequence = Sequence()

        self.set_render_state_from_history(0)

        if hold > 0:
            x0, y0, z0 = xyzs[0]
            Qm0, Qx0, Qy0, Qz0 = quats[0]
            ball_sequence.append(
                LerpPosQuatInterval(
                    nodePath=self.nodes["pos"],
                    duration=hold,
                    startPos=(x0, y0, z0),
                    pos=(x0, y0, z0),
                    startQuat=(Qm0, Qx0, Qy0, Qz0),
                    quat=(Qm0, Qx0, Qy0, Qz0),
                )
            )
            shadow_sequence.append(
                LerpPosInterval(
                    nodePath=self.nodes["shadow"],
                    duration=hold,
                    startPos=(x0, y0, shadow_zs[0]),
                    pos=(x0, y0, shadow_zs[0]),
                )
            )

        j = 0
        energetic = False
        for i in range(len(playback_dts)):
            x, y, z = xyzs[i + 1]
            Qm, Qx, Qy, Qz = quats[i + 1]

            stationary_to_stationary = (
                not energetic
                and motion_states[i] not in c.energetic
                and motion_states[i] != motion_states[j]
            )

            if (
                stationary_to_energetic := not energetic
                and motion_states[i] in c.energetic
            ):
                # The ball wasn't energetic, but now it is
                energetic = True

            if stationary_to_energetic or stationary_to_stationary:
                xi, yi, zi = xyzs[j]
                Qmi, Qxi, Qyi, Qzi = quats[j]
                dur = playback_dts[j:i].sum()

                ball_sequence.append(
                    LerpPosQuatInterval(
                        nodePath=self.nodes["pos"],
                        duration=dur,
                        startPos=(xi, yi, zi),
                        pos=(xi, yi, zi),
                        startQuat=(Qmi, Qxi, Qyi, Qzi),
                        quat=(Qmi, Qxi, Qyi, Qzi),
                    )
                )
                shadow_sequence.append(
                    LerpPosInterval(
                        nodePath=self.nodes["shadow"],
                        duration=dur,
                        startPos=(xi, yi, shadow_zs[j]),
                        pos=(xi, yi, shadow_zs[j]),
                    )
                )

            if energetic or stationary_to_stationary:
                ball_sequence.append(
                    LerpPosQuatInterval(
                        nodePath=self.nodes["pos"],
                        duration=playback_dts[i],
                        pos=(x, y, z),
                        quat=(Qm, Qx, Qy, Qz),
                    )
                )
                shadow_sequence.append(
                    LerpPosInterval(
                        nodePath=self.nodes["shadow"],
                        duration=playback_dts[i],
                        pos=(x, y, shadow_zs[i + 1]),
                    )
                )

                if motion_states[i] not in c.energetic:
                    energetic = False
                    j = i

        if self.left_table_at is None:
            return Parallel(ball_sequence, shadow_sequence)

        # Alpha is driven for the whole sequence, not only while fading, so that a
        # looping playback comes back at full opacity instead of where the fade ended
        fade_sequence = Sequence(
            LerpFunc(
                self.set_fade,
                fromData=0.0,
                toData=0.0,
                duration=hold
                + (self.left_table_at + FADE_START - ts[0]) / playback_speed,
            ),
            LerpFunc(
                self.set_fade,
                fromData=0.0,
                toData=1.0,
                duration=(TAIL_DURATION - FADE_START) / playback_speed,
            ),
        )
        return Parallel(ball_sequence, shadow_sequence, fade_sequence)

    def set_alpha(self, alpha: float) -> None:
        """Set the opacity the ball is drawn at when not faded"""
        self.base_alpha = alpha
        self.get_node("pos").setTransparency(TransparencyAttrib.MAlpha)
        self.get_node("pos").setAlphaScale(alpha)
        self.get_node("shadow").setAlphaScale(alpha)

    def set_fade(self, fraction: float) -> None:
        """Fade the ball out by ``fraction`` of its opacity

        The shadow follows the ball's opacity through its update task.
        """
        self.get_node("pos").setTransparency(TransparencyAttrib.MAlpha)
        self.get_node("pos").setAlphaScale(self.base_alpha * (1.0 - fraction))

    def randomize_orientation(self):
        self.get_node("sphere").setHpr(*np.random.uniform(-180, 180, size=3))

    def get_orientation(self) -> BallOrientation:
        """Get the quaternions required to define the ball's rendered orientation"""
        return BallOrientation(
            pos=tuple([float(x) for x in self.nodes["pos"].getQuat()]),
            sphere=tuple([float(x) for x in self.nodes["sphere"].getQuat()]),
        )

    def get_final_orientation(self) -> BallOrientation:
        """Get the ball's quaternions of the final state in the history"""
        return BallOrientation(
            pos=tuple(self.quats[-1].tolist()),
            sphere=tuple([float(x) for x in self.nodes["sphere"].getQuat()]),
        )

    def set_orientation(self, orientation: BallOrientation):
        """Set the orientation of a ball's rendered state from an orientation dict

        Parameters
        ==========
        orientation : dict
            A dictionary of quaternions with keys 'pos' and 'sphere'. Such a dictionary
            can be generated with `self.get_orientation`.
        """
        self.get_node("pos").setQuat(autils.get_quat_from_vector(orientation.pos))
        self.get_node("sphere").setQuat(autils.get_quat_from_vector(orientation.sphere))

    def reset_angular_integration(self):
        """Reset rotations applied to 'pos' while retaining rendered orientation"""
        ball, sphere = self.get_node("pos"), self.get_node("sphere")
        sphere.setQuat(sphere.getQuat() * ball.getQuat())

        ball.setHpr(0, 0, 0)

    def _shadow_update_task(self, task):
        """Update shadow scale/visibility each frame from the current ball height.

        The shadow position is controlled by the playback sequence. If the shadow
        position is updated within this task, it (1) lags behind the actual ball
        position and (2) leads to crashes.
        """
        shadow_node = self.nodes["shadow"]
        pos_node = self.nodes["pos"]

        if pos_node.is_hidden():
            shadow_node.hide()
            return task.cont

        R = self._ball.params.R

        max_bottom_height = 0.13

        # The shadow node sits on the surface it is cast onto, so its height is the
        # reference for how far the ball is above that surface
        bottom_height = max(pos_node.getZ() - R - shadow_node.getZ(), 0)
        if bottom_height >= max_bottom_height:
            shadow_node.hide()
        else:
            if shadow_node.is_hidden():
                shadow_node.show()

            f = bottom_height / max_bottom_height

            alpha = np.exp(-5 * f) * pos_node.getColorScale()[3]
            scale = 1 + 2.0 * f

            shadow_node.setScale(scale)
            shadow_node.setAlphaScale(alpha)

        return task.cont

    def _shadow_task_name(self) -> str:
        return f"update_shadow_{self._ball.id}"

    def render(self):
        super().render()
        self.init_sphere()
        if self._initial_state().s == c.off_table:
            self.nodes["pos"].hide()
            self.nodes["shadow"].hide()
        tasks.add(self._shadow_update_task, self._shadow_task_name())

    def _initial_state(self) -> BallState:
        """The ball's state at the start of the shot being rendered"""
        history = self._ball.history
        return self._ball.state if history.empty else history[0]

    def remove_nodes(self):
        tasks.remove(self._shadow_task_name())
        super().remove_nodes()

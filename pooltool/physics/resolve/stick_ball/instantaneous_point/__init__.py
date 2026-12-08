import attrs
import numpy as np

import pooltool.ptmath as ptmath
from pooltool.objects.ball.datatypes import Ball, BallState
from pooltool.objects.cue.datatypes import Cue
from pooltool.physics.dimensionality import Dim
from pooltool.physics.resolve.models import StickBallModel
from pooltool.physics.resolve.stick_ball.core import CoreStickBallCollision
from pooltool.physics.resolve.stick_ball.squirt import get_squirt_angle
from pooltool.physics.utils import final_ball_motion_state
from pooltool.ptmath.utils import coordinate_rotation


def cue_strike(m, M, R, V0, phi, theta, Q):
    """Strike a ball

    .. code::

                                  , - ~  ,
        ◎───────────◎         , '          ' ,
        │           │       ,             ◎    ,
        │      /    │      ,              │     ,
        │     /     │     ,               │ b    ,
        ◎    / phi  ◎     ,           ────┘      ,
        │   /___    │     ,            -a        ,
        │           │      ,                    ,
        │           │       ,                  ,
        ◎───────────◎         ,               '
          foot rail             ' - , _ , -
                         ______________________________
                                  playing surface


    In legacy versions of the model, the contact point was described by two normalized
    parameters, (a, b), where:

        - a: Horizontal (side) offset from the ball’s center (with -1 corresponding to
          the rightmost contact and +1 to the leftmost).
        - b: Vertical (top/bottom) offset from the ball’s center (with -1 corresponding
          to the bottom- most contact and +1 to the topmost).

    However, when the cue tip is modeled with a nonzero radius, the cue’s tip center
    does not coincide with the actual contact point on the ball’s surface. To account
    for the finite cue tip radius, the contact point is derived from the tip center
    offset by scaling:

        (a, b) = (a, b)_tip_center / (1 + tip_radius/R)

    This conversion is not made here. :attr:`pooltool.objects.Cue.a` and
    :attr:`pooltool.objects.Cue.b` already describe the contact point, and callers that
    position the cue by its tip center, such as the interface, convert with
    :func:`pooltool.physics.utils.tip_contact_offset`. The effective contact point Q
    passed to this function is that (a, b) contact offset completed to a point on the
    ball's surface and rotated by the cue elevation into the ball frame.

    Args:
        m:
            ball mass
        M:
            cue mass
        R:
            ball radius
        V0:
            What initial velocity does the cue strike the ball?
        phi:
            The direction you strike the ball in relation to the bottom cushion
        theta:
            How elevated is the cue from the playing surface, in degrees?
        Q:
            A 3-element vector ``[a, c, b]`` giving the contact point on the ball's
            surface relative to the ball's center, in units of length, where ``a`` is
            the sideways offset, ``b`` the vertical offset, and ``c`` the offset along
            the shot direction.
    """

    phi *= np.pi / 180
    theta *= np.pi / 180

    # Moment of inertia over mass
    I_m = 2 / 5 * R**2

    a, c, b = Q[:]

    numerator = 2 * V0
    temp = (
        a**2
        + (b * np.cos(theta)) ** 2
        + (c * np.sin(theta)) ** 2
        - 2 * b * c * np.cos(theta) * np.sin(theta)
    )
    denominator = 1 + m / M + temp / I_m
    v = numerator / denominator

    v_B = -v * np.array([0, np.cos(theta), np.sin(theta)])

    vec_x = -c * np.sin(theta) + b * np.cos(theta)
    vec_y = a * np.sin(theta)
    vec_z = -a * np.cos(theta)

    vec = np.array([vec_x, vec_y, vec_z])
    w_B = v / I_m * vec

    # Rotate to table reference
    rot_angle = phi + np.pi / 2
    v_T = ptmath.coordinate_rotation(v_B, rot_angle)
    w_T = ptmath.coordinate_rotation(w_B, rot_angle)

    return v_T, w_T


@attrs.define
class InstantaneousPoint3D(CoreStickBallCollision):
    """Instantaneous and point-like stick-ball interaction

    This collision assumes the stick-ball interaction is instantaneous and point-like.

    Note:
        - A derivation of this model can be found in Dr. Dave Billiard's technical proof
          A-30 (https://billiards.colostate.edu/technical_proofs/new/TP_A-30.pdf)

    Additionally, a deflection (squirt) angle is calculated via
    :mod:`pooltool.physics.resolve.stick_ball.squirt`.

    Attributes:
        english_throttle:
            This modulates the amount of spin that is generated from a cue strike, where
            english_throttle < 1 produces less spin than the model's default, and
            english_throttle > 1 produces more.
        squirt_throttle:
            Scales the calculated squirt (deflection) angle. Set to 0.0 to turn off
            squirt.
    """

    english_throttle: float = 1.0
    squirt_throttle: float = 1.0

    model: StickBallModel = attrs.field(
        default=StickBallModel.INSTANTANEOUS_POINT_3D, init=False, repr=False
    )
    dim: Dim = attrs.field(default=Dim.THREE, init=False, repr=False)

    def solve(self, cue: Cue, ball: Ball) -> tuple[Cue, Ball]:
        # Transform contact point Q from cue frame to ball frame
        # ball_Q represents the point Q_cue after a passive coordinate frame rotation by theta around the x-axis
        # cue_Q = [cue_a, cue_c, cue_b]
        # ball_Q = [ball_a, ball_c, ball_b]
        # FIXME: use a common rotation function
        theta_rad = cue.theta * np.pi / 180
        cue_c = np.sqrt(1.0 - cue.a**2 - cue.b**2)
        ball_a = cue.a
        ball_c = np.cos(theta_rad) * cue_c - np.sin(theta_rad) * cue.b
        ball_b = np.sin(theta_rad) * cue_c + np.cos(theta_rad) * cue.b

        v, w = cue_strike(
            ball.params.m,
            cue.specs.M,
            ball.params.R,
            cue.V0,
            cue.phi,
            cue.theta,
            ball.params.R * np.array([ball_a, ball_c, ball_b]),
        )

        alpha = get_squirt_angle(
            ball.params.m,
            cue.specs.end_mass,
            ball_a,
            self.squirt_throttle,
        )
        v = coordinate_rotation(v, alpha)

        rvw = np.array([ball.state.rvw[0], v, w * self.english_throttle])
        s = final_ball_motion_state(rvw, ball.params.R)

        ball.state = BallState(rvw, s)

        return cue, ball


@attrs.define
class InstantaneousPoint2D(InstantaneousPoint3D):
    """Instantaneous and point-like stick-ball interaction (2D)

    For details see :class:`InstantaneousPoint3D`.
    """

    model: StickBallModel = attrs.field(
        default=StickBallModel.INSTANTANEOUS_POINT_2D, init=False, repr=False
    )
    dim: Dim = attrs.field(default=Dim.BOTH, init=False, repr=False)

    def solve(self, cue: Cue, ball: Ball) -> tuple[Cue, Ball]:
        cue, ball = super().solve(cue, ball)
        ball.state.rvw[1, 2] = 0.0
        ball.state.s = final_ball_motion_state(ball.state.rvw, ball.params.R)
        return cue, ball

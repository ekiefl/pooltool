from collections.abc import Callable
from math import sqrt

import numpy as np
import scipy.spatial.transform as sp_tf
from numba import jit
from numpy.typing import NDArray

import pooltool.constants as const


def solve_transcendental(
    f: Callable[[float], float],
    a: float,
    b: float,
    tol: float = 1e-5,
    max_iter: int = 100,
) -> float:
    """Solve transcendental equation f(x) = 0 in interval [a, b] using bisection method

    Args:
        f:
            A function representing the transcendental equation.
        a:
            The lower bound of the interval.
        b:
            The upper bound of the interval.
        tol:
            The tolerance level for the solution. The function stops when the absolute
            difference between the upper and lower bounds is less than tol.
        max_iter:
            The maximum number of iterations to perform.

    Returns:
        The approximate root of f within the interval [a, b]. If max_iter is reached
        before the tolerance is met, the latest midpoint is returned.

    Raises:
        ValueError:
            If f(a) and f(b) have the same sign, indicating no root within the interval.
    """
    if f(a) * f(b) >= 0:
        raise ValueError("Function must have opposite signs at the interval endpoints")

    c = (a + b) / 2
    for _ in range(max_iter):
        c = (a + b) / 2
        if f(c) == 0 or (b - a) / 2 < tol:
            return c

        if f(c) * f(a) < 0:
            b = c
        else:
            a = c

    return c


def convert_2D_to_3D(array: NDArray[np.float64]) -> NDArray[np.float64]:
    """Convert a 2D vector to a 3D vector, setting z=0"""
    return np.pad(array, (0, 1), "constant", constant_values=(0,))


def wiggle(x: float, val: float):
    """Vary a float or int x by +- val according to a uniform distribution"""
    return x + val * (2 * np.random.rand() - 1)


def are_points_on_same_side(p1, p2, p3, p4) -> bool:
    """Are points p3, p4 are on the same side of the line formed by points p1 and p2?

    Accepts indexable objects. This is a 2D function, but if higher dimensions are
    provided, that's ok (only the first two dimensions will be used).
    """

    def cross_product_sign(a, b, c):
        """Calculate the sign of the cross product of vectors (a, b) and (a, c)"""
        return (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])

    cp1 = cross_product_sign(p1, p2, p3)
    cp2 = cross_product_sign(p1, p2, p4)

    # If both cross products have the same sign, then p3 and p4 are on the same side
    return cp1 * cp2 >= 0


def find_intersection_2D(
    l1x: float,
    l1y: float,
    l10: float,
    l2x: float,
    l2y: float,
    l20: float,
) -> tuple[float, float]:
    """Find the intersection point of two lines in 2D space

    The lines are defined by their linear equations in the general form:
    (l1x)x + (l1y)y + l10 = 0 and (l2x)x + (l2y)y + l20 = 0.

    Args:
        l1x: The coefficient of x in the first line equation.
        l1y: The coefficient of y in the first line equation.
        l10: The constant term in the first line equation.
        l2x: The coefficient of x in the second line equation.
        l2y: The coefficient of y in the second line equation.
        l20: The constant term in the second line equation.

    Returns:
        A tuple (x, y) representing the intersection point.

    Raises:
        ValueError:
            If the lines are parallel or coincident (no unique intersection).
    """
    if (determinant := l1x * l2y - l2x * l1y) == 0:
        raise ValueError("Lines are parallel or coincident, no unique intersection")

    x = (l1y * l20 - l2y * l10) / determinant
    y = (l2x * l10 - l1x * l20) / determinant

    return x, y


@jit(nopython=True, cache=const.use_numba_cache)
def cross(u: NDArray[np.float64], v: NDArray[np.float64]) -> NDArray[np.float64]:
    """Compute cross product u x v, where u and v are 3-dimensional vectors

    (just-in-time compiled)
    """
    return np.array(
        [
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
        ]
    )


def unit_vector_slow(
    vector: NDArray[np.float64], handle_zero: bool = False
) -> NDArray[np.float64]:
    """Returns the unit vector of the vector.

    "Slow", but supports more than just 3D.

    Args:
        handle_zero:
            If True and vector = <0,0,0>, <0,0,0> is returned.
    """
    if len(vector.shape) > 1:
        norm = np.linalg.norm(vector, axis=1, keepdims=True)
        if handle_zero:
            norm[(norm == 0).all(axis=1), :] = 1
        return vector / norm
    else:
        norm = np.linalg.norm(vector)
        if norm == 0 and handle_zero:
            norm = 1
        return vector / norm


@jit(nopython=True, cache=const.use_numba_cache)
def unit_vector(
    vector: NDArray[np.float64], handle_zero: bool = False
) -> NDArray[np.float64]:
    """Returns the unit vector of the vector (just-in-time compiled)

    Args:
        handle_zero:
            If True and vector = <0,0,0>, <0,0,0> is returned.

    Notes:
        - Only supports 3D (for 2D see unit_vector_slow)
    """
    norm = norm3d(vector)
    if handle_zero and norm == 0.0:
        norm = 1.0
    return vector / norm


_X_AXIS = np.array([1, 0])


@jit(nopython=True, cache=const.use_numba_cache)
def angle(v2: NDArray[np.float64], v1: NDArray[np.float64] = _X_AXIS) -> float:
    """Returns counter-clockwise angle of projections of v1 and v2 onto the x-y plane

    (just-in-time compiled)
    """
    ang = np.arctan2(v2[1], v2[0]) - np.arctan2(v1[1], v1[0])

    if ang < 0:
        return 2 * np.pi + ang

    return ang


def angle_between_vectors(a: NDArray[np.float64], b: NDArray[np.float64]) -> float:
    """Compute the angle between two 3D vectors in radians.

    Returns:
        The angle between vectors a and b in radians. Can take on values within [0, pi].
    """
    return np.acos(np.dot(a, b) / (norm3d(a) * norm3d(b)))


def rotation_from_vector_to_vector(
    a: NDArray[np.float64], b: NDArray[np.float64]
) -> sp_tf.Rotation:
    """Compute the rotation that transforms vector a to vector b.

    Returns:
        A scipy Rotation object representing the rotation from a to b.
    """
    angle = angle_between_vectors(a, b)
    axis = unit_vector(cross(a, b))
    return sp_tf.Rotation.from_rotvec(axis * angle)


@jit(nopython=True, cache=const.use_numba_cache)
def rotation_matrix_from_vector_to_vector(
    a: NDArray[np.float64], b: NDArray[np.float64]
) -> NDArray[np.float64]:
    """Compute the rotation matrix that rotates vector a onto vector b

    (just-in-time compiled)

    Uses Rodrigues' formula with the sine and cosine of the rotation angle taken
    directly from the cross and dot products, which stays accurate for arbitrarily
    small angles where an arccos-based angle loses precision.

    The inverse rotation is the transpose of the returned matrix. Antiparallel
    vectors yield a 180 degree rotation about an axis perpendicular to a.

    Args:
        a: Initial 3D vector
        b: Target 3D vector

    Returns:
        A 3x3 rotation matrix such that ``m @ a`` is parallel to ``b``.
    """
    norm_product = norm3d(a) * norm3d(b)
    v = cross(a, b)
    v_norm = norm3d(v)
    c = (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / norm_product
    if v_norm == 0.0:
        if c > 0.0:
            return np.eye(3)
        k = _perpendicular_vector(a)
        k = k / norm3d(k)
        s = 0.0
        c = -1.0
    else:
        k = v / v_norm
        s = v_norm / norm_product
    t = 1.0 - c
    m = np.empty((3, 3))
    m[0, 0] = c + t * k[0] * k[0]
    m[0, 1] = t * k[0] * k[1] - s * k[2]
    m[0, 2] = t * k[0] * k[2] + s * k[1]
    m[1, 0] = t * k[0] * k[1] + s * k[2]
    m[1, 1] = c + t * k[1] * k[1]
    m[1, 2] = t * k[1] * k[2] - s * k[0]
    m[2, 0] = t * k[0] * k[2] - s * k[1]
    m[2, 1] = t * k[1] * k[2] + s * k[0]
    m[2, 2] = c + t * k[2] * k[2]
    return m


@jit(nopython=True, cache=const.use_numba_cache)
def _perpendicular_vector(v: NDArray[np.float64]) -> NDArray[np.float64]:
    """Return a nonzero vector perpendicular to v

    (just-in-time compiled)

    Crosses v with the coordinate axis it is least aligned with.
    """
    i = np.argmin(np.abs(v))
    e = np.zeros(3)
    e[i] = 1.0
    return cross(v, e)


@jit(nopython=True, cache=const.use_numba_cache)
def rotate_vector(
    m: NDArray[np.float64], v: NDArray[np.float64]
) -> NDArray[np.float64]:
    """Apply rotation matrix m to a single 3D vector

    (just-in-time compiled)
    """
    out = np.empty(3)
    for r in range(3):
        out[r] = m[r, 0] * v[0] + m[r, 1] * v[1] + m[r, 2] * v[2]
    return out


@jit(nopython=True, cache=const.use_numba_cache)
def rotate_vectors(
    m: NDArray[np.float64], vectors: NDArray[np.float64]
) -> NDArray[np.float64]:
    """Apply rotation matrix m to each row of an (N, 3) array of vectors

    (just-in-time compiled)
    """
    out = np.empty_like(vectors)
    for i in range(vectors.shape[0]):
        for r in range(3):
            out[i, r] = (
                m[r, 0] * vectors[i, 0]
                + m[r, 1] * vectors[i, 1]
                + m[r, 2] * vectors[i, 2]
            )
    return out


@jit(nopython=True, cache=const.use_numba_cache)
def coordinate_rotation(v: NDArray[np.float64], phi: float) -> NDArray[np.float64]:
    """Rotate a vector (or matrix of column vectors) about the z-axis by phi radians

    FIXME: Generalize to 3D. This only rotates about the z-axis.

    (just-in-time compiled)
    """
    cos_phi = np.cos(phi)
    sin_phi = np.sin(phi)
    rotation = np.zeros((3, 3), np.float64)
    rotation[0, 0] = cos_phi
    rotation[0, 1] = -sin_phi
    rotation[1, 0] = sin_phi
    rotation[1, 1] = cos_phi
    rotation[2, 2] = 1

    return np.dot(rotation, v)


@jit(nopython=True, cache=const.use_numba_cache)
def decompose_normal_tangent(
    v: NDArray[np.float64], n: NDArray[np.float64], flip_tangent_direction: bool = False
) -> tuple[float, float, NDArray[np.float64]]:
    """Decomposes a vector into normal and tangent components given the unit normal direction

    Returns:
        Tuple of decomposed components and directions, ``(v_n, v_t, t)``.
        ``v_n`` is the signed component in the normal direction,
        ``v_t`` is the signed component in the tangent component, and
        ``t`` is the unit tangent direction. The unit normal direction
        isn't returned, since it's passed as an argument.
    """
    v_n = np.dot(n, v)
    n_cross_v = cross(n, v)
    v_t = norm3d(n_cross_v)
    if flip_tangent_direction:
        v_t = -v_t
    t = cross(n_cross_v, n) / v_t if v_t != 0 else np.zeros(3)
    return v_n, v_t, t


@jit(nopython=True, cache=const.use_numba_cache)
def point_on_line_closest_to_point(
    p1: NDArray[np.float64], p2: NDArray[np.float64], p0: NDArray[np.float64]
) -> NDArray[np.float64]:
    """Returns point on line defined by points p1 and p2 closest to the point p0

    Equations from https://mathworld.wolfram.com/Point-LineDistance3-Dimensional.html
    """
    diff = p2 - p1
    t = -np.dot(p1 - p0, diff) / np.dot(diff, diff)
    return p1 + diff * t


@jit(nopython=True, cache=const.use_numba_cache)
def squared_norm3d(vec: NDArray[np.float64]) -> float:
    """Calculate the squared norm of a 3D vector"""
    return vec[0] * vec[0] + vec[1] * vec[1] + vec[2] * vec[2]


@jit(nopython=True, cache=const.use_numba_cache)
def norm3d(vec: NDArray[np.float64]) -> float:
    """Calculate the norm of a 3D vector

    This is ~10x faster than np.linalg.norm

    >>> import numpy as np
    >>> from pooltool.ptmath import *
    >>> vec = np.random.rand(3)
    >>> norm3d(vec)
    >>> %timeit np.linalg.norm(vec)
    >>> %timeit norm3d(vec)
    2.65 µs ± 63 ns per loop (mean ± std. dev. of 7 runs, 100,000 loops each)
    241 ns ± 2.57 ns per loop (mean ± std. dev. of 7 runs, 1,000,000 loops each)
    """
    return sqrt(squared_norm3d(vec))


@jit(nopython=True, cache=const.use_numba_cache)
def squared_norm2d(vec: NDArray[np.float64]) -> float:
    """Calculate the squared norm of a 2D vector"""
    return vec[0] * vec[0] + vec[1] * vec[1]


@jit(nopython=True, cache=const.use_numba_cache)
def norm2d(vec: NDArray[np.float64]) -> float:
    """Calculate the norm of a 2D vector

    This is faster than np.linalg.norm
    """
    return sqrt(squared_norm2d(vec))


def is_overlapping(
    rvw1: NDArray[np.float64],
    rvw2: NDArray[np.float64],
    R1: float,
    R2: float,
    min_spacer: float = 0.0,
) -> bool:
    return norm3d(rvw1[0] - rvw2[0]) < (R1 + R2 + min_spacer)


@jit(nopython=True, cache=const.use_numba_cache)
def is_approaching(rvw1: NDArray[np.float64], rvw2: NDArray[np.float64]) -> bool:
    """Whether two ball centers are moving toward each other.

    True when the relative velocity has a component against the separation vector.
    Together with :func:`is_overlapping` this distinguishes a contact that is a
    collision from one whose collision has already been resolved.
    """
    closing = 0.0
    for k in range(3):
        closing += (rvw2[0, k] - rvw1[0, k]) * (rvw2[1, k] - rvw1[1, k])
    return closing < 0.0

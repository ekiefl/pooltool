import numpy as np
from numba import jit
from numpy.typing import NDArray

from pooltool import constants as const

ABS_OR_REL_CUTOFF = 1e-3
"""Real-component magnitude above which ``ATOL`` judges realness, below which ``RTOL`` does."""

RTOL = 1e-3
"""Largest imaginary-to-real ratio for a small root to count as real."""

ATOL = 1e-9
"""Largest imaginary magnitude for a large root to count as real."""


@jit(nopython=True, cache=const.use_numba_cache)
def is_real_number(
    number: np.complex128,
    abs_or_rel_cutoff: float,
    rtol: float,
    atol: float,
) -> np.bool:
    imag_mag = abs(number.imag)
    real_mag = abs(number.real)
    if real_mag > abs_or_rel_cutoff:
        return imag_mag < atol
    elif real_mag > 0:
        return (imag_mag / real_mag) < rtol
    return imag_mag == 0.0


@jit(nopython=True, cache=const.use_numba_cache)
def get_real_positive_smallest_root(
    roots: NDArray[np.complex128],
    abs_or_rel_cutoff: float,
    rtol: float,
    atol: float,
) -> float:
    """Returns the smallest positive and real root from a set of roots.

    Args:
        roots:
            A 1D array of n polynomial roots.
        abs_or_rel_cutoff:
            The criteria for a root being real depends on the magnitude of its real
            component. If it's large, we require the imaginary component to be less than
            atol in absolute terms. But when the real component is small, we require the
            imaginary component be less than a fraction, rtol, of the real component.
            abs_or_rel_cutoff defines a threshold for the magnitude of the real
            component, above which atol is used and below which rtol is used.
        atol:
            A root r (with abs(r.real) >= abs_or_rel_cutoff) is considered real if
            abs(r.imag) < atol.
        rtol:
            A root r (with abs(r.real) < abs_or_rel_cutoff) is considered real if
            abs(r.imag) / abs(r.real) < rtol. And in the special case when r.real == 0,
            the root is considered real if r.imag == 0, too.

    Returns:
        The smallest root that is real and positive. If no such root exists (e.g. all
        roots are complex or negative), then `np.inf` is returned.
    """
    min_root = np.inf

    for i in range(len(roots)):
        root = roots[i]
        root_real = root.real

        if root_real < 0.0:
            continue

        if is_real_number(root, abs_or_rel_cutoff, rtol, atol) and root_real < min_root:
            min_root = root_real

    return min_root


@jit(nopython=True, cache=const.use_numba_cache)
def get_real_smallest_magnitude_root(
    roots: NDArray[np.complex128],
    abs_or_rel_cutoff: float,
    rtol: float,
    atol: float,
) -> float:
    """Returns the real root with smallest magnitude (closest to zero) from a set of roots.

    Args:
        roots:
            A 1D array of n polynomial roots.
        abs_or_rel_cutoff:
            See :func:`get_real_positive_smallest_root`.
        atol:
            See :func:`get_real_positive_smallest_root`.
        rtol:
            See :func:`get_real_positive_smallest_root`.

    Returns:
        The real root with smallest absolute value. If no real root exists, returns
        ``np.inf``.
    """
    min_root = np.inf
    min_mag = np.inf

    for i in range(len(roots)):
        root = roots[i]
        real_mag = abs(root.real)

        if is_real_number(root, abs_or_rel_cutoff, rtol, atol) and real_mag < min_mag:
            min_root = root.real
            min_mag = real_mag

    return min_root


@jit(nopython=True, cache=const.use_numba_cache)
def get_real_positive_smallest_roots(
    roots: NDArray[np.complex128],
    abs_or_rel_cutoff: float,
    rtol: float,
    atol: float,
) -> NDArray[np.float64]:
    """Returns the smallest positive and real root for each set of roots.

    Args:
        roots:
            A mxn array of polynomial root solutions, where m is the number of equations
            and n is the order of the polynomial.
        abs_or_rel_cutoff:
            The criteria for a root being real depends on the magnitude of its real
            component. If it's large, we require the imaginary component to be less than
            atol in absolute terms. But when the real component is small, we require the
            imaginary component be less than a fraction, rtol, of the real component.
            abs_or_rel_cutoff defines a threshold for the magnitude of the real
            component, above which atol is used and below which rtol is used.
        atol:
            A root r (with abs(r.real) >= abs_or_rel_cutoff) is considered real if
            abs(r.imag) < atol.
        rtol:
            A root r (with abs(r.real) < abs_or_rel_cutoff) is considered real if
            abs(r.imag) / abs(r.real) < rtol. And in the special case when r.real == 0,
            the root is considered real if r.imag == 0, too.

    Returns:
            An array of shape m. Each value is the smallest root that is real and
            positive. If no such root exists (e.g. all roots are complex), then
            `np.inf` is used.
    """
    num_sets = roots.shape[0]
    result = np.empty(num_sets, dtype=np.float64)

    for i in range(num_sets):
        result[i] = get_real_positive_smallest_root(
            roots[i, :], abs_or_rel_cutoff, rtol, atol
        )

    return result

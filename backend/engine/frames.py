"""
ACM Physics Engine — Reference Frame Conversions
ECI (Earth-Centered Inertial) ↔ RTN (Radial-Transverse-Normal)

RTN frame definition:
  R — Radial unit vector: r̂ = r / |r|
  N — Normal unit vector: n̂ = (r × v) / |r × v|   (orbit plane normal)
  T — Transverse unit vector: T̂ = N̂ × R̂             (completes right-hand triad)

This is the standard RSW/RTN frame used for maneuver planning.
"""

import numpy as np


def eci_to_rtn_matrix(r: np.ndarray, v: np.ndarray) -> np.ndarray:
    """
    Compute the 3×3 rotation matrix Q from ECI to RTN frame.
    Q maps an ECI vector to RTN components: v_RTN = Q @ v_ECI

    Args:
        r: ECI position vector (km)
        v: ECI velocity vector (km/s)

    Returns:
        Q: (3, 3) rotation matrix (rows = R, T, N unit vectors)
    """
    R_hat = r / np.linalg.norm(r)
    h = np.cross(r, v)                   # Angular momentum vector
    N_hat = h / np.linalg.norm(h)        # Normal = h / |h|
    T_hat = np.cross(N_hat, R_hat)       # Transverse = N × R

    # Each row is a unit vector expressed in ECI
    Q = np.array([R_hat, T_hat, N_hat])
    return Q


def deltav_rtn_to_eci(
    dv_rtn: np.ndarray,
    r: np.ndarray,
    v: np.ndarray
) -> np.ndarray:
    """
    Convert a Δv vector from RTN frame to ECI frame.

    Args:
        dv_rtn: [Δv_R, Δv_T, Δv_N] in km/s (RTN components)
        r:      ECI position vector (km)
        v:      ECI velocity vector (km/s)

    Returns:
        dv_eci: [Δvx, Δvy, Δvz] in km/s (ECI components)
    """
    Q = eci_to_rtn_matrix(r, v)
    # Q transforms ECI→RTN, so Q.T transforms RTN→ECI
    return Q.T @ dv_rtn


def deltav_eci_to_rtn(
    dv_eci: np.ndarray,
    r: np.ndarray,
    v: np.ndarray
) -> np.ndarray:
    """
    Convert a Δv vector from ECI frame to RTN frame.

    Args:
        dv_eci: [Δvx, Δvy, Δvz] in km/s (ECI components)
        r:      ECI position vector (km)
        v:      ECI velocity vector (km/s)

    Returns:
        dv_rtn: [Δv_R, Δv_T, Δv_N] in km/s (RTN components)
    """
    Q = eci_to_rtn_matrix(r, v)
    return Q @ dv_eci

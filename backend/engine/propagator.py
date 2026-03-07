"""
ACM Physics Engine — Orbital Propagator
RK4 integrator with J2 perturbation for high-fidelity orbit propagation.

Physical constants (km-based):
  μ   = 398600.4418 km³/s²  (Earth gravitational parameter)
  RE  = 6378.137  km         (Earth equatorial radius)
  J2  = 1.08263e-3           (Earth oblateness coefficient)
"""

import numpy as np
from typing import Tuple

# ─── CONSTANTS ────────────────────────────────────────────────────────────────
MU: float = 398600.4418       # km³/s²
RE: float = 6378.137          # km
J2: float = 1.08263e-3        # dimensionless
DEFAULT_DT: float = 60.0      # seconds — integration step


# ─── J2 ACCELERATION ──────────────────────────────────────────────────────────
def _j2_accel(r: np.ndarray) -> np.ndarray:
    """
    Compute J2 oblateness perturbation acceleration in ECI frame.

    a_J2 = (3/2) * J2 * μ * RE² / |r|⁵  ×  [x(5z²/r²-1), y(5z²/r²-1), z(5z²/r²-3)]
    """
    x, y, z = r
    r_norm = np.linalg.norm(r)
    factor = (3.0 / 2.0) * J2 * MU * RE**2 / r_norm**5
    z_ratio = (z / r_norm) ** 2

    ax = factor * x * (5.0 * z_ratio - 1.0)
    ay = factor * y * (5.0 * z_ratio - 1.0)
    az = factor * z * (5.0 * z_ratio - 3.0)
    return np.array([ax, ay, az])


def _gravity(r: np.ndarray) -> np.ndarray:
    """Full gravitational acceleration: two-body + J2 perturbation."""
    r_norm = np.linalg.norm(r)
    a_2body = -MU / r_norm**3 * r
    a_j2 = _j2_accel(r)
    return a_2body + a_j2


# ─── RK4 INTEGRATION ─────────────────────────────────────────────────────────
def _derivatives(state: np.ndarray) -> np.ndarray:
    """State derivative: [vx,vy,vz, ax,ay,az] from [x,y,z, vx,vy,vz]."""
    r = state[:3]
    v = state[3:]
    a = _gravity(r)
    return np.concatenate([v, a])


def rk4_step(state: np.ndarray, dt: float) -> np.ndarray:
    """
    Single RK4 integration step.

    Args:
        state: [x, y, z, vx, vy, vz] in km, km/s
        dt:    time step in seconds
    Returns:
        propagated state vector
    """
    k1 = _derivatives(state)
    k2 = _derivatives(state + 0.5 * dt * k1)
    k3 = _derivatives(state + 0.5 * dt * k2)
    k4 = _derivatives(state + dt * k3)
    return state + (dt / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)


def propagate(
    state: np.ndarray,
    duration: float,
    dt: float = DEFAULT_DT
) -> np.ndarray:
    """
    Propagate a state vector forward in time using RK4 + J2.

    Args:
        state:    initial [x, y, z, vx, vy, vz] in km, km/s
        duration: total propagation time in seconds
        dt:       integration step in seconds (default 60 s)
    Returns:
        final state vector after duration seconds
    """
    current = state.copy()
    t = 0.0
    while t < duration:
        step = min(dt, duration - t)
        current = rk4_step(current, step)
        t += step
    return current


def propagate_trajectory(
    state: np.ndarray,
    duration: float,
    dt: float = DEFAULT_DT
) -> np.ndarray:
    """
    Propagate and return the full trajectory as an array of states.

    Returns:
        trajectory: shape (N+1, 6) array including initial state
    """
    states = [state.copy()]
    current = state.copy()
    t = 0.0
    while t < duration - 1e-9:
        step = min(dt, duration - t)
        current = rk4_step(current, step)
        states.append(current.copy())
        t += step
    return np.array(states)


def eci_to_geodetic(r: np.ndarray) -> Tuple[float, float, float]:
    """
    Convert ECI position to geodetic (latitude, longitude, altitude).
    Simplified spherical Earth — sufficient for ground-track visualization.

    Returns:
        (lat_deg, lon_deg, alt_km)
    """
    x, y, z = r
    r_norm = np.linalg.norm(r)
    lat = np.degrees(np.arcsin(z / r_norm))
    lon = np.degrees(np.arctan2(y, x))
    alt = r_norm - RE
    return lat, lon, alt


def orbital_period(state: np.ndarray) -> float:
    """Compute Keplerian orbital period from state vector (seconds)."""
    r = np.linalg.norm(state[:3])
    v = np.linalg.norm(state[3:])
    energy = v**2 / 2.0 - MU / r
    a = -MU / (2.0 * energy)
    return 2.0 * np.pi * np.sqrt(a**3 / MU)

"""
ACM Physics Engine — Propulsion Model
Tsiolkovsky rocket equation with cooldown enforcement.

Constants (from problem statement):
  Dry mass  = 500 kg
  Fuel init = 50 kg
  Total mass = 550 kg
  Isp       = 300 s
  g0        = 9.80665 m/s²
  Max |Δv|  ≤ 15 m/s (= 0.015 km/s) per burn
  Cooldown  = 600 s between burns
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Tuple

# ─── CONSTANTS ────────────────────────────────────────────────────────────────
M_DRY: float    = 500.0     # kg
M_FUEL_INIT: float = 50.0   # kg
M_TOTAL_INIT: float = 550.0 # kg
ISP: float      = 300.0     # s
G0: float       = 9.80665   # m/s²
MAX_DV: float   = 0.015     # km/s  (15 m/s)
COOLDOWN_S: float = 600.0   # seconds

# Effective exhaust velocity (km/s)
VEX: float = ISP * G0 / 1000.0   # = 2.94199 km/s


def compute_fuel_consumption(current_mass: float, dv_km_s: float) -> float:
    """
    Tsiolkovsky rocket equation.

    Δm = m_current × (1 − exp(−|Δv| / (Isp × g0)))

    Args:
        current_mass: current satellite total mass (kg)
        dv_km_s:      |Δv| in km/s

    Returns:
        fuel_consumed_kg (positive value)
    """
    return current_mass * (1.0 - np.exp(-abs(dv_km_s) / VEX))


@dataclass
class PropulsionState:
    """Mutable propulsion state for a satellite."""
    fuel_kg: float = M_FUEL_INIT
    last_burn_time: float = -COOLDOWN_S  # Allow immediate first burn
    total_dv_used: float = 0.0           # km/s total Δv consumed
    burns_executed: int = 0

    @property
    def current_mass(self) -> float:
        return M_DRY + self.fuel_kg

    @property
    def fuel_percent(self) -> float:
        return 100.0 * self.fuel_kg / M_FUEL_INIT

    def is_depleted(self) -> bool:
        return self.fuel_kg <= 0.01  # < 10 g remaining

    def is_on_cooldown(self, sim_time: float) -> bool:
        return (sim_time - self.last_burn_time) < COOLDOWN_S


def apply_burn(
    prop: PropulsionState,
    dv_km_s: float,
    sim_time: float,
) -> Tuple[bool, str, float]:
    """
    Attempt to apply a thruster burn to the propulsion state.

    Enforces:
      • Cooldown: 600 s between burns
      • Depletion: no burn if fuel exhausted
      • Max Δv:   clip to 15 m/s if exceeded

    Args:
        prop:     PropulsionState (mutated in place on success)
        dv_km_s:  requested |Δv| in km/s
        sim_time: current simulation time in seconds

    Returns:
        (success: bool, reason: str, fuel_consumed_kg: float)
    """
    if prop.is_depleted():
        return False, "FUEL_DEPLETED", 0.0

    if prop.is_on_cooldown(sim_time):
        remaining = COOLDOWN_S - (sim_time - prop.last_burn_time)
        return False, f"COOLDOWN_{remaining:.0f}S_REMAINING", 0.0

    # Clamp to max allowed Δv
    dv_clamped = min(abs(dv_km_s), MAX_DV)

    dm = compute_fuel_consumption(prop.current_mass, dv_clamped)
    dm = min(dm, prop.fuel_kg)  # Can't consume more fuel than available

    prop.fuel_kg -= dm
    prop.last_burn_time = sim_time
    prop.total_dv_used += dv_clamped
    prop.burns_executed += 1

    return True, "OK", dm

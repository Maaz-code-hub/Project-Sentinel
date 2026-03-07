"""
ACM Physics Engine — Maneuver Planner
RTN-frame collision avoidance maneuver optimization.

Strategy:
  1. For each high-risk conjunction, plan a maneuver to increase miss distance
  2. Transverse (T) burns are most fuel-efficient for LEO conjunctions
  3. Use scipy.optimize SLSQP to minimize |Δv| s.t. post-maneuver miss > 0.5 km
  4. After conjunction clearance, plan a station-keeping recovery burn

References:
  - Alfano (2005) collision avoidance maneuver planning
  - Schaub & Junkins "Analytical Mechanics of Space Systems"
"""

import numpy as np
from scipy.optimize import minimize
from dataclasses import dataclass
from typing import List, Optional
from engine.propagator import propagate
from engine.frames import deltav_rtn_to_eci, deltav_eci_to_rtn
from engine.propulsion import PropulsionState, apply_burn, compute_fuel_consumption, MAX_DV, COOLDOWN_S
from engine.collision import ConjunctionEvent, ConjunctionScreener

# ─── CONSTANTS ────────────────────────────────────────────────────────────────
SAFETY_MARGIN_KM: float = 0.5      # Desired post-maneuver miss distance (km)
MANEUVER_LEAD_S: float = 1800.0    # Fire maneuver 30 min before TCA
MIN_TCA_S: float = 300.0           # Don't plan if TCA < 5 min away


@dataclass
class PlannedManeuver:
    """A single planned thruster burn."""
    burn_id: str
    satellite_id: str
    burn_time_s: float          # absolute simulation time for the burn (s)
    delta_v_rtn: np.ndarray     # [Δv_R, Δv_T, Δv_N] in km/s
    delta_v_eci: np.ndarray     # [Δvx, Δvy, Δvz] in km/s
    purpose: str                # "EVASION" | "RECOVERY" | "MANUAL"
    fuel_cost_kg: float = 0.0
    status: str = "PENDING"     # PENDING | EXECUTED | CANCELLED

    def to_dict(self) -> dict:
        dv_ms = float(np.linalg.norm(self.delta_v_rtn)) * 1000
        return {
            "burn_id": self.burn_id,
            "satellite_id": self.satellite_id,
            "burn_time_s": round(self.burn_time_s, 1),
            "delta_v_rtn": {
                "R": round(float(self.delta_v_rtn[0]) * 1000, 4),  # m/s
                "T": round(float(self.delta_v_rtn[1]) * 1000, 4),
                "N": round(float(self.delta_v_rtn[2]) * 1000, 4),
            },
            "dv_magnitude_ms": round(dv_ms, 4),
            "purpose": self.purpose,
            "fuel_cost_kg": round(self.fuel_cost_kg, 4),
            "status": self.status,
        }


def _simulate_miss_distance(
    sat_state: np.ndarray,
    deb_pos_at_tca: np.ndarray,
    delta_v_rtn: np.ndarray,
    tca_seconds: float,
) -> float:
    """
    Compute post-maneuver miss distance at TCA.

    Applies Δv_RTN to satellite velocity, then propagates to TCA
    and computes distance from debris position.
    """
    r = sat_state[:3]
    v = sat_state[3:]
    dv_eci = deltav_rtn_to_eci(delta_v_rtn, r, v)
    new_state = sat_state.copy()
    new_state[3:] += dv_eci
    sat_at_tca = propagate(new_state, tca_seconds)
    return float(np.linalg.norm(sat_at_tca[:3] - deb_pos_at_tca))


def plan_evasion_maneuver(
    satellite_id: str,
    sat_state: np.ndarray,
    event: ConjunctionEvent,
    prop_state: PropulsionState,
    sim_time: float,
    burn_id_counter: int = 0,
) -> Optional[PlannedManeuver]:
    """
    Plan a fuel-optimal collision avoidance maneuver for a given conjunction.

    Uses SLSQP to minimize |Δv_RTN| subject to:
      post-maneuver miss distance ≥ SAFETY_MARGIN_KM (0.5 km)

    Falls back to radial burn if transverse optimization fails.
    """
    if event.tca_seconds < MIN_TCA_S:
        return None  # Too close to TCA to act
    if prop_state.is_depleted():
        return None
    if prop_state.is_on_cooldown(sim_time):
        return None

    def objective(dv_rtn_arr):
        return np.linalg.norm(dv_rtn_arr)

    def constraint_miss(dv_rtn_arr):
        miss = _simulate_miss_distance(
            sat_state, event.deb_pos_tca, dv_rtn_arr, event.tca_seconds
        )
        return miss - SAFETY_MARGIN_KM  # must be >= 0

    # Initial guess: 5 m/s transverse burn (most efficient for LEO)
    x0 = np.array([0.0, 0.005, 0.0])  # km/s

    bounds = [(-MAX_DV, MAX_DV)] * 3

    result = minimize(
        objective,
        x0,
        method="SLSQP",
        bounds=bounds,
        constraints={"type": "ineq", "fun": constraint_miss},
        options={"maxiter": 200, "ftol": 1e-8},
    )

    # Fallback: radial burn if transverse failed
    if not result.success or _simulate_miss_distance(
        sat_state, event.deb_pos_tca, result.x, event.tca_seconds
    ) < SAFETY_MARGIN_KM:
        x0_fallback = np.array([0.010, 0.0, 0.0])
        result = minimize(
            objective,
            x0_fallback,
            method="SLSQP",
            bounds=bounds,
            constraints={"type": "ineq", "fun": constraint_miss},
            options={"maxiter": 100},
        )

    dv_rtn = np.array(result.x)
    dv_mag = float(np.linalg.norm(dv_rtn))

    if dv_mag < 1e-6:
        return None

    dv_eci = deltav_rtn_to_eci(dv_rtn, sat_state[:3], sat_state[3:])
    fuel_cost = compute_fuel_consumption(prop_state.current_mass, dv_mag)
    burn_time = max(0.0, event.tca_seconds - MANEUVER_LEAD_S)

    return PlannedManeuver(
        burn_id=f"EVASION_BURN_{burn_id_counter}",
        satellite_id=satellite_id,
        burn_time_s=sim_time + burn_time,
        delta_v_rtn=dv_rtn,
        delta_v_eci=dv_eci,
        purpose="EVASION",
        fuel_cost_kg=fuel_cost,
        status="PENDING",
    )


def plan_recovery_maneuver(
    satellite_id: str,
    sat_state: np.ndarray,
    nominal_state: np.ndarray,
    prop_state: PropulsionState,
    sim_time: float,
    burn_id_counter: int = 0,
) -> Optional[PlannedManeuver]:
    """
    Plan a station-keeping recovery burn to return to the nominal orbital slot.

    Computes velocity correction to match nominal orbit, clipped to MAX_DV.
    """
    if prop_state.is_depleted():
        return None

    dv_eci = nominal_state[3:] - sat_state[3:]
    dv_mag = float(np.linalg.norm(dv_eci))

    if dv_mag < 1e-5:
        return None  # Already on slot

    if dv_mag > MAX_DV:
        dv_eci = dv_eci * (MAX_DV / dv_mag)
        dv_mag = MAX_DV

    dv_rtn = deltav_eci_to_rtn(dv_eci, sat_state[:3], sat_state[3:])
    fuel_cost = compute_fuel_consumption(prop_state.current_mass, dv_mag)

    return PlannedManeuver(
        burn_id=f"RECOVERY_BURN_{burn_id_counter}",
        satellite_id=satellite_id,
        burn_time_s=sim_time + COOLDOWN_S + 60.0,  # After cooldown
        delta_v_rtn=dv_rtn,
        delta_v_eci=dv_eci,
        purpose="RECOVERY",
        fuel_cost_kg=fuel_cost,
        status="PENDING",
    )


class ManeuverPlanner:
    """
    Autonomous maneuver planning engine.
    Processes conjunction events and generates fuel-optimal maneuver sequences.
    """

    def __init__(self, screener: ConjunctionScreener):
        self.screener = screener
        self._burn_counter: int = 0

    def _next_id(self) -> int:
        self._burn_counter += 1
        return self._burn_counter

    def plan_for_conjunctions(
        self,
        satellites: dict,    # {sat_id: {"state": ndarray, "prop": PropulsionState, "nominal": ndarray}}
        debris: dict,        # {deb_id: ndarray}
        sim_time: float,
    ) -> List[PlannedManeuver]:
        """
        Screen for conjunctions and generate a maneuver plan for each threatened satellite.
        One evasion + one recovery burn per satellite per planning cycle.
        """
        sat_states = {sid: d["state"] for sid, d in satellites.items()}
        events = self.screener.screen(sat_states, debris)

        maneuvers: List[PlannedManeuver] = []
        planned_sats = set()

        for event in events:
            sid = event.satellite_id
            if sid in planned_sats:
                continue

            sat_data = satellites.get(sid)
            if sat_data is None:
                continue

            maneuver = plan_evasion_maneuver(
                satellite_id=sid,
                sat_state=sat_data["state"].copy(),
                event=event,
                prop_state=sat_data["prop"],
                sim_time=sim_time,
                burn_id_counter=self._next_id(),
            )
            if maneuver:
                maneuvers.append(maneuver)
                planned_sats.add(sid)

                # Recovery burn to return to nominal slot
                recovery = plan_recovery_maneuver(
                    satellite_id=sid,
                    sat_state=sat_data["state"].copy(),
                    nominal_state=sat_data["nominal"].copy(),
                    prop_state=sat_data["prop"],
                    sim_time=sim_time,
                    burn_id_counter=self._next_id(),
                )
                if recovery:
                    maneuvers.append(recovery)

        return maneuvers

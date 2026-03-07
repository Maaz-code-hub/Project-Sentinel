"""
ACM Physics Engine — Collision Detection
KD-Tree based conjunction screening for 10,000+ debris objects.

Algorithm:
  1. Pre-screen at coarse threshold (5 km) using KDTree queries — O(N log N)
  2. Refine candidate pairs with fine propagation to find TCA & min distance
  3. Flag conjunctions below 0.1 km (100 m) hard threshold

The time-sampling approach propagates all objects over 24h, builds a KDTree
at each epoch (every 60s), and accumulates collision candidates.
"""

import numpy as np
from scipy.spatial import KDTree
from dataclasses import dataclass
from typing import List, Tuple, Dict, Optional
from engine.propagator import propagate_trajectory, rk4_step

# ─── CONSTANTS ────────────────────────────────────────────────────────────────
CONJUNCTION_THRESHOLD_KM: float = 0.100    # hard threshold (100 m)
COARSE_THRESHOLD_KM: float = 5.0           # KDTree pre-screening radius
LOOKAHEAD_S: float = 86400.0               # 24 hours in seconds
SAMPLE_DT_S: float = 60.0                  # propagation step (1 min)
REFINE_DT_S: float = 10.0                  # refinement step (10 s)
REFINE_WINDOW_S: float = 120.0             # ±2 min around TCA candidate


@dataclass
class ConjunctionEvent:
    """Represents a predicted conjunction between a satellite and debris."""
    satellite_id: str
    debris_id: str
    tca_seconds: float          # time of closest approach from now (s)
    miss_distance_km: float     # minimum separation distance (km)
    sat_pos_tca: np.ndarray     # satellite ECI position at TCA
    deb_pos_tca: np.ndarray     # debris ECI position at TCA
    probability: float          # Pc estimate (simplified Gaussian)
    risk_level: str             # "RED" | "YELLOW" | "GREEN"

    def to_dict(self) -> dict:
        return {
            "satellite_id": self.satellite_id,
            "debris_id": self.debris_id,
            "tca_seconds": round(self.tca_seconds, 1),
            "tca_hours": round(self.tca_seconds / 3600.0, 3),
            "miss_distance_km": round(self.miss_distance_km, 4),
            "probability": round(self.probability, 6),
            "risk_level": self.risk_level,
        }


def _risk_level(miss_km: float) -> str:
    if miss_km < 1.0:
        return "RED"
    elif miss_km < 5.0:
        return "YELLOW"
    else:
        return "GREEN"


def _collision_probability(miss_km: float, combined_sigma_km: float = 0.05) -> float:
    """
    Simplified Gaussian collision probability estimate.
    Pc ≈ exp(-0.5 * (miss/σ)²)  — relative risk metric for UX display.
    """
    if miss_km < 1e-6:
        return 1.0
    pc = np.exp(-0.5 * (miss_km / combined_sigma_km) ** 2)
    return float(np.clip(pc, 0.0, 1.0))


def _find_tca_refined(
    sat_state: np.ndarray,
    deb_state: np.ndarray,
    tca_approx: float,
    window: float = REFINE_WINDOW_S,
    step: float = REFINE_DT_S
) -> Tuple[float, float, np.ndarray, np.ndarray]:
    """
    Refine Time of Closest Approach within a time window using fine-grained propagation.

    Returns:
        (tca_s, min_dist_km, sat_pos_at_tca, deb_pos_at_tca)
    """
    t_start = max(0.0, tca_approx - window)
    t_end = tca_approx + window

    sat = propagate_trajectory(sat_state, t_end, dt=step)
    deb = propagate_trajectory(deb_state, t_end, dt=step)

    n_start = int(t_start / step)
    n_end = min(len(sat), len(deb))

    min_dist = np.inf
    tca_s = tca_approx
    sat_pos_tca = sat[0, :3]
    deb_pos_tca = deb[0, :3]

    for i in range(n_start, n_end):
        dist = np.linalg.norm(sat[i, :3] - deb[i, :3])
        if dist < min_dist:
            min_dist = dist
            tca_s = i * step
            sat_pos_tca = sat[i, :3]
            deb_pos_tca = deb[i, :3]

    return tca_s, min_dist, sat_pos_tca, deb_pos_tca


class ConjunctionScreener:
    """
    High-performance conjunction screening engine using KD-Tree spatial indexing.
    Scales to 50 satellites × 10,000 debris = 500,000 pairs efficiently via O(N log N) queries.
    """

    def __init__(
        self,
        coarse_threshold: float = COARSE_THRESHOLD_KM,
        fine_threshold: float = CONJUNCTION_THRESHOLD_KM,
        lookahead: float = LOOKAHEAD_S,
        sample_dt: float = SAMPLE_DT_S,
    ):
        self.coarse_threshold = coarse_threshold
        self.fine_threshold = fine_threshold
        self.lookahead = lookahead
        self.sample_dt = sample_dt

    def screen(
        self,
        satellites: Dict[str, np.ndarray],
        debris: Dict[str, np.ndarray],
    ) -> List[ConjunctionEvent]:
        """
        Screen all satellite-debris pairs for conjunctions over the lookahead window.

        Args:
            satellites: {sat_id: state_vector [x,y,z,vx,vy,vz]} at current epoch
            debris:     {deb_id: state_vector} at current epoch

        Returns:
            List of ConjunctionEvent objects sorted by miss distance (most dangerous first)
        """
        if not satellites or not debris:
            return []

        sat_ids = list(satellites.keys())
        deb_ids = list(debris.keys())

        # ── Step 1: Propagate all objects over lookahead window ──────────────
        sat_traj = np.array([
            propagate_trajectory(satellites[sid], self.lookahead, self.sample_dt)
            for sid in sat_ids
        ])  # shape: (N_sat, T, 6)

        deb_traj = np.array([
            propagate_trajectory(debris[did], self.lookahead, self.sample_dt)
            for did in deb_ids
        ])  # shape: (N_deb, T, 6)

        # ── Step 2: KDTree coarse screening at each time step ────────────────
        candidates: Dict[Tuple[int, int], float] = {}  # (si, di) → min coarse dist

        T = min(sat_traj.shape[1], deb_traj.shape[1])
        for t_idx in range(T):
            deb_positions = deb_traj[:, t_idx, :3]   # (N_deb, 3)
            sat_positions = sat_traj[:, t_idx, :3]   # (N_sat, 3)

            tree = KDTree(deb_positions)
            # O(N log N): for each satellite, find all debris within coarse threshold
            results = tree.query_ball_point(sat_positions, r=self.coarse_threshold)

            for si, deb_indices in enumerate(results):
                for di in deb_indices:
                    dist = np.linalg.norm(sat_positions[si] - deb_positions[di])
                    key = (si, di)
                    if key not in candidates or candidates[key] > dist:
                        candidates[key] = dist

        # ── Step 3: Refine candidates to find true TCA ───────────────────────
        events: List[ConjunctionEvent] = []
        for (si, di), _ in candidates.items():
            sat_id = sat_ids[si]
            deb_id = deb_ids[di]
            sat_s0 = satellites[sat_id]
            deb_s0 = debris[deb_id]

            # Approximate TCA from coarse trajectory
            dists_over_time = np.linalg.norm(
                sat_traj[si, :, :3] - deb_traj[di, :, :3], axis=1
            )
            t_approx = np.argmin(dists_over_time) * self.sample_dt

            # Fine-grained TCA refinement
            tca_s, miss_km, sat_pos, deb_pos = _find_tca_refined(
                sat_s0, deb_s0, t_approx
            )

            if miss_km <= self.coarse_threshold:
                event = ConjunctionEvent(
                    satellite_id=sat_id,
                    debris_id=deb_id,
                    tca_seconds=tca_s,
                    miss_distance_km=miss_km,
                    sat_pos_tca=sat_pos,
                    deb_pos_tca=deb_pos,
                    probability=_collision_probability(miss_km),
                    risk_level=_risk_level(miss_km),
                )
                events.append(event)

        events.sort(key=lambda e: e.miss_distance_km)
        return events

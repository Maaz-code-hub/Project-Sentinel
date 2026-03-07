"""
ACM Simulation — Constellation State Manager
Central in-memory state for all satellites and debris objects.

Generates a realistic initial constellation:
  • 50 satellites: Walker-like constellation (3 planes × ~17 sats)
    Inclinations: 53°, 70°, 97.6° at 550 km altitude
  • 10,000 debris: Random LEO distribution (400–900 km), seeded RNG

All state vectors in ECI frame, units: km, km/s.
"""

import numpy as np
import time
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from engine.propagator import propagate, eci_to_geodetic, orbital_period, MU
from engine.propulsion import PropulsionState, apply_burn, M_FUEL_INIT
from engine.collision import ConjunctionEvent

logger = logging.getLogger(__name__)

# ─── CONSTELLATION DESIGN ─────────────────────────────────────────────────────
NUM_SATELLITES: int = 50
NUM_DEBRIS: int = 10_000
SAT_ALT_KM: float = 550.0
RE: float = 6378.137

# Debris altitude distribution
DEB_ALT_MIN: float = 400.0
DEB_ALT_MAX: float = 900.0


def _circular_orbit_state(
    alt_km: float, inc_deg: float, raan_deg: float, true_anomaly_deg: float
) -> np.ndarray:
    """
    Generate a perfect circular orbit ECI state vector.

    Applies Rz(-Ω) Rx(-i) rotation from perifocal to ECI frame.
    """
    r_km = RE + alt_km
    v_circ = np.sqrt(MU / r_km)

    inc  = np.radians(inc_deg)
    raan = np.radians(raan_deg)
    nu   = np.radians(true_anomaly_deg)

    # Position and velocity in perifocal frame
    r_orb = np.array([r_km * np.cos(nu), r_km * np.sin(nu), 0.0])
    v_orb = np.array([-v_circ * np.sin(nu), v_circ * np.cos(nu), 0.0])

    def Rz(a):
        c, s = np.cos(a), np.sin(a)
        return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])

    def Rx(a):
        c, s = np.cos(a), np.sin(a)
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])

    Q = Rz(-raan) @ Rx(-inc)
    r_eci = Q @ r_orb
    v_eci = Q @ v_orb
    return np.concatenate([r_eci, v_eci])


def _generate_satellites() -> Dict[str, dict]:
    """Generate 50 satellites in a Walker-like constellation (3 planes × ~17)."""
    sats = {}
    PLANES = 3
    SATS_PER_PLANE = NUM_SATELLITES // PLANES
    INCLINATIONS = [53.0, 70.0, 97.6]  # Starlink-like, polar, SSO

    idx = 0
    for plane_i in range(PLANES):
        inc  = INCLINATIONS[plane_i]
        raan = plane_i * (360.0 / PLANES)
        for sat_j in range(SATS_PER_PLANE):
            nu = sat_j * (360.0 / SATS_PER_PLANE)
            sat_id = f"SAT-{chr(65 + plane_i)}{idx:02d}"
            state = _circular_orbit_state(
                alt_km=SAT_ALT_KM + plane_i * 10.0,
                inc_deg=inc,
                raan_deg=raan,
                true_anomaly_deg=nu
            )
            sats[sat_id] = {
                "state":                state,
                "nominal":              state.copy(),   # Station-keeping reference
                "prop":                 PropulsionState(),
                "status":               "NOMINAL",
                "conjunctions_avoided": 0,
                "plane":                plane_i,
                "maneuver_queue":       [],
            }
            idx += 1

    # Extra satellites for exact count
    for extra in range(NUM_SATELLITES - PLANES * SATS_PER_PLANE):
        sat_id = f"SAT-X{extra:02d}"
        state = _circular_orbit_state(
            alt_km=SAT_ALT_KM + 30.0,
            inc_deg=45.0,
            raan_deg=extra * 30.0,
            true_anomaly_deg=extra * 20.0,
        )
        sats[sat_id] = {
            "state":                state,
            "nominal":              state.copy(),
            "prop":                 PropulsionState(),
            "status":               "NOMINAL",
            "conjunctions_avoided": 0,
            "plane":                -1,
            "maneuver_queue":       [],
        }

    return sats


def _generate_threat_debris(satellites: Dict[str, dict]) -> Dict[str, np.ndarray]:
    """
    Generate threat-class debris:

    Group A — THREAT- (100): retrograde/high-inc crossing orbits at 545-565 km.
      These geometrically cross satellite tracks within the 2h screener window.

    Group B — PROXIM- (100): placed 0.05–2.5 km from a satellite with nearly
      identical velocity (≤ 1 m/s radial perturbation). Debris drift slowly
      so they remain within the KDTree coarse radius for several orbits,
      producing persistent RED/YELLOW conjunctions.
    """
    rng = np.random.default_rng(seed=2026)
    debris = {}
    sat_list = list(satellites.values())

    # ── Group A: retrograde crossing-orbit debris ──────────────────────────
    for i in range(100):
        alt  = rng.uniform(545.0, 565.0)
        inc  = float(rng.choice([98.6, 105.0, 115.0, 135.0, 160.0, 175.0])) + rng.uniform(-2.0, 2.0)
        raan = rng.uniform(0.0, 360.0)
        nu   = rng.uniform(0.0, 360.0)
        state = _circular_orbit_state(alt, inc, raan, nu)
        state[3:] += rng.normal(0, 0.0005, 3)
        debris[f"THREAT-{i:03d}"] = state

    # ── Group B: proximity debris — tiny offset, nearly same velocity ──────
    for i, sat_data in enumerate(sat_list[:100]):
        sat_state = sat_data["state"]
        r_sat     = sat_state[:3]
        v_sat     = sat_state[3:]

        # Position: 0.05 – 2.5 km away (within coarse screening radius)
        offset_dist = rng.uniform(0.05, 2.5)
        offset_dir  = rng.standard_normal(3)
        offset_dir /= np.linalg.norm(offset_dir)
        r_new = r_sat + offset_dir * offset_dist

        # Velocity: nearly identical — radial perturbation ≤ 1 m/s
        r_hat  = r_sat / np.linalg.norm(r_sat)
        tiny_dv = r_hat * rng.uniform(-0.001, 0.001)  # km/s
        v_new   = v_sat + tiny_dv

        state = np.concatenate([r_new, v_new])
        debris[f"PROXIM-{i:03d}"] = state

    return debris



def _generate_debris() -> Dict[str, np.ndarray]:
    """
    Generate 10,000 debris objects with realistic LEO distribution.
    Seeded RNG for reproducibility. Higher density at ~800 km (Iridium-Cosmos regime).
    First 200 IDs are reserved for threat/proximity debris (added in __init__).
    """
    rng = np.random.default_rng(seed=42)
    debris = {}

    for i in range(NUM_DEBRIS):
        alt = rng.uniform(DEB_ALT_MIN, DEB_ALT_MAX)

        # 30% of debris clustered at ~800 km (Iridium-Cosmos debris field)
        if rng.random() < 0.3:
            alt = float(np.clip(rng.normal(800.0, 50.0), 400.0, 1000.0))

        inc  = rng.uniform(0.0, 110.0)
        raan = rng.uniform(0.0, 360.0)
        nu   = rng.uniform(0.0, 360.0)

        state = _circular_orbit_state(alt, inc, raan, nu)
        # Small random velocity perturbation (debris tumbling / fragmentation)
        state[3:] += rng.normal(0, 0.001, 3)

        debris[f"DEB-{i:05d}"] = state

    return debris


@dataclass
class SystemStats:
    """Real-time system health statistics."""
    sim_time: float = 0.0
    wall_time: float = field(default_factory=time.time)
    total_propagations: int = 0
    total_maneuvers_planned: int = 0
    total_conjunctions_detected: int = 0
    active_conjunction_events: int = 0
    satellites_maneuvering: int = 0
    mean_fuel_percent: float = 100.0
    min_fuel_percent: float = 100.0


class ConstellationStateManager:
    """
    Central state store for all constellation objects.
    Thread-safe (GIL-protected in-memory) with optional Redis persistence.
    """

    def __init__(self):
        logger.info("Initializing constellation state...")
        self.satellites: Dict[str, dict]        = _generate_satellites()
        self.debris: Dict[str, np.ndarray]      = _generate_debris()

        # Inject realistic threat debris AFTER satellites are generated
        # so proximity debris can be positioned relative to satellite orbits
        threat = _generate_threat_debris(self.satellites)
        self.debris.update(threat)
        logger.info(f"Injected {len(threat)} threat-class debris objects")

        self.sim_time: float                    = 0.0
        self.active_conjunctions: List[ConjunctionEvent] = []
        self.maneuver_history: List[dict]       = []
        self.stats = SystemStats()

        logger.info(
            f"Constellation ready: {len(self.satellites)} sats, "
            f"{len(self.debris)} debris objects ({len(threat)} threat-class)"
        )

    # ── Core operations ──────────────────────────────────────────────────────

    def propagate_all(self, dt_seconds: float):
        """Advance simulation by dt_seconds using RK4+J2 for every object."""
        for sat in self.satellites.values():
            sat["state"]   = propagate(sat["state"],   dt_seconds)
            sat["nominal"] = propagate(sat["nominal"], dt_seconds)

        for did in list(self.debris.keys()):
            self.debris[did] = propagate(self.debris[did], dt_seconds)

        self.sim_time += dt_seconds
        self.stats.sim_time = self.sim_time
        self.stats.total_propagations += 1

    def execute_pending_maneuvers(self):
        """Execute any queued maneuvers whose burn time has elapsed."""
        for sid, sat in self.satellites.items():
            queue    = sat["maneuver_queue"]
            executed = []

            for maneuver in queue:
                if maneuver["burn_time_s"] <= self.sim_time:
                    dv_eci = np.array([
                        maneuver["delta_v_eci"]["x"],
                        maneuver["delta_v_eci"]["y"],
                        maneuver["delta_v_eci"]["z"],
                    ])
                    dv_mag = float(np.linalg.norm(dv_eci))
                    success, reason, fuel = apply_burn(sat["prop"], dv_mag, self.sim_time)

                    if success:
                        sat["state"][3:] += dv_eci
                        sat["status"] = "MANEUVERING"
                        if maneuver.get("purpose") == "EVASION":
                            sat["conjunctions_avoided"] += 1
                        self.maneuver_history.append({
                            **maneuver,
                            "executed_at": self.sim_time,
                            "fuel_used":   fuel,
                            "result":      "OK",
                        })
                    executed.append(maneuver)

            for m in executed:
                queue.remove(m)

            if not queue and sat["status"] == "MANEUVERING":
                sat["status"] = "NOMINAL"

    def ingest_telemetry(self, objects: list) -> int:
        """Ingest external telemetry. Returns number of objects ingested."""
        count = 0
        for obj in objects:
            oid   = obj["id"]
            r     = obj["r"]
            v     = obj["v"]
            state = np.array([r["x"], r["y"], r["z"], v["x"], v["y"], v["z"]])

            if obj["type"] == "SATELLITE":
                if oid not in self.satellites:
                    self.satellites[oid] = {
                        "state":                state,
                        "nominal":              state.copy(),
                        "prop":                 PropulsionState(),
                        "status":               "NOMINAL",
                        "conjunctions_avoided": 0,
                        "plane":                -1,
                        "maneuver_queue":       [],
                    }
                else:
                    self.satellites[oid]["state"] = state
            elif obj["type"] == "DEBRIS":
                self.debris[oid] = state
            count += 1

        return count

    def schedule_maneuver(self, satellite_id: str, maneuver_sequence: list) -> dict:
        """Queue external maneuver commands for a satellite."""
        if satellite_id not in self.satellites:
            return {"ok": False, "error": "Satellite not found"}

        sat    = self.satellites[satellite_id]
        queued = []
        for burn in maneuver_sequence:
            dv = burn["deltaV_vector"]
            queued.append({
                "burn_id":        burn["burn_id"],
                "satellite_id":   satellite_id,
                "burn_time_s":    self.sim_time + 60.0,   # execute in 60s
                "delta_v_eci":    {"x": dv["x"], "y": dv["y"], "z": dv["z"]},
                "purpose":        "MANUAL",
                "status":         "PENDING",
            })
        sat["maneuver_queue"].extend(queued)
        return {"ok": True, "queued": len(queued)}

    def update_conjunctions(self, events: List[ConjunctionEvent]):
        """
        Update active conjunction list and satellite warning statuses.
        Also synthesizes conjunction events from instant nearest-threat distances
        for co-orbital PROXIM debris that don't converge in future TCA prediction.
        """
        # ── Synthesize instant proximity events ─────────────────────────────────
        from engine.collision import ConjunctionEvent as CE, _risk_level, _collision_probability
        nearest = self.get_nearest_threats()
        synthetic = []
        seen_sats = {e.satellite_id for e in events}  # don't duplicate TCA-based events

        for sid, info in nearest.items():
            dist_km = info["distance_km"]
            if dist_km > 5.0:
                continue  # outside coarse threshold
            if sid in seen_sats:
                continue  # TCA screener already has this satellite

            sat_state = self.satellites[sid]["state"]
            deb_state = self.debris.get(info["debris_id"])
            if deb_state is None:
                continue

            synthetic.append(CE(
                satellite_id    = sid,
                debris_id       = info["debris_id"],
                tca_seconds     = 0.0,                             # happening NOW
                miss_distance_km= dist_km,
                sat_pos_tca     = sat_state[:3].copy(),
                deb_pos_tca     = deb_state[:3].copy(),
                probability     = _collision_probability(dist_km),
                risk_level      = _risk_level(dist_km),
            ))

        all_events = events + synthetic
        all_events.sort(key=lambda e: e.miss_distance_km)

        self.active_conjunctions = all_events
        self.stats.active_conjunction_events = len(all_events)
        if all_events:
            self.stats.total_conjunctions_detected += len(synthetic)  # count new ones only

        # ── Update satellite statuses ────────────────────────────────────────────
        for sat in self.satellites.values():
            if sat["status"] not in ("MANEUVERING",):
                sat["status"] = "NOMINAL"

        risk_sats = {e.satellite_id for e in all_events if e.risk_level in ("RED", "YELLOW")}
        for sid in risk_sats:
            if sid in self.satellites:
                if self.satellites[sid]["status"] != "MANEUVERING":
                    self.satellites[sid]["status"] = "CONJUNCTION_WARNING"


    def get_nearest_threats(self) -> Dict[str, dict]:
        """
        For each satellite, find the nearest debris object (by current ECI distance).
        Returns {sat_id: {debris_id, distance_km, debris_lat, debris_lon, debris_alt}}
        """
        from scipy.spatial import KDTree
        deb_ids    = list(self.debris.keys())
        deb_states = np.array([self.debris[d] for d in deb_ids])
        deb_pos    = deb_states[:, :3]  # (N_deb, 3)

        tree = KDTree(deb_pos)
        nearest = {}
        for sid, sat in self.satellites.items():
            sat_pos = sat["state"][:3]
            dist, idx = tree.query(sat_pos, k=1)
            nearest_id = deb_ids[idx]
            nd_state   = self.debris[nearest_id]
            nd_lat, nd_lon, nd_alt = eci_to_geodetic(nd_state[:3])
            nearest[sid] = {
                "debris_id":   nearest_id,
                "distance_km": round(float(dist), 3),
                "debris_lat":  round(nd_lat, 3),
                "debris_lon":  round(nd_lon, 3),
                "debris_alt":  round(nd_alt, 1),
            }
        return nearest

    def get_visualization_snapshot(self) -> dict:
        """
        Build a compact visualization snapshot for the frontend.
        Satellites: full detail with nearest threat info.
        Debris: compact [id_tag, lat, lon, alt, is_threat] arrays.
        """
        # Get nearest threats for all satellites
        nearest = self.get_nearest_threats()

        # Build conjunction lookup for quick access
        conj_by_sat = {}
        for e in self.active_conjunctions:
            if e.satellite_id not in conj_by_sat:
                conj_by_sat[e.satellite_id] = e

        sat_list = []
        for sid, sat in self.satellites.items():
            state         = sat["state"]
            lat, lon, alt = eci_to_geodetic(state[:3])
            threat_info   = nearest.get(sid, {})
            conj          = conj_by_sat.get(sid)

            sat_list.append({
                "id":                   sid,
                "lat":                  round(lat, 4),
                "lon":                  round(lon, 4),
                "alt":                  round(alt, 2),
                "fuel":                 round(sat["prop"].fuel_percent, 1),
                "status":               sat["status"],
                "conjunctions_avoided": sat["conjunctions_avoided"],
                "dv_used_ms":           round(sat["prop"].total_dv_used * 1000, 3),
                "burns":                sat["prop"].burns_executed,
                # Nearest threat (always populated)
                "nearest_debris_id":    threat_info.get("debris_id", ""),
                "nearest_debris_km":    threat_info.get("distance_km", 9999.0),
                "nearest_debris_lat":   threat_info.get("debris_lat", 0.0),
                "nearest_debris_lon":   threat_info.get("debris_lon", 0.0),
                # Active conjunction data (if any)
                "conjunction_tca_h":    round(conj.tca_seconds / 3600, 3) if conj else None,
                "conjunction_miss_km":  round(conj.miss_distance_km, 4) if conj else None,
                "conjunction_risk":     conj.risk_level if conj else "NONE",
            })

        # Debris as compact arrays [tag, lat, lon, alt, is_threat]
        # is_threat=1 for THREAT-/PROXIM- debris so frontend can highlight them
        deb_compact = []
        for did, state in self.debris.items():
            lat, lon, alt = eci_to_geodetic(state[:3])
            is_threat = 1 if (did.startswith("THREAT-") or did.startswith("PROXIM-")) else 0
            # Encode id as hash for compactness
            id_num = hash(did) % 100000
            deb_compact.append([id_num, round(lat, 2), round(lon, 2), round(alt, 1), is_threat])

        # Update stats
        fuels = [s["prop"].fuel_percent for s in self.satellites.values()]
        self.stats.mean_fuel_percent = float(np.mean(fuels))
        self.stats.min_fuel_percent  = float(np.min(fuels))

        return {
            "sim_time":   round(self.sim_time, 1),
            "satellites": sat_list,
            "debris":     deb_compact,
            "stats": {
                "n_satellites":          len(self.satellites),
                "n_debris":              len(self.debris),
                "mean_fuel_pct":         round(self.stats.mean_fuel_percent, 1),
                "min_fuel_pct":          round(self.stats.min_fuel_percent, 1),
                "total_maneuvers":       self.stats.total_maneuvers_planned,
                "conjunctions_detected": self.stats.total_conjunctions_detected,
            },
        }

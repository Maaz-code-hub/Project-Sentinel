"""
ACM API — Visualization & Status Endpoints

GET /api/visualization/snapshot  — real-time positions for dashboard
GET /api/conjunctions            — active conjunction events
GET /api/status                  — system health summary
GET /api/satellites/{id}         — full satellite detail
"""

from fastapi import APIRouter, HTTPException
import api._state as _state

router = APIRouter()


@router.get("/visualization/snapshot")
async def get_snapshot():
    """
    Real-time visualization snapshot.

    Returns:
        satellites: list of {id, lat, lon, alt, fuel, status, ...}
        debris:     compressed array [[idx, lat, lon, alt], ...]
        stats:      system health metrics
        sim_time:   current simulated time in seconds
    """
    if _state.constellation is None:
        raise HTTPException(503, "Constellation not initialized")

    return _state.constellation.get_visualization_snapshot()


@router.get("/conjunctions")
async def get_conjunctions():
    """
    Active conjunction events sorted by miss distance.

    Returns:
        conjunctions: list of ConjunctionEvent dicts
        count:        total number of active conjunctions
    """
    if _state.constellation is None:
        raise HTTPException(503, "Constellation not initialized")

    events = [e.to_dict() for e in _state.constellation.active_conjunctions]
    return {
        "conjunctions": events,
        "count":        len(events),
        "red_count":    sum(1 for e in events if e["risk_level"] == "RED"),
        "yellow_count": sum(1 for e in events if e["risk_level"] == "YELLOW"),
    }


@router.get("/status")
async def get_status():
    """System health and constellation summary."""
    if _state.constellation is None:
        raise HTTPException(503, "Constellation not initialized")

    c    = _state.constellation
    st   = c.stats
    sats = c.satellites
    fuels = [s["prop"].fuel_percent for s in sats.values()]

    import numpy as np
    return {
        "ok":                    True,
        "sim_time":              round(c.sim_time, 1),
        "sim_time_hours":        round(c.sim_time / 3600.0, 3),
        "n_satellites":          len(sats),
        "n_debris":              len(c.debris),
        "mean_fuel_pct":         round(float(np.mean(fuels)), 1),
        "min_fuel_pct":          round(float(np.min(fuels)), 1),
        "active_conjunctions":   len(c.active_conjunctions),
        "total_maneuvers":       st.total_maneuvers_planned,
        "total_conjunctions":    st.total_conjunctions_detected,
        "total_propagations":    st.total_propagations,
        "period_s":              round(
            sum(
                __import__('engine.propagator', fromlist=['orbital_period'])
                .orbital_period(s["state"])
                for s in list(sats.values())[:1]
            ), 1
        ) if sats else 0,
    }


@router.get("/satellites/{satellite_id}")
async def get_satellite(satellite_id: str):
    """Full detail for a specific satellite."""
    if _state.constellation is None:
        raise HTTPException(503, "Constellation not initialized")

    if satellite_id not in _state.constellation.satellites:
        raise HTTPException(404, f"Satellite '{satellite_id}' not found")

    from engine.propagator import eci_to_geodetic, orbital_period
    sat   = _state.constellation.satellites[satellite_id]
    state = sat["state"]
    lat, lon, alt = eci_to_geodetic(state[:3])

    import numpy as np
    conjunctions = [
        e.to_dict() for e in _state.constellation.active_conjunctions
        if e.satellite_id == satellite_id
    ]

    return {
        "id":                   satellite_id,
        "lat":                  round(lat, 4),
        "lon":                  round(lon, 4),
        "alt_km":               round(alt, 2),
        "state_eci":            {
            "x":  round(float(state[0]), 4),
            "y":  round(float(state[1]), 4),
            "z":  round(float(state[2]), 4),
            "vx": round(float(state[3]), 6),
            "vy": round(float(state[4]), 6),
            "vz": round(float(state[5]), 6),
        },
        "fuel_pct":             round(sat["prop"].fuel_percent, 2),
        "fuel_kg":              round(sat["prop"].fuel_kg, 3),
        "total_dv_ms":          round(sat["prop"].total_dv_used * 1000, 3),
        "burns_executed":       sat["prop"].burns_executed,
        "status":               sat["status"],
        "conjunctions_avoided": sat["conjunctions_avoided"],
        "orbital_period_s":     round(orbital_period(state), 1),
        "plane":                sat.get("plane", -1),
        "active_conjunctions":  conjunctions,
        "maneuver_queue":       [
            {k: v for k, v in m.items() if k != "delta_v_eci"}
            for m in sat.get("maneuver_queue", [])
        ],
        "sim_time":             round(_state.constellation.sim_time, 1),
    }

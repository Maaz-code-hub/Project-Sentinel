"""
ACM — Backend Tests
Full coverage: propagator, frame conversions, propulsion, collision detection, and API endpoints.
Run with: pytest tests/test_all.py -v
"""

import pytest
import numpy as np
import sys
import os

# Add backend dir so engine/api modules are importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ─── PROPAGATOR TESTS ─────────────────────────────────────────────────────────
class TestPropagator:
    """Validate RK4 + J2 propagator energy conservation and utilities."""

    def setup_method(self):
        from engine.propagator import MU, RE
        self.r = RE + 400.0
        self.v = np.sqrt(MU / self.r)
        self.state = np.array([self.r, 0.0, 0.0, 0.0, self.v, 0.0])

    def _energy(self, state):
        from engine.propagator import MU
        r = np.linalg.norm(state[:3])
        v = np.linalg.norm(state[3:])
        return v**2 / 2 - MU / r

    def test_energy_conservation_one_orbit(self):
        """Energy must be conserved to within 0.01% over one full orbit."""
        from engine.propagator import propagate, orbital_period
        E0 = self._energy(self.state)
        T  = orbital_period(self.state)
        E1 = self._energy(propagate(self.state, T, dt=10.0))
        assert abs((E1 - E0) / E0) < 1e-4, f"Energy drift: {abs((E1-E0)/E0)*100:.5f}%"

    def test_geodetic_equator(self):
        """ECI point on equator/prime meridian → lat≈0, lon≈0, alt≈0."""
        from engine.propagator import eci_to_geodetic, RE
        lat, lon, alt = eci_to_geodetic(np.array([RE, 0.0, 0.0]))
        assert abs(lat) < 0.01
        assert abs(lon) < 0.01
        assert abs(alt) < 0.1

    def test_trajectory_shape(self):
        """propagate_trajectory must return (N_steps+1, 6) array."""
        from engine.propagator import propagate_trajectory
        traj = propagate_trajectory(self.state, 3600.0, dt=60.0)
        assert traj.shape == (61, 6)

    def test_orbital_period_reasonable(self):
        """400 km orbit period should be ~5559 s (92.7 min)."""
        from engine.propagator import orbital_period
        T = orbital_period(self.state)
        assert 5400 < T < 5700


# ─── FRAME TESTS ──────────────────────────────────────────────────────────────
class TestFrames:
    def test_rtn_orthonormal(self):
        """RTN rotation matrix Q must satisfy Q @ Q^T = I."""
        from engine.frames import eci_to_rtn_matrix
        r = np.array([7000.0, 0.0, 0.0])
        v = np.array([0.0, 7.5, 0.5])
        Q = eci_to_rtn_matrix(r, v)
        assert np.allclose(Q @ Q.T, np.eye(3), atol=1e-10)

    def test_rtn_roundtrip(self):
        """ECI → RTN → ECI must recover original vector to machine precision."""
        from engine.frames import deltav_rtn_to_eci, deltav_eci_to_rtn
        r = np.array([7000.0, 0.0, 0.0])
        v = np.array([0.0, 7.5, 0.5])
        dv_orig = np.array([0.001, -0.002, 0.003])
        dv_back = deltav_rtn_to_eci(deltav_eci_to_rtn(dv_orig, r, v), r, v)
        assert np.allclose(dv_orig, dv_back, atol=1e-12)


# ─── PROPULSION TESTS ─────────────────────────────────────────────────────────
class TestPropulsion:
    def test_fuel_consumption_positive(self):
        """Δm must be positive for any valid Δv."""
        from engine.propulsion import compute_fuel_consumption
        for dv in [0.001, 0.005, 0.010, 0.015]:
            assert compute_fuel_consumption(550.0, dv) > 0

    def test_tsiolkovsky_correct(self):
        """Verify Δm = m (1 - exp(-|Δv|/(Isp g0))) at 10 m/s burn."""
        from engine.propulsion import compute_fuel_consumption, ISP, G0
        m = 550.0
        dv = 0.010  # km/s
        dm = compute_fuel_consumption(m, dv)
        expected = m * (1 - np.exp(-dv / (ISP * G0 / 1000)))
        assert abs(dm - expected) < 1e-10

    def test_cooldown_enforced(self):
        """Second burn within 600s must be rejected."""
        from engine.propulsion import PropulsionState, apply_burn
        p = PropulsionState()
        ok1, _, _ = apply_burn(p, 0.005, sim_time=0.0)
        ok2, _, _ = apply_burn(p, 0.005, sim_time=100.0)
        assert ok1 is True
        assert ok2 is False

    def test_fuel_decreases(self):
        """Fuel mass must decrease after a successful burn."""
        from engine.propulsion import PropulsionState, apply_burn
        p = PropulsionState()
        fuel_before = p.fuel_kg
        apply_burn(p, 0.010, sim_time=0.0)
        assert p.fuel_kg < fuel_before

    def test_cooldown_clears(self):
        """Burn should succeed after cooldown has elapsed."""
        from engine.propulsion import PropulsionState, apply_burn, COOLDOWN_S
        p = PropulsionState()
        apply_burn(p, 0.005, sim_time=0.0)
        ok, _, _ = apply_burn(p, 0.005, sim_time=COOLDOWN_S + 1)
        assert ok is True


# ─── COLLISION DETECTION TESTS ────────────────────────────────────────────────
class TestCollision:
    def test_detects_known_collision(self):
        """50m co-orbit debris on same track must trigger a conjunction."""
        from engine.collision import ConjunctionScreener
        from engine.propagator import MU, RE

        r = RE + 550.0
        v = np.sqrt(MU / r)
        sat_state = np.array([r, 0.0, 0.0, 0.0, v, 0.0])
        deb_state = np.array([r + 0.05, 0.0, 0.0, 0.0, v, 0.0])  # 50m offset

        screener = ConjunctionScreener(lookahead=300.0, sample_dt=10.0)
        events   = screener.screen({"SAT-0": sat_state}, {"DEB-0": deb_state})

        assert len(events) > 0
        assert events[0].miss_distance_km < 0.1
        assert events[0].risk_level == "RED"

    def test_no_false_positive_far(self):
        """Debris at antipodal point must produce no conjunction."""
        from engine.collision import ConjunctionScreener
        from engine.propagator import MU, RE

        r = RE + 550.0
        v = np.sqrt(MU / r)
        sat_state = np.array([r,  0.0, 0.0,  0.0,  v, 0.0])
        deb_state = np.array([-r, 0.0, 0.0,  0.0, -v, 0.0])

        screener = ConjunctionScreener(lookahead=300.0, sample_dt=10.0)
        events   = screener.screen({"SAT-0": sat_state}, {"DEB-0": deb_state})
        assert len(events) == 0

    def test_risk_levels(self):
        """Risk level colour coding: < 1 km RED, < 5 km YELLOW."""
        from engine.collision import _risk_level
        assert _risk_level(0.05) == "RED"
        assert _risk_level(0.5)  == "RED"
        assert _risk_level(2.0)  == "YELLOW"
        assert _risk_level(8.0)  == "GREEN"


# ─── STATE MANAGER TESTS ──────────────────────────────────────────────────────
class TestStateManager:
    def test_initial_population(self):
        """State manager must initialise with 50 sats and 10,000 debris."""
        from simulation.state_manager import ConstellationStateManager
        csm = ConstellationStateManager()
        assert len(csm.satellites) == 50
        assert len(csm.debris)     == 10_000

    def test_propagate_one_step(self):
        """Propagating all objects by 60s must update sim_time."""
        from simulation.state_manager import ConstellationStateManager
        csm = ConstellationStateManager()
        csm.propagate_all(60.0)
        assert csm.sim_time == pytest.approx(60.0, abs=0.1)

    def test_telemetry_ingest(self):
        """Ingesting a new debris object must add it to debris dict."""
        from simulation.state_manager import ConstellationStateManager
        csm   = ConstellationStateManager()
        count = csm.ingest_telemetry([{
            "id":   "DEB-TEST-999",
            "type": "DEBRIS",
            "r":    {"x": 4500.2, "y": -2100.5, "z": 4800.1},
            "v":    {"x": -1.25,  "y": 6.84,    "z": 3.12},
        }])
        assert count == 1
        assert "DEB-TEST-999" in csm.debris


# ─── API TESTS ────────────────────────────────────────────────────────────────
# ASGITransport does not trigger FastAPI lifespan, so we seed _state directly.
@pytest.fixture(scope="module", autouse=True)
def seed_constellation():
    """Initialize constellation state for API tests (bypasses lifespan)."""
    import api._state as _state
    from simulation.state_manager import ConstellationStateManager
    if _state.constellation is None:
        _state.constellation = ConstellationStateManager()
    yield
    # Leave in place — GC handles cleanup


@pytest.mark.asyncio
class TestAPI:
    async def _client(self):
        from httpx import AsyncClient, ASGITransport
        from main import app
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")

    async def test_health(self):
        async with (await self._client()) as client:
            r = await client.get("/health")
            assert r.status_code == 200
            assert r.json()["ok"] is True

    async def test_simulate_step(self):
        async with (await self._client()) as client:
            r = await client.post("/api/simulate/step", json={"step_seconds": 60})
            assert r.status_code == 200
            assert r.json()["ok"] is True
            assert r.json()["sim_time"] >= 60

    async def test_snapshot_has_50_sats(self):
        async with (await self._client()) as client:
            r = await client.get("/api/visualization/snapshot")
            assert r.status_code == 200
            data = r.json()
            assert "satellites" in data
            assert len(data["satellites"]) == 50
            assert "debris" in data

    async def test_telemetry_ingest(self):
        async with (await self._client()) as client:
            payload = {
                "timestamp": "2026-03-07T06:00:00Z",
                "objects": [{
                    "id":   "DEB-PYTEST-001",
                    "type": "DEBRIS",
                    "r":    {"x": 4500.2, "y": -2100.5, "z": 4800.1},
                    "v":    {"x": -1.25,  "y": 6.84,    "z": 3.12},
                }],
            }
            r = await client.post("/api/telemetry", json=payload)
            assert r.status_code == 200
            assert r.json()["ingested"] == 1

    async def test_conjunctions_endpoint(self):
        async with (await self._client()) as client:
            r = await client.get("/api/conjunctions")
            assert r.status_code == 200
            assert "conjunctions" in r.json()

    async def test_satellite_detail(self):
        async with (await self._client()) as client:
            r = await client.get("/api/satellites/SAT-A00")
            assert r.status_code == 200
            data = r.json()
            assert data["id"] == "SAT-A00"
            assert "fuel_pct" in data

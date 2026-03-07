# Autonomous Constellation Manager (ACM) 🛰️
### National Space Hackathon 2026

> Production-ready aerospace mission control platform managing a satellite constellation in LEO — autonomously predicting orbital conjunctions and executing collision avoidance maneuvers.

---

## Architecture

```
┌──────────────────────────────────────────────┐
│  FastAPI Backend (port 8000)                  │
│  ┌───────────────┐   ┌──────────────────┐    │
│  │ Physics Engine│   │ Simulation Loop  │    │
│  │  • RK4 + J2   │   │ • 5s tick rate   │    │
│  │  • KD-Tree    │   │ • Auto-maneuver  │    │
│  │  • SLSQP opt  │   │ • WS push (2s)   │    │
│  └───────────────┘   └──────────────────┘    │
│         ↕                     ↕              │
│  ┌──────────────────────────────────────┐    │
│  │  Constellation State Manager         │    │
│  │  50 satellites × 10,000 debris       │    │
│  └──────────────────────────────────────┘    │
└──────────────────────────────────────────────┘
           ↕ REST + WebSocket
┌──────────────────────────────────────────────┐
│  React Frontend (port 5173 / 80 in Docker)   │
│  ┌──────────────┐  ┌──────────────────────┐  │
│  │ Ground Track │  │ Conjunction Bullseye │  │
│  │  (Leaflet)   │  │    (D3 polar chart)  │  │
│  └──────────────┘  └──────────────────────┘  │
│  ┌──────────────┐  ┌──────────────────────┐  │
│  │  Telemetry   │  │  Maneuver Timeline   │  │
│  │  Heatmap     │  │   (D3 Gantt chart)   │  │
│  └──────────────┘  └──────────────────────┘  │
└──────────────────────────────────────────────┘
```

---

## Quick Start (Local Dev)

### Prerequisites
- Python 3.11+
- Node.js 20+
- (Optional) Redis

### Backend
```powershell
cd "d:\New folder\NSH 2026\ACM\backend"
pip install -r requirements.txt
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### Frontend
```powershell
cd "d:\New folder\NSH 2026\ACM\frontend"
npm install
npm run dev
# → Open http://localhost:5173
```

### API Docs
Interactive OpenAPI docs at: http://localhost:8000/docs

---

## Docker Deployment

```bash
docker-compose up --build
# Frontend: http://localhost
# API:      http://localhost:8000
# API Docs: http://localhost:8000/docs
```

---

## API Reference

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/telemetry` | POST | Ingest satellite/debris state vectors |
| `/api/maneuver/schedule` | POST | Queue burn sequence for a satellite |
| `/api/simulate/step` | POST | Advance simulation by N seconds |
| `/api/visualization/snapshot` | GET | Real-time positions (compact) |
| `/api/conjunctions` | GET | Active conjunction events |
| `/api/status` | GET | System health & stats |
| `/api/satellites/{id}` | GET | Full satellite detail |
| `/ws/status` | WebSocket | Real-time push (2s interval) |
| `/health` | GET | Health check |
| `/docs` | GET | OpenAPI interactive docs |

---

## Physics Engine

| Algorithm | Equation | Performance |
|-----------|----------|-------------|
| Orbital propagation | RK4 4th-order + J2 perturbation | 60s step, km/km/s units |
| Spatial indexing | KD-Tree `query_ball_point` | O(N log N) per epoch |
| TCA refinement | Fine-grained trajectory comparison | 10s resolution |
| Maneuver planning | SLSQP minimize ‖Δv‖ s.t. miss > 0.5 km | <10ms convergence |
| Fuel model | Tsiolkovsky: Δm = m(1−exp(−‖Δv‖/Vₑₓ)) | Isp=300s, max=15 m/s |

---

## Running Tests

```powershell
cd "d:\New folder\NSH 2026\ACM\backend"
pytest tests/test_all.py -v
```

Test coverage:
- RK4 energy conservation (< 0.01% drift over 1 orbit)
- RTN frame roundtrip (machine precision)
- Tsiolkovsky equation correctness
- Cooldown enforcement
- Known-collision detection
- False-positive prevention
- All API endpoints (httpx async client)

"""
ACM Backend — FastAPI Main Application
Autonomous Constellation Manager — Mission Control API

Endpoints:
  POST /api/telemetry
  POST /api/maneuver/schedule
  POST /api/simulate/step
  GET  /api/visualization/snapshot
  GET  /api/conjunctions
  GET  /api/status
  GET  /api/satellites/{id}
  WS   /ws/status  (real-time push, every 2s)
"""

import asyncio
import logging
import json
import time
from contextlib import asynccontextmanager
from typing import Set

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

import api._state as _state
from api.telemetry     import router as telemetry_router
from api.maneuver      import router as maneuver_router
from api.simulate      import router as simulate_router
from api.visualization import router as viz_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("acm.main")

# ─── ACTIVE WEBSOCKET CLIENTS ──────────────────────────────────────────────────
ws_clients: Set[WebSocket] = set()


# ─── LIFESPAN (startup / shutdown) ────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize constellation state and start autonomous scheduler."""
    logger.info("═══ ACM Starting Up ═══")

    from simulation.state_manager import ConstellationStateManager
    from simulation.scheduler     import SimulationScheduler

    _state.constellation = ConstellationStateManager()
    _state.scheduler     = SimulationScheduler(_state.constellation, fast_mode=True)

    await _state.scheduler.start()
    logger.info("Autonomous scheduler started — ACM is LIVE ✅")

    asyncio.create_task(_ws_broadcaster())

    yield

    logger.info("ACM shutting down...")
    await _state.scheduler.stop()


# ─── APP FACTORY ──────────────────────────────────────────────────────────────
app = FastAPI(
    title="Autonomous Constellation Manager",
    description=(
        "Mission control API for autonomous satellite constellation management, "
        "collision avoidance, and orbital maneuver planning. — NSH 2026"
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── ROUTERS ──────────────────────────────────────────────────────────────────
app.include_router(telemetry_router, prefix="/api", tags=["Telemetry"])
app.include_router(maneuver_router,  prefix="/api", tags=["Maneuver"])
app.include_router(simulate_router,  prefix="/api", tags=["Simulation"])
app.include_router(viz_router,       prefix="/api", tags=["Visualization"])


# ─── WEBSOCKET ENDPOINT ───────────────────────────────────────────────────────
@app.websocket("/ws/status")
async def websocket_status(ws: WebSocket):
    """Real-time status push over WebSocket (2s broadcast interval)."""
    await ws.accept()
    ws_clients.add(ws)
    logger.info(f"WS client connected ({len(ws_clients)} total)")
    try:
        while True:
            await ws.receive_text()  # Keep-alive / ping
    except WebSocketDisconnect:
        ws_clients.discard(ws)
        logger.info(f"WS client disconnected ({len(ws_clients)} remaining)")


async def _ws_broadcaster():
    """Broadcast constellation status to all WebSocket clients every 2s."""
    while True:
        await asyncio.sleep(2.0)
        if not ws_clients or _state.constellation is None:
            continue
        try:
            snapshot     = _state.constellation.get_visualization_snapshot()
            conjunctions = [e.to_dict() for e in _state.constellation.active_conjunctions[:20]]
            payload = json.dumps({
                "type":         "STATUS",
                "snapshot":     snapshot,
                "conjunctions": conjunctions,
                "ts":           time.time(),
            })
            dead = set()
            for ws in list(ws_clients):
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.add(ws)
            ws_clients -= dead
        except Exception as e:
            logger.error(f"WS broadcast error: {e}")


# ─── HEALTH ENDPOINTS ─────────────────────────────────────────────────────────
@app.get("/", tags=["Health"])
async def root():
    return {
        "system":  "Autonomous Constellation Manager",
        "status":  "OPERATIONAL",
        "version": "1.0.0",
        "docs":    "/docs",
    }


@app.get("/health", tags=["Health"])
async def health():
    n_sats = len(_state.constellation.satellites) if _state.constellation else 0
    n_deb  = len(_state.constellation.debris)     if _state.constellation else 0
    return {"ok": True, "satellites": n_sats, "debris": n_deb}


# ─── ENTRY POINT ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        workers=1,     # Single worker — in-memory state not shareable across workers
        log_level="info",
    )

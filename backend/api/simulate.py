"""
ACM API — Simulation Step
POST /api/simulate/step

Advances the simulation by a specified number of seconds.
Runs synchronously in a thread executor to avoid blocking the event loop.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import asyncio
import api._state as _state

router = APIRouter()


class SimStepRequest(BaseModel):
    step_seconds: float = 3600.0   # Default: 1 hour


@router.post("/simulate/step")
async def simulate_step(request: SimStepRequest):
    """
    Advance the simulation by step_seconds of simulated time.

    Post-step, executes any pending maneuvers.

    Body:
        step_seconds: number of seconds to simulate

    Returns:
        ok, sim_time after step, step taken
    """
    if _state.constellation is None:
        raise HTTPException(503, "Constellation not initialized")

    step = float(request.step_seconds)
    if step <= 0 or step > 86400 * 7:
        raise HTTPException(400, "step_seconds must be between 0 and 604800 (7 days)")

    # Run propagation in executor to avoid blocking
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _state.constellation.propagate_all, step)
    _state.constellation.execute_pending_maneuvers()

    return {
        "ok":       True,
        "sim_time": round(_state.constellation.sim_time, 1),
        "step":     step,
    }

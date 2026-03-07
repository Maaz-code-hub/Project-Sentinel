"""
ACM API — Maneuver Scheduling
POST /api/maneuver/schedule

Accepts an operator-defined burn sequence for a specific satellite
and queues it for execution by the simulation loop.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List
import api._state as _state

router = APIRouter()


class BurnCommand(BaseModel):
    burn_id: str
    burnTime: str           # ISO8601 — recorded for audit; execution uses sim_time
    deltaV_vector: dict     # {"x": float, "y": float, "z": float} in km/s


class ManeuverScheduleRequest(BaseModel):
    satelliteId: str
    maneuver_sequence: List[BurnCommand]


@router.post("/maneuver/schedule")
async def schedule_maneuver(request: ManeuverScheduleRequest):
    """
    Queue a burn sequence for a satellite.

    Body:
        satelliteId:        target satellite ID
        maneuver_sequence:  list of burn commands

    Returns:
        ok, queued count, satellite id
    """
    if _state.constellation is None:
        raise HTTPException(503, "Constellation not initialized")

    sequence = [b.model_dump() for b in request.maneuver_sequence]
    result   = _state.constellation.schedule_maneuver(request.satelliteId, sequence)

    if not result["ok"]:
        raise HTTPException(404, result.get("error", "Unknown error"))

    return {
        **result,
        "satelliteId": request.satelliteId,
        "sim_time":    round(_state.constellation.sim_time, 1),
    }

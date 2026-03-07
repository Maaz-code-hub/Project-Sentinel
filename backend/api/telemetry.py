"""
ACM API — Telemetry Ingestion
POST /api/telemetry

Accepts batches of satellite / debris state vectors and merges
them into the live constellation state.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List
import api._state as _state

router = APIRouter()


class ObjectVector(BaseModel):
    id: str
    type: str          # "SATELLITE" | "DEBRIS"
    r: dict            # {"x": float, "y": float, "z": float}
    v: dict            # {"x": float, "y": float, "z": float}


class TelemetryPayload(BaseModel):
    timestamp: str
    objects: List[ObjectVector]


@router.post("/telemetry")
async def ingest_telemetry(payload: TelemetryPayload):
    """
    Ingest satellite / debris state vectors into the constellation.

    Body:
        timestamp: ISO8601 string
        objects:   list of objects with id, type, r:{x,y,z}, v:{x,y,z}

    Returns:
        ingested count and current sim_time
    """
    if _state.constellation is None:
        raise HTTPException(503, "Constellation not initialized")

    objects = [obj.model_dump() for obj in payload.objects]
    count   = _state.constellation.ingest_telemetry(objects)

    return {
        "ok":       True,
        "ingested": count,
        "sim_time": round(_state.constellation.sim_time, 1),
        "timestamp": payload.timestamp,
    }

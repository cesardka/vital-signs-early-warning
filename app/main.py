from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import CLINICAL_DISCLAIMER, get_db_path
from app.database import (
    clear_all_data,
    get_counts,
    get_reading_by_id,
    get_recent_alerts,
    get_recent_readings,
    init_db,
)
from app.fhir import build_fhir_device, build_fhir_observations
from app.model import get_detector
from app.pipeline import process_reading
from app.schemas import PipelineResult, WearableReadingIn
from app.simulator import SCENARIOS, WearableSimulator

STATIC_DIR = Path(__file__).resolve().parent / "static"

_simulator = WearableSimulator(seed=42)
_latest_result: Optional[PipelineResult] = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    get_detector()
    yield


app = FastAPI(
    title="Remote Vital Signs Early-Warning System",
    description="Monolithic academic prototype: simulated wearable -> FastAPI -> SQLite -> Isolation Forest + rules -> FHIR R4.",
    version="1.0.0",
    lifespan=lifespan,
)


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def demo_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "demo.html")


@app.get("/health")
def health() -> dict[str, Any]:
    init_db()
    return {
        "status": "ok",
        "db_path": str(get_db_path()),
        "counts": get_counts(),
        "active_scenario": _simulator.scenario,
        "disclaimer": CLINICAL_DISCLAIMER,
    }


@app.post("/api/readings", response_model=PipelineResult, status_code=201)
def ingest_reading(payload: WearableReadingIn) -> PipelineResult:
    global _latest_result
    result = process_reading(payload)
    _latest_result = result
    return result


@app.get("/api/readings")
def list_readings(limit: int = Query(default=50, ge=1, le=500)) -> dict[str, Any]:
    init_db()
    return {
        "items": get_recent_readings(limit=limit),
        "counts": get_counts(),
    }


@app.get("/api/alerts")
def list_alerts(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    init_db()
    return {
        "items": get_recent_alerts(limit=limit),
        "counts": get_counts(),
    }


@app.get("/api/fhir/latest")
def get_latest_fhir() -> dict[str, Any]:
    init_db()
    readings = get_recent_readings(limit=1)
    if not readings:
        raise HTTPException(status_code=404, detail="No readings stored yet.")
    latest = readings[-1]
    return {
        "reading_id": latest["id"],
        "device": build_fhir_device(
            latest["device_id"], latest["patient_id"], latest["battery_level"]
        ),
        "observations": build_fhir_observations(latest),
    }


@app.get("/api/fhir/{reading_id}")
def get_fhir_by_reading(reading_id: int) -> dict[str, Any]:
    init_db()
    reading = get_reading_by_id(reading_id)
    if not reading:
        raise HTTPException(status_code=404, detail=f"Reading {reading_id} not found.")
    return {
        "reading_id": reading["id"],
        "device": build_fhir_device(
            reading["device_id"], reading["patient_id"], reading["battery_level"]
        ),
        "observations": build_fhir_observations(reading),
    }


@app.post("/api/simulate/step")
def simulate_step(
    scenario: str = Query(default="normal"),
) -> dict[str, Any]:
    global _latest_result
    if scenario not in SCENARIOS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scenario '{scenario}'. Valid options: {list(SCENARIOS)}",
        )
    reading = _simulator.next_reading(scenario=scenario)
    result = process_reading(reading)
    _latest_result = result
    return {
        "result": result.model_dump(mode="json"),
        "counts": get_counts(),
        "recent_readings": get_recent_readings(limit=6),
        "recent_alerts": get_recent_alerts(limit=5),
    }


@app.get("/api/pipeline/state")
def get_pipeline_state() -> dict[str, Any]:
    init_db()
    return {
        "latest": _latest_result.model_dump(mode="json") if _latest_result else None,
        "counts": get_counts(),
        "db_path": str(get_db_path()),
        "recent_readings": get_recent_readings(limit=6),
        "recent_alerts": get_recent_alerts(limit=5),
        "active_scenario": _simulator.scenario,
    }


@app.post("/api/reset")
def reset_demo() -> dict[str, Any]:
    global _latest_result, _simulator
    init_db()
    clear_all_data()
    _simulator = WearableSimulator(seed=42)
    _latest_result = None
    return {"status": "reset", "counts": get_counts()}

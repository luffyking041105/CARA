"""CARA API (FastAPI). A thin web layer over cara_core: every safety recommendation still comes from the
deterministic Table II decision engine, never from an ML model or an LLM. CARA is advisory only.

Run from the repository root:
    uvicorn app.main:app --app-dir backend --reload          # http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from cara_core import CaraAggregator, DriverTwin, EnvironmentTwin, VehicleTwin, driver_from_state, evaluate_decision
from cara_core import demo_scenarios as demo
from cara_core.environment_twin import EnvironmentObservation
from cara_core.model_store import ModelNotAvailable
from cara_core.driver_twin import DriverObservation
from cara_core.vehicle_twin import VehicleObservation

from . import schemas as s
from . import services, settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cara.api")

DISCLAIMER = ("CARA is an advisory research prototype. Recommendations come from deterministic rules (draft Table II) "
              "whose thresholds are design choices not validated on real driving. Wellness and stress outputs are "
              "not a medical or psychological diagnosis.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.PRELOAD_MODELS:
        services.preload_models()
    yield


app = FastAPI(title="CARA API", version=settings.API_VERSION, lifespan=lifespan,
              description="Digital twins (vehicle, driver, environment) and the deterministic CARA decision engine. "
                          + DISCLAIMER)
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type"])


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(ModelNotAvailable)
async def model_missing(_: Request, exc: ModelNotAvailable):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


def ok(result: dict) -> dict:
    return services.jsonable({**result, "disclaimer": DISCLAIMER})


# ---------------------------------------------------------------- service
@app.get("/", tags=["service"])
def root():
    return {"service": "CARA API", "version": settings.API_VERSION, "docs": "/docs", "health": "/health"}


@app.get("/health", tags=["service"])
def health():
    loaded = [k for k, v in services.STATUS.items() if v.get("loaded")]
    missing = {k: v["error"] for k, v in services.STATUS.items() if not v.get("loaded")}
    return {"status": "ok" if not missing else "degraded", "version": settings.API_VERSION,
            "models_loaded": loaded, "models_unavailable": missing,
            "preloaded": settings.PRELOAD_MODELS}


@app.get("/models", tags=["service"])
def models():
    """All trained models with their data label and inputs. Results and limitations: ml/MODEL_REGISTRY.md."""
    return services.jsonable(services.model_catalogue())


# ---------------------------------------------------------------- twins
@app.post("/environment/ers", tags=["twins"])
def environment_ers(body: s.EnvironmentIn):
    """Environmental Risk Score (draft Eq. 2): a deterministic weighted score, not a trained model."""
    return ok(EnvironmentTwin().assess(services.environment_obs(body)))


@app.post("/vehicle/assess", tags=["twins"])
def vehicle_assess(body: s.VehicleIn):
    """Component health (models or direct values) and the Vehicle Health Score (draft Eq. 1)."""
    return ok(VehicleTwin().assess(services.vehicle_obs(body)))


@app.post("/driver/assess", tags=["twins"])
def driver_assess(body: s.DriverIn, mode: s.DriverMode = "reported+model"):
    """Driver condition from the reported mood and, in mode reported+model, the wellness model M11."""
    return ok(DriverTwin(mode).assess(services.driver_obs(body)))


# ---------------------------------------------------------------- decision
@app.post("/decision", tags=["decision"])
def decision(body: s.DecisionIn):
    """Table II rules on direct inputs: identical to the frontend Decision Engine sandbox."""
    return ok(evaluate_decision(dict(body.components), driver_from_state(body.driver_state), body.ers))


@app.post("/assess", tags=["decision"])
def assess(body: s.AssessIn):
    """Full CARA assessment: all three twins, then the decision engine. Returns one snapshot, including the
    `explanation_facts` that the LLM layer will receive (it may only explain, never change, the recommendation)."""
    snapshot = CaraAggregator(body.driver_mode).assess(services.vehicle_obs(body.vehicle),
                                                       services.driver_obs(body.driver),
                                                       services.environment_obs(body.environment))
    return ok(snapshot)


# ---------------------------------------------------------------- demo (real public data, labelled)
@app.get("/demo/options", tags=["demo"])
def demo_options():
    """Valid identifiers for the demo endpoint."""
    return {"engine_ids_example": demo.engine_ids()[:20], "engine_count": len(demo.engine_ids()),
            "battery_cells": demo.battery_cells(), "wear_vehicle_ids_example": demo.wear_vehicle_ids()[:20],
            "trips": 4}


@app.get("/demo/snapshot", tags=["demo"])
def demo_snapshot(
        engine_id: str = Query("FD001_031", description="NASA C-MAPSS test engine, e.g. FD001_031"),
        battery_cell: str = Query("RW3"), battery_check: int = Query(20, ge=3),
        wear_vehicle: int = Query(10), wear_snapshot: int = Query(20, ge=0),
        trip: int = Query(0, ge=0, le=3, description="Recorded VED trip used for driving behaviour"),
        reported_mood: s.Mood = "Normal", reported_fatigue: float = Query(30, ge=0, le=100),
        hour_of_day: float = Query(14.0, ge=0, lt=24), continuous_driving_min: float = Query(45, ge=0),
        sleep_hours: float | None = Query(None, ge=0, le=24),
        weather: s.Weather = "Rain", road: s.Road = "Wet", traffic_density: float = Query(0.42, ge=0, le=1),
        visibility_km: float = Query(7.5, ge=0),
        driver_mode: Literal["reported", "reported+model"] = "reported+model"):
    """End-to-end demonstration on REAL public records (NASA engine and battery cell, a recorded VED trip) and the
    labelled SYNTHETIC wear dataset. Every part says what it is; true values are included for comparison."""
    engine, eng_truth = demo.engine_demo(engine_id)
    feats, history, bat_truth = demo.battery_demo(battery_cell, battery_check)
    profile, brakes, tyres, wear_truth = demo.wear_demo(wear_vehicle, wear_snapshot)
    trip_samples, trip_label = demo.vehicle_trip_demo(trip)
    vehicle = VehicleObservation(profile=profile, battery=feats, engine=engine, brakes=brakes, tires=tyres,
                                 battery_history=history)
    driver = DriverObservation(reported_mood=reported_mood, reported_fatigue=reported_fatigue, hour_of_day=hour_of_day,
                               continuous_driving_min=continuous_driving_min, sleep_hours=sleep_hours,
                               trip_samples=trip_samples)
    env = EnvironmentObservation(weather, road, visibility_km, traffic_density=traffic_density,
                                 source="demo: chosen in the request")
    snapshot = CaraAggregator(driver_mode).assess(vehicle, driver, env)
    snapshot["demo"] = {"engine": eng_truth, "battery": bat_truth, "brakes_and_tires": wear_truth, "trip": trip_label,
                        "driver_inputs": "chosen in the request (self-reported values)"}
    return ok(snapshot)

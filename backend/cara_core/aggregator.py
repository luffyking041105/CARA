"""CARA aggregator: runs the three digital twins, then the deterministic decision engine, and returns one snapshot.

The snapshot is the single object later phases use: the FastAPI layer returns it, Supabase stores it, and the LLM
layer receives ONLY its `explanation_facts` to phrase an explanation (the LLM never changes the recommendation).
Every value carries its provenance (model + data label, or the source given for a direct value), so the UI can label
simulated, synthetic-trained and proxy-trained information as such.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .decision_engine import evaluate_decision
from .driver_twin import DriverObservation, DriverTwin
from .environment_twin import EnvironmentObservation, EnvironmentTwin
from .vehicle_twin import VehicleObservation, VehicleTwin

SNAPSHOT_SCHEMA = "cara_snapshot_v1"


class CaraAggregator:
    def __init__(self, driver_mode: str = "reported+model"):
        self.vehicle_twin = VehicleTwin()
        self.driver_twin = DriverTwin(driver_mode)
        self.environment_twin = EnvironmentTwin()

    def assess(self, vehicle: VehicleObservation, driver: DriverObservation, environment: EnvironmentObservation) -> dict:
        v = self.vehicle_twin.assess(vehicle)
        d = self.driver_twin.assess(driver)
        e = self.environment_twin.assess(environment)
        decision = evaluate_decision(v["health"], d, e["ers_exact"])
        return {
            "schema": SNAPSHOT_SCHEMA,
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "vehicle": v,
            "driver": d,
            "environment": e,
            "decision": decision,
            "explanation_facts": explanation_facts(v, d, e, decision),
        }


def explanation_facts(v: dict, d: dict, e: dict, decision: dict) -> dict:
    """The only information the LLM layer receives: the decided outcome plus the facts behind it."""
    return {
        "recommendation": decision["recommendation"],
        "priority": decision["priority"],
        "because": decision["because_list"],
        "vhs": v["vhs"],
        "component_health": {k: round(c["health"], 1) for k, c in v["components"].items()},
        "component_sources": {k: (c["model"] or c["source"]) for k, c in v["components"].items()},
        "driver_reported_mood": d["reported_mood"],
        "driver_model_class": d["wellness_model"]["wellness_class"] if d["wellness_model"] else None,
        "ers": e["ers"],
        "environment_inputs": e["inputs"],
        "instructions_for_llm": "Explain this recommendation in plain language. Do not change it, do not add new "
                                "safety conditions and do not give medical advice. CARA is advisory only.",
    }

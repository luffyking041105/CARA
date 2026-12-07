"""Environment Digital Twin: Environmental Risk Score (ERS), draft Eq. 2.

    ERS = 0.30*W + 0.25*T + 0.25*R + 0.20*V          each term scored 0-100
    W  weather score      Clear 0, Rain 45, Fog 65, Storm 90
    R  road score         Dry 0, Wet 40, Icy 90
    T  traffic score      100 * density, density in [0, 1]
    V  visibility score   100 * (1 - v / 10), v in km clipped to 0-10

This is a deterministic WEIGHTED SCORING SYSTEM (model id cara_env_risk_weighted_v1). It is not a trained ML model
and must not be described as one. Weights and category scores are the draft's design choices; the evidence report
ml/analysis/ers_evidence_report.py compares them with real UK collision severity and I-94 traffic data.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import (ERS_WEIGHTS, ROAD_SCORES, TABLE_II, TRAFFIC_P99_VEHICLES_PER_HOUR, VISIBILITY_MAX_KM,
                     WEATHER_SCORES, clamp, round1, snap)

ERS_MODEL_ID = "cara_env_risk_weighted_v1"


@dataclass
class EnvironmentObservation:
    weather: str                       # Clear | Rain | Fog | Storm
    road: str                          # Dry | Wet | Icy
    visibility_km: float
    traffic_density: float | None = None        # 0-1; or give traffic_volume_vph instead
    traffic_volume_vph: float | None = None     # vehicles per hour on the road segment
    source: str = "simulated"          # where the values came from, reported with the result
    notes: list[str] = field(default_factory=list)


def density_from_volume(vehicles_per_hour: float, p99: float = TRAFFIC_P99_VEHICLES_PER_HOUR) -> float:
    """Traffic density as defined in preprocessing (volume / P99 hourly volume of I-94), clipped to [0, 1]."""
    if vehicles_per_hour < 0:
        raise ValueError("traffic volume cannot be negative")
    return clamp(vehicles_per_hour / p99, 0.0, 1.0)


def compute_ers(weather: str, road: str, density: float, visibility_km: float) -> dict:
    """Exactly computeErs() of frontend/src/data/environmentPresets.js, with input validation."""
    if weather not in WEATHER_SCORES:
        raise ValueError(f"weather must be one of {list(WEATHER_SCORES)} (got {weather!r})")
    if road not in ROAD_SCORES:
        raise ValueError(f"road must be one of {list(ROAD_SCORES)} (got {road!r})")
    if not 0.0 <= density <= 1.0:
        raise ValueError(f"traffic density must be within [0, 1] (got {density})")
    scores = {
        "weather": WEATHER_SCORES[weather],
        "road": ROAD_SCORES[road],
        "traffic": 100 * density,
        "visibility": 100 * (1 - clamp(visibility_km, 0, VISIBILITY_MAX_KM) / VISIBILITY_MAX_KM),
    }
    contributions = {k: ERS_WEIGHTS[k] * scores[k] for k in ("weather", "traffic", "road", "visibility")}
    ers_exact = snap(contributions["weather"] + contributions["traffic"] + contributions["road"]
                     + contributions["visibility"])
    return {"scores": scores, "contributions": contributions, "ers_exact": ers_exact, "ers": round1(ers_exact)}


def ers_status(ers_exact: float) -> str:
    if ers_exact >= TABLE_II["ers_emergency"]:
        return "ERS ≥ 85: Emergency Alert rule matches"
    if ers_exact >= TABLE_II["ers_slow_down"]:
        return "ERS ≥ 60: Slow Down rule matches"
    return "ERS < 60: no ERS rule matches"


class EnvironmentTwin:
    model_id = ERS_MODEL_ID

    def assess(self, obs: EnvironmentObservation) -> dict:
        if obs.traffic_density is None and obs.traffic_volume_vph is None:
            raise ValueError("give traffic_density or traffic_volume_vph")
        density = obs.traffic_density if obs.traffic_density is not None else density_from_volume(obs.traffic_volume_vph)
        res = compute_ers(obs.weather, obs.road, density, obs.visibility_km)
        return {
            "twin": "environment",
            "method": f"{ERS_MODEL_ID}: deterministic weighted score (draft Eq. 2), not a trained model",
            "inputs": {"weather": obs.weather, "road": obs.road, "traffic_density": density,
                       "visibility_km": obs.visibility_km},
            **res,
            "status": ers_status(res["ers_exact"]),
            "source": obs.source,
            "notes": obs.notes,
        }

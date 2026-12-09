"""Request schemas of the CARA API. Every input is validated here (types, ranges, allowed categories) before it
reaches the twins, so invalid requests get a clear 422 error instead of a wrong result.

A vehicle component can be given in one of two ways:
  * {"health": 0-100, "source": "..."}          a direct value (for example a what-if value typed on screen)
  * the model inputs of that component           the twin computes health with the trained model
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Weather = Literal["Clear", "Rain", "Fog", "Storm"]
Road = Literal["Dry", "Wet", "Icy"]
Mood = Literal["Normal", "Happy", "Tired", "Angry", "Stressed"]
VehicleType = Literal["ICE", "HEV", "PHEV", "EV"]
DriverMode = Literal["reported", "reported+model"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- environment
class EnvironmentIn(Strict):
    weather: Weather
    road: Road
    visibility_km: float = Field(ge=0, le=100, description="Visibility in km (the ERS clips it to 0-10)")
    traffic_density: float | None = Field(None, ge=0, le=1, description="0-1; or give traffic_volume_vph")
    traffic_volume_vph: float | None = Field(None, ge=0, description="Vehicles per hour; density = volume / 6,713")
    source: str = Field("user input", max_length=100, description="Where the values came from (shown with the result)")

    @model_validator(mode="after")
    def one_traffic_value(self):
        if (self.traffic_density is None) == (self.traffic_volume_vph is None):
            raise ValueError("give exactly one of traffic_density or traffic_volume_vph")
        return self


# ---------------------------------------------------------------- vehicle
class DirectHealthIn(Strict):
    health: float = Field(ge=0, le=100)
    source: str = Field("manual", max_length=100)


class VehicleProfileIn(Strict):
    vehicle_type: VehicleType
    mass_kg: float = Field(gt=300, lt=5000)


class BatteryFeaturesIn(Strict):
    features: dict[str, float] = Field(description="The 10 M01 inputs (see GET /models)")


class BatteryCheckIn(Strict):
    soh_pct: float = Field(ge=0, le=120)
    cumulative_ah_discharged: float = Field(ge=0)


class BatteryHistoryIn(Strict):
    checks: list[BatteryCheckIn] = Field(min_length=4, max_length=1000, description="Oldest first, at least 4")
    planned_ah_until_next: float = Field(gt=0)


class EngineHistoryIn(Strict):
    history: list[dict[str, float]] = Field(min_length=1, max_length=5000,
                                            description="One row per cycle: cycle, op_setting_1-3, sensor_*")
    fault_modes: Literal[1, 2] = 1


class DrivingWindowIn(Strict):
    braking_energy_mj_per_100km: float = Field(ge=0)
    harsh_brakes_per_100km: float = Field(ge=0)
    harsh_accels_per_100km: float = Field(ge=0)
    stops_per_km: float = Field(ge=0)
    highway_share: float = Field(ge=0, le=1)
    mean_pressure_deviation_pct: float = Field(ge=-100, le=100)
    mean_ambient_temp_c: float = Field(ge=-60, le=60)


class BrakeModelIn(Strict):
    km_since_pad_replacement: float = Field(ge=0)
    windows_since_replacement: list[DrivingWindowIn] = Field(min_length=1)


class TyreModelIn(Strict):
    km_since_tyre_replacement: float = Field(ge=0)
    tpms_pressure_psi: float = Field(gt=0, lt=100)
    days_since_tyre_inflation: float = Field(ge=0)
    windows_since_replacement: list[DrivingWindowIn] = Field(min_length=1)


class VehicleIn(Strict):
    profile: VehicleProfileIn | None = None
    battery: DirectHealthIn | BatteryFeaturesIn
    engine: DirectHealthIn | EngineHistoryIn
    brakes: DirectHealthIn | BrakeModelIn
    tires: DirectHealthIn | TyreModelIn
    battery_history: BatteryHistoryIn | None = None

    @model_validator(mode="after")
    def profile_for_wear_models(self):
        if (isinstance(self.brakes, BrakeModelIn) or isinstance(self.tires, TyreModelIn)) and self.profile is None:
            raise ValueError("profile (vehicle_type, mass_kg) is required when brakes or tires use the model")
        return self


# ---------------------------------------------------------------- driver
class BehaviourIn(Strict):
    harsh_brakes_per_100km: float = Field(ge=0)
    harsh_accels_per_100km: float = Field(ge=0)
    speed_std_kmh: float = Field(ge=0)
    stops_per_km: float = Field(ge=0)


class TripSampleIn(Strict):
    timestamp_ms: float = Field(ge=0)
    speed_kmh: float = Field(ge=0, le=300)
    outside_air_temp_c: float | None = Field(None, ge=-60, le=60)


class PhysiologyIn(Strict):
    window: dict[str, float]
    baseline: dict[str, float]


class DriverIn(Strict):
    reported_mood: Mood
    reported_fatigue: float | None = Field(None, ge=0, le=100)
    hour_of_day: float | None = Field(None, ge=0, lt=24, description="Decimal hour, e.g. 17.5 = 17:30")
    continuous_driving_min: float | None = Field(None, ge=0, le=24 * 60)
    behaviour: BehaviourIn | None = None
    trip_samples: list[TripSampleIn] | None = Field(None, min_length=2, max_length=200_000)
    sleep_hours: float | None = Field(None, ge=0, le=24)
    heart_rate_bpm: float | None = Field(None, ge=25, le=250)
    physiology: PhysiologyIn | None = None


# ---------------------------------------------------------------- combined
class AssessIn(Strict):
    vehicle: VehicleIn
    driver: DriverIn
    environment: EnvironmentIn
    driver_mode: DriverMode = "reported+model"


class DecisionIn(Strict):
    """Same inputs as the frontend's Decision Engine sandbox."""
    components: dict[Literal["battery", "brakes", "engine", "tires"], float] = Field(
        description="Health 0-100 of battery, brakes, engine and tires")
    driver_state: Mood
    ers: float = Field(ge=0, le=100, description="Unrounded Environmental Risk Score")

    @model_validator(mode="after")
    def all_components(self):
        missing = {"battery", "brakes", "engine", "tires"} - set(self.components)
        if missing:
            raise ValueError(f"components missing {sorted(missing)}")
        if any(not 0 <= v <= 100 for v in self.components.values()):
            raise ValueError("component health must be within 0-100")
        return self


Recommendation = Literal["Emergency Alert", "Take Rest", "Slow Down", "Vehicle Service", "Safe Driving"]
Component = Literal["battery", "brakes", "engine", "tires"]


class ExplainIn(Strict):
    """The `explanation_facts` object of a snapshot (as returned by /assess or stored in Supabase)."""
    recommendation: Recommendation
    priority: int = Field(ge=1, le=5)
    because: list[str] = Field(max_length=12)
    vhs: float = Field(ge=0, le=100)
    component_health: dict[Component, float]
    component_sources: dict[Component, str] = {}
    driver_reported_mood: Mood
    driver_model_class: Literal["normal", "stressed_agitated", "fatigued", "high_risk"] | None = None
    ers: float = Field(ge=0, le=100)
    environment_inputs: dict[str, str | float | int | None] = {}
    instructions_for_llm: str | None = None


class ChatMessage(Strict):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


class ChatIn(Strict):
    """A conversation turn. `facts` is the current assessment's `explanation_facts` (omit before the first one)."""
    mode: Literal["chat", "briefing"] = "chat"
    messages: list[ChatMessage] = Field(default_factory=list, max_length=60)
    facts: ExplainIn | None = None

    @model_validator(mode="after")
    def needs(self):
        if self.mode == "briefing" and self.facts is None:
            raise ValueError("briefing needs facts")
        if self.mode == "chat" and not any(m.role == "user" for m in self.messages):
            raise ValueError("chat needs at least one driver message")
        return self


# ---------------------------------------------------------------- account
class LoginIn(Strict):
    login_id: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class RefreshIn(Strict):
    refresh_token: str = Field(..., min_length=1, max_length=2048)


class RegisterIn(Strict):
    login_id: str = Field(..., min_length=3, max_length=32,
                          description="3-32 characters: letters, digits, dot, dash or underscore")
    password: str = Field(..., min_length=8, max_length=72)
    display_name: str | None = Field(None, max_length=60)


class ChangePasswordIn(Strict):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=72)

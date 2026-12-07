"""CARA core: digital twins, Environmental Risk Score, decision engine and aggregator (framework-independent).

The FastAPI service (next phase) wraps this package; it can also be used directly from Python.
"""

from .aggregator import CaraAggregator
from .decision_engine import driver_from_state, evaluate_decision
from .driver_twin import DriverObservation, DriverTwin
from .environment_twin import EnvironmentObservation, EnvironmentTwin, compute_ers, density_from_volume
from .vehicle_twin import (BrakeInput, DirectValue, EngineInput, TyreInput, VehicleObservation, VehicleProfile,
                           VehicleTwin, compute_vhs)

__all__ = ["CaraAggregator", "evaluate_decision", "driver_from_state", "DriverObservation", "DriverTwin",
           "EnvironmentObservation", "EnvironmentTwin", "compute_ers", "density_from_volume", "BrakeInput",
           "DirectValue", "EngineInput", "TyreInput", "VehicleObservation", "VehicleProfile", "VehicleTwin",
           "compute_vhs"]

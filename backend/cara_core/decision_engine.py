"""CARA decision engine: the Table II decision rules of the research draft, highest priority first.

    P1 Emergency Alert  (brake < 30 or engine < 25) and (driver Tired, Angry or Stressed, or ERS >= 60); or ERS >= 85
    P2 Take Rest        driver is Tired
    P3 Slow Down        ERS >= 60, or driver is Angry or Stressed
    P4 Vehicle Service  VHS < 60, or any component health < 40
    P5 Safe Driving     none of the above

This is a line-by-line port of evaluateDecision() in frontend/src/utils/decisionRules.js (parity is tested against the
JavaScript). It is DETERMINISTIC: the safety-relevant recommendation is always decided here, never by the LLM. The LLM
may only explain the result it receives. CARA is ADVISORY ONLY: it does not control the vehicle.

The draft states that these thresholds are design choices of the prototype that have not been validated against real
driving. The frontend's weighted "composite" (driver 0.40 / environment 0.35 / vehicle 0.25) is an illustrative
placeholder that plays no part in the decision, so it is not ported.
"""

from __future__ import annotations

from .config import COMPONENT_KEYS, PRIORITY_NAMES, RULE_TEXT, TABLE_II, round1, snap
from .vehicle_twin import compute_vhs

COMPONENT_LABELS = {"battery": "Battery", "brakes": "Brakes", "engine": "Engine / Powertrain",
                    "tires": "Tires & Chassis"}


def js_num(x: float) -> str:
    """String form of a number as JavaScript prints it (25 -> '25', 25.5 -> '25.5')."""
    x = float(x)
    return str(int(x)) if x.is_integer() else repr(x)


def show_near(x: float, threshold: float) -> str:
    """showNear() of numeric.js: never let display rounding make a value look equal to a threshold it is not."""
    r = round1(x)
    return f"{snap(x):.2f}" if r == threshold and snap(x) != threshold else js_num(r)


def driver_from_state(state: str) -> dict:
    """Driver condition from a single reported state (the frontend's input)."""
    return {"reported_mood": state, "tired": state == "Tired", "agitated": state in ("Angry", "Stressed"),
            "reasons": {"tired": ["driver Tired"] if state == "Tired" else [],
                        "agitated": [f"driver {state}"] if state in ("Angry", "Stressed") else []}}


def evaluate_decision(health: dict, driver: dict, ers_exact: float) -> dict:
    """health: {battery, brakes, engine, tires} 0-100; driver: DriverTwin.assess() output or driver_from_state();
    ers_exact: UNROUNDED ERS. Thresholds are compared with unrounded (snapped) values, as in the frontend."""
    ers = snap(ers_exact)
    vhs_exact = compute_vhs(health)
    tired, agitated = bool(driver["tired"]), bool(driver["agitated"])
    impaired = tired or agitated
    driver_reasons = list(dict.fromkeys(driver["reasons"]["tired"] + driver["reasons"]["agitated"]))
    brake_critical = health["brakes"] < TABLE_II["brake_critical"]
    engine_critical = health["engine"] < TABLE_II["engine_critical"]
    low = [k for k in COMPONENT_KEYS if health[k] < TABLE_II["component_service"]]

    emergency = ((brake_critical or engine_critical) and (impaired or ers >= TABLE_II["ers_slow_down"])) \
        or ers >= TABLE_II["ers_emergency"]
    rest = tired
    slow = ers >= TABLE_II["ers_slow_down"] or agitated
    service = vhs_exact < TABLE_II["vhs_service"] or bool(low)

    because: list[str] = []
    if emergency:
        priority = 1
        if ers >= TABLE_II["ers_emergency"]:
            because.append(f"ERS {show_near(ers, 85)} ≥ 85")
        else:
            if brake_critical:
                because.append(f"brake health {show_near(health['brakes'], 30)} < 30")
            if engine_critical:
                because.append(f"engine health {show_near(health['engine'], 25)} < 25")
            because += driver_reasons if impaired else [f"ERS {show_near(ers, 60)} ≥ 60"]
    elif rest:
        priority = 2
        because = ["driver state is Tired"] if driver.get("reported_mood") == "Tired" else driver["reasons"]["tired"]
    elif slow:
        priority = 3
        if ers >= TABLE_II["ers_slow_down"]:
            because.append(f"ERS {show_near(ers, 60)} ≥ 60")
        because += driver["reasons"]["agitated"]
    elif service:
        priority = 4
        if vhs_exact < TABLE_II["vhs_service"]:
            because.append(f"VHS {show_near(vhs_exact, 60)} < 60")
        because += [f"{COMPONENT_LABELS[k].lower()} health {show_near(health[k], 40)} < 40" for k in low]
    else:
        priority = 5
        because = ["no condition matched"]

    return {
        "priority": priority,
        "recommendation": PRIORITY_NAMES[priority],
        "rule": RULE_TEXT[priority],
        "because": "; ".join(because),
        "because_list": because,
        "conditions": {"emergency": emergency, "take_rest": rest, "slow_down": slow, "vehicle_service": service},
        "inputs": {"health": dict(health), "vhs_exact": vhs_exact, "vhs": round1(vhs_exact), "ers_exact": ers,
                   "ers": round1(ers), "driver_tired": tired, "driver_agitated": agitated},
        "decided_by": "deterministic Table II rules (cara_core.decision_engine); not by an LLM or an ML model",
        "advisory_only": True,
    }

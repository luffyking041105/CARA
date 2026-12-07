# CARA backend: digital twins and decision engine

`cara_core/` is the framework-independent core of CARA. The FastAPI service (next phase) will wrap it, and it can
also be called directly from Python. It loads the trained models from `ml/models/` (see `ml/MODEL_REGISTRY.md`).

```
backend/
├── cara_core/
│   ├── config.py            VHS / ERS weights, Table II thresholds, model names (mirrored from the frontend)
│   ├── model_store.py       loads and caches trained model bundles
│   ├── vehicle_twin.py      battery (M01 + M03 next-check forecast), engine (M05), brakes (M07), tyres (M09)
│   │                        -> VHS (Eq. 1); every model value carries its expected error and a confidence flag
│   ├── driver_twin.py       reported mood + wellness model M11 (high-risk threshold); optional stress model M12
│   ├── telematics.py        raw speed trace -> trip statistics, driver behaviour, brake/tyre driving windows
│   ├── demo_scenarios.py    labelled demo inputs from real NASA engines / battery cells and VED trips
│   ├── environment_twin.py  Environmental Risk Score (Eq. 2): weighted score, not a trained model
│   ├── decision_engine.py   Table II rules, deterministic, advisory only
│   └── aggregator.py        runs all twins + decision engine -> one snapshot (+ facts for the LLM)
└── tests/
    ├── test_decision_engine.py    rules, formulas, and parity with the frontend JavaScript (1,050 cases)
    ├── test_twins_models.py       twins reproduce each model's saved held-out predictions from raw inputs
    ├── test_telematics.py         live trip statistics identical to preprocessing on 86 real VED trips
    ├── test_forecast_and_demo.py  battery LSTM inputs = training windows; demos; confidence flags; M12 parity
    └── js_parity/run_frontend_rules.mjs
```

## Run

```bash
pip install -r backend/requirements.txt              # add `tensorflow` for the battery forecast (M03)
python -m unittest discover -s backend/tests -v      # Node.js needed for the frontend parity test
```

```python
import sys; sys.path.insert(0, "backend")
from cara_core import *

snapshot = CaraAggregator().assess(
    VehicleObservation(battery=DirectValue(94, "simulated"), engine=DirectValue(98, "simulated"),
                       brakes=DirectValue(91, "simulated"), tires=DirectValue(95, "simulated")),
    DriverObservation(reported_mood="Normal", reported_fatigue=85, hour_of_day=3.0, continuous_driving_min=240,
                      sleep_hours=4, behaviour={"harsh_brakes_per_100km": 4, "harsh_accels_per_100km": 2,
                                                "speed_std_kmh": 20, "stops_per_km": 0.5}),
    EnvironmentObservation("Rain", "Wet", visibility_km=7.5, traffic_density=0.42),
)
snapshot["decision"]["recommendation"]   # 'Take Rest': the wellness model flags high risk (4 h sleep, 3 a.m.) although the driver reported 'Normal'
```

## Design rules this code enforces

- **The safety decision is deterministic.** `decision_engine.py` applies Table II exactly as the frontend does (parity
  tested). ML models only supply component health and the driver condition; the LLM (later phase) receives only
  `snapshot["explanation_facts"]` and may only explain the outcome.
- **The model can add a driver warning but never remove one.** In mode `reported+model` (default), the driver counts as
  Tired or agitated if the reported mood *or* the wellness model says so. Mode `reported` uses the mood only,
  identical to the frontend prototype.
- **Provenance travels with every value.** Each component reports `source` (`model`, or the given source such as
  `simulated`) and the model's data label (REAL / PROXY / SYNTHETIC), so the UI can label simulated information.
- **Not a diagnosis, and no facial emotion recognition.** Mood and fatigue are self-reported inputs.
- **ERS is a weighted score.** `cara_env_risk_weighted_v1` uses the draft's weights unchanged. The evidence report
  `ml/analysis/reports/ers_evidence.md` compares them with real UK collision and I-94 traffic data.

## Demo data (software-only project)

There is no car to read from, so `demo_scenarios.py` feeds the twins **real public records**: NASA C-MAPSS test
engines, NASA battery cells and recorded VED trips. It returns a `demo_label` (for example "DEMONSTRATION: NASA
C-MAPSS test engine FD001_031 ... not a car engine") and the true value, so the UI can show prediction vs truth.
Nothing in the demo is invented.

## Inputs each twin needs (for model-based values)

| Component | Input | Note |
|---|---|---|
| Battery | the 10 M01 features (charge throughput, cycles, days, temperatures, charge/discharge statistics) | lab Li-ion cells |
| Engine | C-MAPSS-format sensor history (cycle, 3 operating settings, 14 sensors) + fault-mode count | PROXY: demo with NASA test engines |
| Brakes | vehicle type and mass, km since pad replacement, driving windows since replacement | windows from trip statistics |
| Tyres | as brakes + TPMS pressure, days since inflation | |
| Battery forecast | at least 4 capacity checks (SOH, cumulative Ah) + Ah planned until the next check | next check only |
| Driver | reported mood and fatigue (0-100), decimal hour, minutes driving, and the current trip's speed trace (`trip_samples`) or the 4 behaviour statistics; sleep and heart rate optional | without behaviour data the twin falls back to the reported mood |
| Driver stress (optional) | 60-s physiology window (heart rate, foot skin conductance, respiration, EMG) + the driver's rest baseline | informational; not used by Table II |
| Environment | weather (Clear/Rain/Fog/Storm), road (Dry/Wet/Icy), visibility km, traffic density 0-1 or vehicles per hour | |

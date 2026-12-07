# M08 · `cara_veh_brake_health_xgb_v1`

**Brake-pad health regressor (XGBoost)**

Generated 2026-12-07 05:49 UTC by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
Estimate brake-pad health (0-100 %) for the CARA Vehicle Digital Twin from telematics and TPMS data, so inspections can be recommended before the component is worn out.

## Training data
cara_synth_vehicle_component_wear_v1: 319 real VED vehicles, 23925 inspection snapshots over a simulated 150,000 km each.

**Data status:** SYNTHETIC labels (physics-motivated wear simulation) driven by REAL driving behaviour from VED. No open dataset of brake or tyre wear exists. Report results as simulation-based.

## Target
`brake_health_pct`: simulated true brake-pad health (100 = new, 0 = replacement limit).

## Features
- `vehicle_mass_kg`
- `regen_braking`
- `type_ICE`
- `type_HEV`
- `type_PHEV`
- `type_EV`
- `km_since_pad_replacement`
- `braking_energy_mj_per_100km_window`
- `harsh_brakes_per_100km_window`
- `stops_per_km_window`
- `highway_share_window`
- `pad_avg_braking_energy_mj_per_100km`
- `pad_avg_harsh_brakes_per_100km`
- `pad_avg_stops_per_km`
- `pad_avg_highway_share`

## Method
XGBoost; grid `{'n_estimators': [600], 'max_depth': [4, 6], 'learning_rate': [0.05], 'subsample': [0.8], 'colsample_bytree': [0.8], 'min_child_weight': [5]}`; selected `{'n_estimators': 600, 'max_depth': 6, 'learning_rate': 0.05, 'subsample': 0.8, 'colsample_bytree': 0.8, 'min_child_weight': 5}` by 5-fold GroupKFold (by vehicle).

## Validation
20 % of vehicles held out entirely as the test set; tuning on the other 80 % only.

## Results
Held-out vehicles (health percentage points):

| Model | MAE | RMSE | R² |
|---|---|---|---|
| Training-mean baseline | 24.859 | 28.734 | -0.000 |
| Mileage-only linear baseline (service interval) | 12.163 | 15.147 | 0.722 |
| Random Forest (cara_veh_brake_health_rf_v1) | 6.162 | 8.920 | 0.904 |
| XGBoost (cara_veh_brake_health_xgb_v1) | 7.065 | 10.113 | 0.876 |

This model per vehicle type:

| Model | MAE | RMSE | R² |
|---|---|---|---|
| ICE | 6.670 | 9.715 | 0.885 |
| HEV | 7.262 | 9.784 | 0.885 |
| PHEV | 4.346 | 5.541 | 0.966 |
| EV | 16.323 | 19.966 | 0.520 |

## Limitations
- Labels come from a simulator; the model can only be as right as the wear assumptions.
- Hidden per-vehicle factors (pad / tyre compound, alignment, leak rate) bound achievable accuracy.
- Needs validation against real inspection records before any real-world use.

## Files
- `model.joblib`
- `metrics.json`
- `predictions_test.csv`
- `figures/actual_vs_predicted_test.png`
- `figures/feature_importance.png`

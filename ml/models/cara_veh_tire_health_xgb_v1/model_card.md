# M10 · `cara_veh_tire_health_xgb_v1`

**Tyre-tread health regressor (XGBoost)**

Generated 2026-12-07 05:52 UTC by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
Estimate tyre-tread health (0-100 %) for the CARA Vehicle Digital Twin from telematics and TPMS data, so inspections can be recommended before the component is worn out.

## Training data
cara_synth_vehicle_component_wear_v1: 319 real VED vehicles, 23925 inspection snapshots over a simulated 150,000 km each.

**Data status:** SYNTHETIC labels (physics-motivated wear simulation) driven by REAL driving behaviour from VED. No open dataset of brake or tyre wear exists. Report results as simulation-based.

## Target
`tyre_health_pct`: simulated true tyre-tread health (100 = new, 0 = replacement limit).

## Features
- `vehicle_mass_kg`
- `regen_braking`
- `type_ICE`
- `type_HEV`
- `type_PHEV`
- `type_EV`
- `km_since_tyre_replacement`
- `tpms_pressure_psi`
- `days_since_tyre_inflation`
- `mean_pressure_deviation_pct_window`
- `harsh_brakes_per_100km_window`
- `harsh_accels_per_100km_window`
- `highway_share_window`
- `mean_ambient_temp_c_window`
- `tyre_avg_mean_pressure_deviation_pct`
- `tyre_avg_harsh_accels_per_100km`
- `tyre_avg_harsh_brakes_per_100km`
- `tyre_avg_highway_share`
- `tyre_avg_mean_ambient_temp_c`

## Method
XGBoost; grid `{'n_estimators': [600], 'max_depth': [4, 6], 'learning_rate': [0.05], 'subsample': [0.8], 'colsample_bytree': [0.8], 'min_child_weight': [5]}`; selected `{'n_estimators': 600, 'max_depth': 4, 'learning_rate': 0.05, 'subsample': 0.8, 'colsample_bytree': 0.8, 'min_child_weight': 5}` by 5-fold GroupKFold (by vehicle).

## Validation
20 % of vehicles held out entirely as the test set; tuning on the other 80 % only.

## Results
Held-out vehicles (health percentage points):

| Model | MAE | RMSE | R² |
|---|---|---|---|
| Training-mean baseline | 24.534 | 28.423 | -0.000 |
| Mileage-only linear baseline (service interval) | 7.687 | 10.881 | 0.853 |
| Random Forest (cara_veh_tire_health_rf_v1) | 6.038 | 8.533 | 0.910 |
| XGBoost (cara_veh_tire_health_xgb_v1) | 6.981 | 9.517 | 0.888 |

This model per vehicle type:

| Model | MAE | RMSE | R² |
|---|---|---|---|
| ICE | 7.199 | 9.828 | 0.881 |
| HEV | 6.293 | 8.578 | 0.909 |
| PHEV | 4.949 | 5.682 | 0.957 |
| EV | 10.611 | 13.239 | 0.779 |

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

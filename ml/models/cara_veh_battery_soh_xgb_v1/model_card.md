# M02 · `cara_veh_battery_soh_xgb_v1`

**Battery State of Health regressor (XGBoost)**

Generated 2026-12-07 05:33 UTC by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
Estimate the battery State of Health (SOH, %) for the CARA Vehicle Digital Twin from statistics of normal charge / discharge operation, without a dedicated capacity test.

## Training data
NASA PCoE Randomized Battery Usage 2 (Room Temperature Random Walk): 4 Li-ion 18650 cells (RW3-RW6), 138 capacity checks with a preceding normal-use window.

**Data status:** REAL laboratory data (direct match for battery degradation; small cells, not an automotive pack).

## Target
`soh_pct` = measured reference capacity / first measured capacity of the cell x 100.

## Features
- `cumulative_ah_discharged`
- `rw_cycles_completed`
- `elapsed_days`
- `rw_temp_mean_c`
- `rw_charge_ah_mean`
- `rw_charge_duration_mean_min`
- `rw_discharge_ah_per_cycle`
- `rw_discharge_voltage_mean_v`
- `rw_discharge_current_mean_a`
- `rw_temp_max_c`

## Method
XGBoost regressor. Hyperparameter grid: `{'n_estimators': [300], 'max_depth': [2, 4], 'learning_rate': [0.03, 0.1], 'subsample': [0.8], 'min_child_weight': [1, 3]}`. Final hyperparameters: `{'learning_rate': 0.03, 'max_depth': 4, 'min_child_weight': 1, 'n_estimators': 300, 'subsample': 0.8}` (most frequently selected across outer folds), refit on all cells.

## Validation
Leave-one-cell-out: 4 folds, each predicting an unseen cell. Inner leave-one-cell-out on the 3 training cells selects hyperparameters (nested CV). Features measured during the reference test itself are excluded to avoid label leakage.

## Results
Leave-one-cell-out results (SOH percentage points):

| Model | MAE | RMSE | R² |
|---|---|---|---|
| mean (usage) | 9.811 | 11.570 | -0.030 |
| linear (usage) | 1.415 | 1.969 | 0.970 |
| rf (usage) | 1.238 | 1.788 | 0.975 |
| xgb (usage) | 1.318 | 1.887 | 0.973 |
| mean (operation) | 9.811 | 11.570 | -0.030 |
| linear (operation) | 2.167 | 4.283 | 0.859 |
| rf (operation) | 1.297 | 1.797 | 0.975 |
| xgb (operation) | 1.403 | 1.989 | 0.970 |

`usage` = usage features only (prognosis); `operation` = usage + normal-use behaviour (estimation, this model).

## Limitations
- Only 4 cells and 138 labelled checks: metrics have wide uncertainty.
- Laboratory cells at room temperature under one random-walk protocol; not an EV pack.
- SOH is relative to the first measured capacity because NASA gives no rated capacity.
- Charge-based features assume a full recharge after each random-walk discharge.

## Files
- `model.joblib`
- `metrics.json`
- `predictions.csv`
- `figures/actual_vs_predicted_loco.png`
- `figures/feature_importance.png`

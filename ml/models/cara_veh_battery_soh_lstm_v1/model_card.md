# M03 · `cara_veh_battery_soh_lstm_v1`

**Battery SOH degradation forecaster (LSTM)**

Generated 2026-12-07 07:00 UTC by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
Forecast how the battery State of Health will evolve with further use, for the battery-degradation trend in the CARA Vehicle Digital Twin.

## Training data
NASA PCoE Randomized Battery Usage 2: 4 Li-ion cells, 146 chronological capacity checks.

**Data status:** REAL laboratory data, chronologically ordered (spec: LSTM only on time-ordered data).

## Target
Change in `soh_pct` from the last observed check to the next check (model output scaled by 1/10).

## Features
- `soh / 100`
- `cumulative_ah_discharged / 1000`
- `Ah discharged until the next check / 100`

## Method
Sequence window of 4 checks -> LSTM(32, L2 1e-4) -> Dropout 0.1 -> Dense(16, ReLU) -> Dense(1). Adam 1e-3, MSE loss, batch 16, up to 400 epochs with early stopping (patience 40) on the chronologically last 20 % of each training cell. Ensemble of 5 seeds, averaged.

## Validation
Leave-one-cell-out (4 folds). Full-trajectory rollout starts from the first 4 checks of the unseen cell and feeds predictions back recursively.

## Results
One-step-ahead forecast on unseen cells (SOH percentage points):

| Model | MAE | RMSE | R² |
|---|---|---|---|
| LSTM ensemble (this model) | 0.998 | 1.656 | 0.976 |
| Persistence baseline | 1.561 | 2.222 | 0.957 |
| Local linear trend baseline | 1.169 | 2.152 | 0.959 |

Full-trajectory rollout from the first 4 checks:

| Model | MAE | RMSE | R² |
|---|---|---|---|
| LSTM rollout (this model) | 3.655 | 4.641 | 0.810 |
| Global linear fade baseline | 2.604 | 3.316 | 0.903 |

## Limitations
- 146 checks from 4 cells: a small sequence dataset; results are indicative.
- Single laboratory protocol at room temperature.
- Future usage (Ah until the next check) is assumed known, as a planned-usage scenario.

## Files
- `model_seed0.keras`
- `model_seed1.keras`
- `model_seed2.keras`
- `model_seed3.keras`
- `model_seed4.keras`
- `metrics.json`
- `predictions_one_step.csv`
- `predictions_rollout.csv`
- `figures/actual_vs_predicted_one_step.png`
- `figures/trajectory_rollout_loco.png`
- `figures/learning_curve_final_seed0.png`

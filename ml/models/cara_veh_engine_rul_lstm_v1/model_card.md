# M06 · `cara_veh_engine_rul_lstm_v1`

**Engine remaining-useful-life model (stacked LSTM)**

Generated 2026-12-07 05:58 UTC by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
Sequence model of engine degradation; compared with the tree models M04 / M05 on the same test set.

## Training data
NASA C-MAPSS FD001-FD004: 709 training engines; 707 official test engines.

**Data status:** PROXY: simulated aircraft turbofan engines, NOT passenger-car engines.

## Target
`rul_capped` / 125 (output rescaled to cycles).

## Features
- `sensor_2 (regime-normalised)`
- `sensor_3 (regime-normalised)`
- `sensor_4 (regime-normalised)`
- `sensor_7 (regime-normalised)`
- `sensor_8 (regime-normalised)`
- `sensor_9 (regime-normalised)`
- `sensor_11 (regime-normalised)`
- `sensor_12 (regime-normalised)`
- `sensor_13 (regime-normalised)`
- `sensor_14 (regime-normalised)`
- `sensor_15 (regime-normalised)`
- `sensor_17 (regime-normalised)`
- `sensor_20 (regime-normalised)`
- `sensor_21 (regime-normalised)`
- `cycle / 400`

## Method
Window 30 -> [Gaussian input noise] -> LSTM(u1, sequences) -> Dropout -> LSTM(u2) -> Dropout -> Dense(32, ReLU) -> Dense(1). Two configurations `{'A_stacked_64_32': {'units': (64, 32), 'dropout': 0.2, 'l2': 0.0, 'noise': 0.0, 'lr': 0.001}, 'B_regularised_32_16': {'units': (32, 16), 'dropout': 0.3, 'l2': 0.0001, 'noise': 0.05, 'lr': 0.0005}}` were trained; **A_stacked_64_32** was selected by validation RMSE ({'A_stacked_64_32': 17.5, 'B_regularised_32_16': 20.47}). MSE loss, batch 256, max 60 epochs, early stopping (patience 8), learning rate halved on plateau. Single seed.

## Validation
Early stopping and configuration choice on 15 % of training engines (grouped by engine). The official test set is evaluated once for the selected configuration. (Configuration A was also evaluated on the test set in an earlier run, test RMSE 14.79; selection here uses validation only.)

## Results
Official test set, 707 engines (RUL cycles):

| Model | MAE | RMSE | R² |
|---|---|---|---|
| LSTM (this model) | 11.433 | 14.786 | 0.877 |
| cara_veh_engine_rul_rf_v1 | 9.488 | 13.118 | 0.903 |
| cara_veh_engine_rul_xgb_v1 | 8.945 | 12.572 | 0.911 |

This model per subset:

| Model | MAE | RMSE | R² | PHM08_SCORE |
|---|---|---|---|---|
| FD001 | 10.631 | 14.463 | 0.870 | 283.899 |
| FD002 | 11.913 | 15.230 | 0.874 | 732.902 |
| FD003 | 10.035 | 12.894 | 0.892 | 211.940 |
| FD004 | 11.818 | 15.154 | 0.876 | 785.204 |

## Limitations
- Proxy domain (aircraft turbofan simulation).
- Single training seed; seed variance not measured.
- Engines with fewer than 30 cycles are edge-padded.

## Files
- `model.keras`
- `metrics.json`
- `predictions_test.csv`
- `figures/actual_vs_predicted_test.png`
- `figures/learning_curve.png`

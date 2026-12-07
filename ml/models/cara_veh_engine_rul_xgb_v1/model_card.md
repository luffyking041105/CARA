# M05 · `cara_veh_engine_rul_xgb_v1`

**Engine remaining-useful-life regressor (XGBoost)**

Generated 2026-12-07 07:04 UTC by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
Estimate remaining useful life (and the derived 0-100 engine health) from engine sensor history. In CARA it develops and benchmarks the engine-health pipeline that the Vehicle Digital Twin uses.

## Training data
NASA C-MAPSS FD001-FD004 training engines (709 engines, 160,359 cycles); evaluated on NASA's 707 official test engines.

**Data status:** PROXY: simulated aircraft turbofan engines, NOT passenger-car engines. Do not report as car results.

## Target
`rul_capped` = min(remaining useful life, 125) cycles. `health_pct` = rul_capped / 1.25.

## Features
- `cycle`
- `fault_modes`
- `sensor_2_last`
- `sensor_2_mean30`
- `... 44 in total: last value, 30-cycle mean and slope of 14 regime-normalised sensors, cycle, fault-mode count`

## Method
XGBoost. Grid `{'n_estimators': [600], 'max_depth': [4, 6], 'learning_rate': [0.05], 'subsample': [0.8], 'colsample_bytree': [0.7], 'min_child_weight': [5, 20]}`; selected `{'n_estimators': 600, 'max_depth': 6, 'learning_rate': 0.05, 'subsample': 0.8, 'colsample_bytree': 0.7, 'min_child_weight': 5}` by 3-fold GroupKFold (by engine) on training data.

## Validation
Hyperparameters chosen without the test set. Test = last cycle of each official test engine, the standard C-MAPSS benchmark protocol.

## Results
Official test set, all 707 engines (RUL cycles):

| Model | MAE | RMSE | R² |
|---|---|---|---|
| Training-mean baseline | 37.389 | 44.650 | -0.126 |
| Linear (ridge) baseline | 17.638 | 22.011 | 0.726 |
| Random Forest (cara_veh_engine_rul_rf_v1) | 9.488 | 13.118 | 0.903 |
| XGBoost (cara_veh_engine_rul_xgb_v1) | 8.945 | 12.572 | 0.911 |

This model per subset:

| Model | MAE | RMSE | R² | PHM08_SCORE |
|---|---|---|---|---|
| FD001 | 8.614 | 11.965 | 0.911 | 230.208 |
| FD002 | 9.193 | 12.604 | 0.914 | 700.275 |
| FD003 | 8.675 | 11.748 | 0.910 | 239.424 |
| FD004 | 8.930 | 13.088 | 0.907 | 826.799 |

## Limitations
- Proxy domain (aircraft turbofan simulation).
- RUL cap of 125 is a modelling convention.
- One model across all subsets; per-subset specialised models can score better on FD002/FD004.

## Files
- `model.joblib`
- `metrics.json`
- `predictions_test.csv`
- `figures/actual_vs_predicted_test.png`
- `figures/feature_importance.png`

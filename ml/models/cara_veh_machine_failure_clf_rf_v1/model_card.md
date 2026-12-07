# M13 · `cara_veh_machine_failure_clf_rf_v1`

**Rare-failure classifier (AI4I 2020, proxy)**

Generated 2026-12-07 07:20 UTC by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
Demonstrate and evaluate CARA's failure-risk classification method on a public labelled failure dataset. Not loaded by the CARA twins.

## Training data
AI4I 2020 Predictive Maintenance Dataset, 10,000 rows, 339 failures.

**Data status:** PROXY: synthetic milling-machine data (published as synthetic by its authors), NOT vehicle data.

## Target
`machine_failure` (0 / 1).

## Features
- `quality_L`
- `quality_M`
- `quality_H`
- `air_temperature_k`
- `process_temperature_k`
- `rotational_speed_rpm`
- `torque_nm`
- `tool_wear_min`
- `power_w`
- `temperature_difference_k`

## Method
RandomForestClassifier (class_weight=balanced_subsample); algorithm and parameters `{'n_estimators': 400, 'max_depth': None, 'min_samples_leaf': 1, 'max_features': 0.5}` chosen over RF and XGBoost grids by 5-fold CV average precision (0.877); decision threshold 0.43 from out-of-fold predictions.

## Validation
Stratified 80 / 20 split; test set used once. Failure-mode columns excluded (leakage).

## Results
Held-out test set (2,000 rows):

| Model | Avg. precision | ROC-AUC | Precision | Recall | F1 |
|---|---|---|---|---|---|
| Always 'no failure' | 0.034 | 0.500 | 0.000 | 0.000 | 0.000 |
| Logistic regression | 0.466 | 0.934 | 0.533 | 0.471 | 0.500 |
| Random Forest (cara_veh_machine_failure_clf_rf_v1) | 0.862 | 0.966 | 0.945 | 0.765 | 0.846 |

## Limitations
- Synthetic machine data; the numbers do not transfer to vehicles.
- Failure rules in AI4I are deterministic functions of the inputs, which makes the task easier than real failure prediction.

## Files
- `model.joblib`
- `metrics.json`
- `predictions_test.csv`
- `figures/precision_recall_test.png`
- `figures/feature_importance.png`

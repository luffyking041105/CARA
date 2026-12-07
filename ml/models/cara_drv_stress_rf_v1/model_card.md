# M12 · `cara_drv_stress_rf_v1`

**Driving-stress classifier from physiology (Random Forest)**

Generated 2026-12-07 06:31 UTC by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
Optional physiological stress signal for the CARA Driver Twin when a wearable provides heart rate, skin conductance, respiration and muscle activity. Informational: it is NOT an input to the Table II decision rules in this version.

## Training data
PhysioNet drivedb, 9 real drives accepted by the protocol checks (drive06, drive07, drive08, drive09, drive10, drive11, drive12, drive13, drive15); rejected: drive01, drive02, drive03, drive04, drive05, drive14, drive16, drive17a, drive17b (reasons in labelling_report.json).

**Data status:** REAL physiological recordings during real driving (Boston, 1990s study). Labels are the study protocol's stress ratings of each drive period, not per-minute self-reports.

## Target
`stress_level`: low (rest) / medium (highway) / high (city).

## Features
- `hr_bpm_mean_delta`
- `hr_bpm_std_delta`
- `hr_bpm_slope_per_min_delta`
- `foot_gsr_mean_delta`
- `foot_gsr_std_delta`
- `foot_gsr_slope_per_min_delta`
- `resp_mean_delta`
- `resp_std_delta`
- `resp_slope_per_min_delta`
- `emg_rms_mean_delta`
- `emg_rms_std_delta`
- `emg_rms_slope_per_min_delta`
- `hr_bpm_mean_ratio`
- `foot_gsr_mean_ratio`

## Method
RandomForestClassifier, class_weight=balanced; grid `{'n_estimators': [300], 'max_depth': [None, 6], 'min_samples_leaf': [1, 5], 'max_features': ['sqrt', 0.5]}`; final parameters `{'n_estimators': 300, 'max_depth': 6, 'min_samples_leaf': 1, 'max_features': 0.5}`.

## Validation
Leave-one-record-out over the 9 drives with nested (inner leave-one-record-out) parameter selection. The first rest of each drive is used only as the driver's baseline.

## Results
Leave-one-drive-out:

| Model | Accuracy | Macro-F1 |
|---|---|---|
| Majority class | 0.541 | 0.234 |
| Heart rate only (logistic) | 0.539 | 0.511 |
| Logistic regression (all features) | 0.616 | 0.576 |
| Random Forest (cara_drv_stress_rf_v1) | 0.633 | 0.566 |

This model per level:

| Level | Precision | Recall | F1 | Windows |
|---|---|---|---|---|
| low | 0.586 | 0.642 | 0.613 | 106 |
| medium | 0.383 | 0.298 | 0.335 | 104 |
| high | 0.732 | 0.770 | 0.750 | 248 |

Macro-F1 per held-out drive: drive06 0.56, drive07 0.39, drive08 0.63, drive09 0.36, drive10 0.32, drive11 0.68, drive12 0.35, drive13 0.63, drive15 0.54

## Limitations
- Only 9 drives; results are indicative.
- drivedb does not identify drivers; repeated drivers would make results optimistic.
- Period-level labels: stress is assumed constant within a city / highway / rest period.
- Needs a skin-conductance sensor, which typical cars and many wearables do not have.
- Not a medical or psychological diagnosis.

## Files
- `model.joblib`
- `metrics.json`
- `predictions_loro.csv`
- `figures/confusion_matrix_loro.png`
- `figures/feature_importance.png`

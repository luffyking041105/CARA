# M11 · `cara_drv_wellness_rf_v1`

**Driver wellness classifier (Random Forest)**

Generated 2026-12-07 07:16 UTC by the CARA training pipeline. All numbers
below are genuine held-out results produced by the training script; nothing is hand-entered.

## Purpose
Classify the driver's current wellness for the CARA Driver Digital Twin from the mood and fatigue the driver reports, sleep, time of day, time driving, driving behaviour and optional heart rate. Feeds the decision engine (fatigued -> Take Rest, stressed_agitated -> Slow Down, high_risk -> highest priority).

## Training data
cara_synth_driver_wellness_v1: 60,000 simulated driving sessions (hidden-truth design).

**Data status:** SYNTHETIC labels from documented simulation assumptions; driving behaviour (VED) and heart-rate base (PhysioNet drivedb) are REAL. Report results as simulation-based. Not a medical or psychological diagnosis.

## Target
`wellness_class`: normal / stressed_agitated / fatigued / high_risk.

## Features
- `mood_normal`
- `mood_happy`
- `mood_tired`
- `mood_angry`
- `mood_stressed`
- `reported_fatigue`
- `sleep_provided`
- `sleep_hours`
- `hour_sin`
- `hour_cos`
- `continuous_driving_min`
- `harsh_brakes_per_100km`
- `harsh_accels_per_100km`
- `speed_std_kmh`
- `stops_per_km`
- `hr_provided`
- `heart_rate_bpm`

## Method
RandomForestClassifier, class_weight=balanced_subsample. Grid `{'n_estimators': [400], 'max_depth': [None, 14], 'min_samples_leaf': [1, 5], 'max_features': ['sqrt', 0.5]}`; selected `{'n_estimators': 400, 'max_depth': None, 'min_samples_leaf': 5, 'max_features': 'sqrt'}` by 5-fold stratified CV (macro-F1).

## Validation
Stratified 80 / 20 split; the test set is used once for the final evaluation.

## Results
Held-out test set:

| Model | Accuracy | Macro precision | Macro recall | Macro F1 |
|---|---|---|---|---|
| Majority-class baseline | 0.760 | 0.190 | 0.250 | 0.216 |
| Mood-only rule (frontend prototype) | 0.867 | 0.577 | 0.536 | 0.550 |
| Logistic regression | 0.838 | 0.570 | 0.722 | 0.604 |
| Random Forest (cara_drv_wellness_rf_v1) | 0.881 | 0.710 | 0.713 | 0.699 |

This model per class:

| Class | Precision | Recall | F1 | Test support |
|---|---|---|---|---|
| normal | 0.950 | 0.913 | 0.931 | 9119 |
| stressed_agitated | 0.735 | 0.795 | 0.764 | 2131 |
| fatigued | 0.600 | 0.820 | 0.693 | 623 |
| high_risk | 0.554 | 0.323 | 0.408 | 127 |

Confusion matrix: `figures/confusion_matrix_test.png`.

## Limitations
- Labels come from a simulator with assumed effect sizes and thresholds.
- Self-reported mood and fatigue are manual inputs; no camera-based detection is implemented.
- Needs validation with real, consented driver studies before any real-world use.

## Files
- `model.joblib`
- `metrics.json`
- `predictions_test.csv`
- `figures/confusion_matrix_test.png`
- `figures/feature_importance.png`

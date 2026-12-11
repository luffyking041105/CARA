# CARA results figures

Every figure is drawn by `results/make_result_figures.py` from the project's own data and saved model results (`dataset/processed/*`, `ml/models/*/metrics.json` and saved test predictions). Nothing was typed in by hand. Re-create them with:

```bash
python results/make_result_figures.py
```

Data labels: **REAL** = real measurements; **PROXY** = real data from a related domain (NASA aircraft engines, AI4I factory machine); **SYNTHETIC** = CARA's documented simulators, driven by real VED driving data. Results on SYNTHETIC data are simulation-based.

## 1. Data collection: what was gathered

- [01_datasets_collected_size_and_type.png](01_data_collection/01_datasets_collected_size_and_type.png)
- [02_ved_vehicles_and_trips_by_vehicle_type.png](01_data_collection/02_ved_vehicles_and_trips_by_vehicle_type.png)
- [03_drivedb_recordings_screening.png](01_data_collection/03_drivedb_recordings_screening.png)
- [04_battery_capacity_checks_per_cell.png](01_data_collection/04_battery_capacity_checks_per_cell.png)

## 2. Data analysis: what the data shows

- [01_battery_state_of_health_fade_per_cell.png](02_data_analysis/01_battery_state_of_health_fade_per_cell.png)
- [02_engine_life_length_by_subset.png](02_data_analysis/02_engine_life_length_by_subset.png)
- [03_engine_sensor_trend_before_failure_fd001.png](02_data_analysis/03_engine_sensor_trend_before_failure_fd001.png)
- [04_ved_trip_distance_and_duration.png](02_data_analysis/04_ved_trip_distance_and_duration.png)
- [05_ved_braking_energy_by_vehicle_type.png](02_data_analysis/05_ved_braking_energy_by_vehicle_type.png)
- [06_drivedb_heart_rate_by_stress_level.png](02_data_analysis/06_drivedb_heart_rate_by_stress_level.png)
- [07_stats19_collision_severity_by_condition.png](02_data_analysis/07_stats19_collision_severity_by_condition.png)
- [08_ai4i_failure_class_imbalance_and_modes.png](02_data_analysis/08_ai4i_failure_class_imbalance_and_modes.png)
- [09_ai4i_feature_correlation_heatmap.png](02_data_analysis/09_ai4i_feature_correlation_heatmap.png)
- [10_driver_wellness_class_balance.png](02_data_analysis/10_driver_wellness_class_balance.png)
- [11_reported_mood_vs_true_wellness_class.png](02_data_analysis/11_reported_mood_vs_true_wellness_class.png)
- [12_component_health_vs_distance_since_replacement.png](02_data_analysis/12_component_health_vs_distance_since_replacement.png)

## 3. Data preprocessing: cleaning, labelling and splitting

- [01_data_quality_issues_found_and_handled.png](03_data_preprocessing/01_data_quality_issues_found_and_handled.png)
- [02_engine_rul_target_capping.png](03_data_preprocessing/02_engine_rul_target_capping.png)
- [03_engine_regime_normalisation_before_after.png](03_data_preprocessing/03_engine_regime_normalisation_before_after.png)
- [04_drivedb_stress_labels_from_drive_protocol.png](03_data_preprocessing/04_drivedb_stress_labels_from_drive_protocol.png)
- [05_train_test_split_per_model.png](03_data_preprocessing/05_train_test_split_per_model.png)
- [06_synthetic_brake_and_tyre_health_labels.png](03_data_preprocessing/06_synthetic_brake_and_tyre_health_labels.png)

## 4. Model training: tuning, learning curves, important features

- [01_hyperparameter_search_cross_validation_scores.png](04_model_training/01_hyperparameter_search_cross_validation_scores.png)
- [02_engine_lstm_architecture_selection.png](04_model_training/02_engine_lstm_architecture_selection.png)
- [03_battery_lstm_learning_curve_loss_per_epoch.png](04_model_training/03_battery_lstm_learning_curve_loss_per_epoch.png)
- [04_engine_lstm_learning_curve_loss_per_epoch.png](04_model_training/04_engine_lstm_learning_curve_loss_per_epoch.png)
- [05_battery_feature_set_and_algorithm_comparison.png](04_model_training/05_battery_feature_set_and_algorithm_comparison.png)
- [06_feature_importance_M01_veh_battery_soh_rf.png](04_model_training/06_feature_importance_M01_veh_battery_soh_rf.png)
- [07_feature_importance_M05_veh_engine_rul_xgb.png](04_model_training/07_feature_importance_M05_veh_engine_rul_xgb.png)
- [08_feature_importance_M07_veh_brake_health_rf.png](04_model_training/08_feature_importance_M07_veh_brake_health_rf.png)
- [09_feature_importance_M09_veh_tire_health_rf.png](04_model_training/09_feature_importance_M09_veh_tire_health_rf.png)
- [10_feature_importance_M11_drv_wellness_rf.png](04_model_training/10_feature_importance_M11_drv_wellness_rf.png)
- [11_feature_importance_M12_drv_stress_rf.png](04_model_training/11_feature_importance_M12_drv_stress_rf.png)
- [12_feature_importance_M13_veh_machine_failure_clf_rf.png](04_model_training/12_feature_importance_M13_veh_machine_failure_clf_rf.png)

## 5. Model testing: held-out results against baselines

- [01_all_models_accuracy_precision_recall_f1.png](05_model_testing/01_all_models_accuracy_precision_recall_f1.png)
- [02_regression_models_rmse_vs_baselines.png](05_model_testing/02_regression_models_rmse_vs_baselines.png)
- [03_classification_models_f1_vs_baselines.png](05_model_testing/03_classification_models_f1_vs_baselines.png)
- [04_predicted_vs_actual_deployed_regression_models.png](05_model_testing/04_predicted_vs_actual_deployed_regression_models.png)
- [05_confusion_matrix_M11_driver_wellness.png](05_model_testing/05_confusion_matrix_M11_driver_wellness.png)
- [06_confusion_matrix_M11_with_high_risk_threshold.png](05_model_testing/06_confusion_matrix_M11_with_high_risk_threshold.png)
- [07_confusion_matrix_M12_driver_stress.png](05_model_testing/07_confusion_matrix_M12_driver_stress.png)
- [08_confusion_matrix_M13_machine_failure.png](05_model_testing/08_confusion_matrix_M13_machine_failure.png)
- [09_driver_wellness_high_risk_threshold_tradeoff.png](05_model_testing/09_driver_wellness_high_risk_threshold_tradeoff.png)
- [10_machine_failure_precision_recall_and_roc_curves.png](05_model_testing/10_machine_failure_precision_recall_and_roc_curves.png)
- [11_brake_tyre_error_by_vehicle_type.png](05_model_testing/11_brake_tyre_error_by_vehicle_type.png)
- [12_engine_rul_error_by_cmapss_subset.png](05_model_testing/12_engine_rul_error_by_cmapss_subset.png)
- [13_battery_lstm_next_check_forecast_per_cell.png](05_model_testing/13_battery_lstm_next_check_forecast_per_cell.png)

`05_model_testing/all_models_accuracy_precision_recall_f1.csv` holds the numbers behind figure 05/01.

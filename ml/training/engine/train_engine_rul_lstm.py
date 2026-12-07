"""Train M06 cara_veh_engine_rul_lstm_v1: stacked-LSTM remaining-useful-life model (NASA C-MAPSS, PROXY data).

Input     : trailing 30-cycle windows of 14 regime-normalised sensors + scaled cycle number (engine_features.py).
Target    : rul_capped / 125 (min(RUL, 125) cycles, scaled to 0-1).
Validation: 15 % of TRAINING engines (whole engines, GroupShuffleSplit) for early stopping; the official test set is
            used only once, for the final evaluation (last window of each of the 707 test engines).
Comparison: the tree models M04 / M05 are evaluated on exactly the same 707 test engines.

Run from the repository root:  python ml/training/engine/train_engine_rul_lstm.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import json  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import tensorflow as tf  # noqa: E402
from sklearn.model_selection import GroupShuffleSplit  # noqa: E402

from common_training import (MODELS_DIR, SEED, cmapss_score, get_logger, metrics_table, model_dir,  # noqa: E402
                             plot_actual_vs_predicted, plot_history, regression_metrics, save_json, set_seed,
                             write_model_card)
from engine_features import SENSORS, TARGET, WINDOW, load, sequences  # noqa: E402

log = get_logger("engine_lstm")
NAME, MODEL_ID = "cara_veh_engine_rul_lstm_v1", "M06"
CAP, EPOCHS, BATCH, PATIENCE = 125.0, 60, 256, 8


# Two architectures are compared on the VALIDATION engines only; the test set is evaluated once, for the winner.
CONFIGS = {
    "A_stacked_64_32": {"units": (64, 32), "dropout": 0.2, "l2": 0.0, "noise": 0.0, "lr": 1e-3},
    "B_regularised_32_16": {"units": (32, 16), "dropout": 0.3, "l2": 1e-4, "noise": 0.05, "lr": 5e-4},
}


def build_model(n_features: int, cfg: dict) -> tf.keras.Model:
    reg = tf.keras.regularizers.l2(cfg["l2"]) if cfg["l2"] else None
    layers = [tf.keras.Input(shape=(WINDOW, n_features))]
    if cfg["noise"]:
        layers.append(tf.keras.layers.GaussianNoise(cfg["noise"]))  # input noise, active in training only
    layers += [
        tf.keras.layers.LSTM(cfg["units"][0], return_sequences=True, kernel_regularizer=reg),
        tf.keras.layers.Dropout(cfg["dropout"]),
        tf.keras.layers.LSTM(cfg["units"][1], kernel_regularizer=reg),
        tf.keras.layers.Dropout(cfg["dropout"]),
        tf.keras.layers.Dense(32, activation="relu"),
        tf.keras.layers.Dense(1),
    ]
    m = tf.keras.Sequential(layers, name=NAME)
    m.compile(optimizer=tf.keras.optimizers.Adam(cfg["lr"]), loss="mse")
    return m


def evaluate(y: np.ndarray, pred: np.ndarray, subsets: np.ndarray) -> dict:
    res = {"overall": {**regression_metrics(y, pred), "phm08_score": cmapss_score(y, pred)}, "per_subset": {}}
    for s in sorted(set(subsets)):
        m = subsets == s
        res["per_subset"][s] = {**regression_metrics(y[m], pred[m]), "phm08_score": cmapss_score(y[m], pred[m])}
    return res


def main() -> None:
    set_seed()
    tf.keras.utils.set_random_seed(SEED)
    train, test, _, _ = load()
    X, y, ids = sequences(train)
    Xt, yt, tid = sequences(test, last_only=True)
    tr_idx, va_idx = next(GroupShuffleSplit(n_splits=1, test_size=0.15, random_state=SEED).split(X, y, ids))
    log.info("train windows %d, val windows %d (%d engines), test engines %d", len(tr_idx), len(va_idx),
             len(set(ids[va_idx])), len(Xt))

    candidates = {}
    for cname, cfg in CONFIGS.items():
        tf.keras.utils.set_random_seed(SEED)
        m = build_model(X.shape[-1], cfg)
        hh = m.fit(X[tr_idx], y[tr_idx] / CAP, validation_data=(X[va_idx], y[va_idx] / CAP), epochs=EPOCHS,
                   batch_size=BATCH, verbose=2, callbacks=[
                       tf.keras.callbacks.EarlyStopping(patience=PATIENCE, restore_best_weights=True),
                       tf.keras.callbacks.ReduceLROnPlateau(factor=0.5, patience=3, min_lr=1e-5)])
        vrmse = regression_metrics(y[va_idx], m.predict(X[va_idx], verbose=0).ravel() * CAP)["rmse"]
        candidates[cname] = (vrmse, m, hh)
        log.info("config %s: validation RMSE %.2f after %d epochs", cname, vrmse, len(hh.history["loss"]))
    chosen = min(candidates, key=lambda k: candidates[k][0])
    _, model, h = candidates[chosen]
    log.info("selected %s on validation RMSE", chosen)
    pred = np.clip(model.predict(Xt, verbose=0).ravel() * CAP, 0, CAP)
    subsets = np.array([i.split("_")[0] for i in tid])
    res = evaluate(yt, pred, subsets)
    val_pred = model.predict(X[va_idx], verbose=0).ravel() * CAP
    log.info("TEST RMSE %.2f MAE %.2f score %.0f", res["overall"]["rmse"], res["overall"]["mae"], res["overall"]["phm08_score"])

    out = model_dir(NAME)
    model.save(out / "model.keras")
    pd.DataFrame({"engine_id": tid, "subset": subsets, "actual_rul_capped": yt, "predicted_rul_capped": pred,
                  "actual_health_pct": yt / 1.25, "predicted_health_pct": pred / 1.25}).to_csv(out / "predictions_test.csv", index=False)
    plot_actual_vs_predicted(yt, pred, out / "figures" / "actual_vs_predicted_test.png",
                             f"{NAME}\nofficial test set, last window (707 engines)", "RUL cycles, capped 125", groups=subsets)
    plot_history({"train_loss": h.history["loss"], "val_loss": h.history["val_loss"]},
                 out / "figures" / "learning_curve.png", NAME)

    compare = {"LSTM (this model)": res["overall"]}
    for other in ("cara_veh_engine_rul_rf_v1", "cara_veh_engine_rul_xgb_v1"):
        p = MODELS_DIR / other / "metrics.json"
        if p.exists():
            compare[other] = json.loads(p.read_text())["test"]["overall"]
    save_json({"model_id": MODEL_ID, "model_name": NAME, "data": "NASA C-MAPSS FD001-FD004 (PROXY)",
               "target": "rul_capped (cycles, cap 125)", "test": res, "epochs_trained": len(h.history["loss"]),
               "best_val_rmse_cycles": regression_metrics(y[va_idx], val_pred)["rmse"],
               "configurations": CONFIGS, "validation_rmse_by_config": {k: v[0] for k, v in candidates.items()},
               "selected_config": chosen,
               "comparison_same_test_set": compare}, out / "metrics.json")
    write_model_card(
        out / "model_card.md", name=NAME, model_id=MODEL_ID, title="Engine remaining-useful-life model (stacked LSTM)",
        purpose="Sequence model of engine degradation; compared with the tree models M04 / M05 on the same test set.",
        data="NASA C-MAPSS FD001-FD004: 709 training engines; 707 official test engines.",
        match="PROXY: simulated aircraft turbofan engines, NOT passenger-car engines.",
        features=[f"{s} (regime-normalised)" for s in SENSORS] + ["cycle / 400"],
        target="`rul_capped` / 125 (output rescaled to cycles).",
        method=f"Window {WINDOW} -> [Gaussian input noise] -> LSTM(u1, sequences) -> Dropout -> LSTM(u2) -> Dropout -> "
               f"Dense(32, ReLU) -> Dense(1). Two configurations `{CONFIGS}` were trained; **{chosen}** was selected "
               f"by validation RMSE ({ {k: round(v[0], 2) for k, v in candidates.items()} }). MSE loss, batch {BATCH}, "
               f"max {EPOCHS} epochs, early stopping (patience {PATIENCE}), learning rate halved on plateau. Single seed.",
        validation="Early stopping and configuration choice on 15 % of training engines (grouped by engine). The "
                   "official test set is evaluated once for the selected configuration. (Configuration A was also "
                   "evaluated on the test set in an earlier run, test RMSE 14.79; selection here uses validation only.)",
        metrics_md="Official test set, 707 engines (RUL cycles):\n\n" + metrics_table(compare)
                   + "\n\nThis model per subset:\n\n" + metrics_table(res["per_subset"], cols=("mae", "rmse", "r2", "phm08_score")),
        limitations=["Proxy domain (aircraft turbofan simulation).", "Single training seed; seed variance not measured.",
                     "Engines with fewer than 30 cycles are edge-padded."],
        files=["model.keras", "metrics.json", "predictions_test.csv", "figures/actual_vs_predicted_test.png",
               "figures/learning_curve.png"],
    )
    log.info("saved %s", out)


if __name__ == "__main__":
    main()

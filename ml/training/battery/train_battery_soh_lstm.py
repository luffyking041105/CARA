"""Train M03 cara_veh_battery_soh_lstm_v1: LSTM forecaster of battery SOH degradation (time series).

Task      : given the last W capacity checks of a cell (SOH, cumulative discharged Ah, Ah used between checks) and the
            planned usage until the next check, predict the SOH at the next check. Chronological sequences only;
            rows are never shuffled across time within the model input.
Data      : NASA Randomized Battery Usage 2 (real), 146 checks, 4 cells.
Validation: leave-one-cell-out (4 folds). Inside a fold, the last 20 % of each training cell's windows (in time)
            are the early-stopping validation set. Each fold trains an ENSEMBLE of seeds and averages them.
Evaluation: (a) one-step-ahead forecast on the unseen cell; (b) full-trajectory rollout: starting from only the
            first W checks of the unseen cell, predict every later check recursively (uses predicted SOH, true usage).
Baselines : persistence (next = last); local linear trend of SOH vs cumulative Ah over the last W checks;
            for the rollout, a global linear fade model (SOH vs cumulative Ah) fitted on the training cells.

Run from the repository root:  python ml/training/battery/train_battery_soh_lstm.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import tensorflow as tf  # noqa: E402

from battery_features import build_battery_table  # noqa: E402
from common_training import (SEED, get_logger, metrics_table, model_dir, plot_actual_vs_predicted,  # noqa: E402
                             plot_history, regression_metrics, save_json, set_seed, write_model_card)

import matplotlib.pyplot as plt  # noqa: E402  (backend already set to Agg by common_training)

log = get_logger("battery_lstm")
NAME, MODEL_ID = "cara_veh_battery_soh_lstm_v1", "M03"
W = 4
SEEDS = (SEED, SEED + 1, SEED + 2, SEED + 3, SEED + 4)
EPOCHS, BATCH, PATIENCE = 400, 16, 40
SCALE = {"soh": 100.0, "cum_ah": 1000.0, "gap_ah": 100.0, "target": 10.0}
INPUT_FEATURES = ["soh / 100", "cumulative_ah_discharged / 1000", "Ah discharged until the next check / 100"]


def cell_series(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    out = {}
    for cell, g in df.sort_values(["cell", "reference_index"]).groupby("cell"):
        g = g[["reference_index", "cumulative_ah_discharged", "soh_pct"]].reset_index(drop=True)
        g["gap_ah"] = g["cumulative_ah_discharged"].shift(-1) - g["cumulative_ah_discharged"]
        out[cell] = g
    return out


def step_features(soh: np.ndarray, cum: np.ndarray, gap: np.ndarray) -> np.ndarray:
    return np.stack([soh / SCALE["soh"], cum / SCALE["cum_ah"], gap / SCALE["gap_ah"]], axis=-1)


def windows(g: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """X[i] = checks i..i+W-1, y[i] = SOH change from check i+W-1 to i+W (scaled). Also returns last SOH."""
    soh, cum, gap = g["soh_pct"].to_numpy(), g["cumulative_ah_discharged"].to_numpy(), g["gap_ah"].to_numpy()
    X, y, last = [], [], []
    for i in range(len(g) - W):
        X.append(step_features(soh[i:i + W], cum[i:i + W], gap[i:i + W]))
        y.append((soh[i + W] - soh[i + W - 1]) / SCALE["target"])
        last.append(soh[i + W - 1])
    return np.array(X, np.float32), np.array(y, np.float32), np.array(last)


def build_model(seed: int) -> tf.keras.Model:
    tf.keras.utils.set_random_seed(seed)
    model = tf.keras.Sequential([
        tf.keras.Input(shape=(W, len(INPUT_FEATURES))),
        tf.keras.layers.LSTM(32, kernel_regularizer=tf.keras.regularizers.l2(1e-4)),
        tf.keras.layers.Dropout(0.1),
        tf.keras.layers.Dense(16, activation="relu"),
        tf.keras.layers.Dense(1),
    ], name=NAME)
    model.compile(optimizer=tf.keras.optimizers.Adam(1e-3), loss="mse")
    return model


def fit_ensemble(series: dict[str, pd.DataFrame], cells: list[str]) -> tuple[list[tf.keras.Model], dict]:
    Xtr, ytr, Xva, yva = [], [], [], []
    for c in cells:
        X, y, _ = windows(series[c])
        k = max(1, int(round(len(X) * 0.2)))
        Xtr.append(X[:-k]); ytr.append(y[:-k]); Xva.append(X[-k:]); yva.append(y[-k:])
    Xtr, ytr, Xva, yva = map(np.concatenate, (Xtr, ytr, Xva, yva))
    models, hist = [], None
    for s in SEEDS:
        m = build_model(s)
        h = m.fit(Xtr, ytr, validation_data=(Xva, yva), epochs=EPOCHS, batch_size=BATCH, verbose=0, shuffle=True,
                  callbacks=[tf.keras.callbacks.EarlyStopping(patience=PATIENCE, restore_best_weights=True)])
        models.append(m)
        hist = hist or {"train_loss": h.history["loss"], "val_loss": h.history["val_loss"]}
    return models, hist


def predict_delta(models, X: np.ndarray) -> np.ndarray:
    return np.mean([m.predict(X, verbose=0).ravel() for m in models], axis=0) * SCALE["target"]


def linear_trend_next(g: pd.DataFrame, i: int) -> float:
    """Local linear fit of SOH vs cumulative Ah over checks i..i+W-1, extrapolated to check i+W."""
    seg = g.iloc[i:i + W]
    a, b = np.polyfit(seg["cumulative_ah_discharged"], seg["soh_pct"], 1)
    return float(a * g["cumulative_ah_discharged"].iloc[i + W] + b)


def rollout(models, g: pd.DataFrame) -> np.ndarray:
    soh = list(g["soh_pct"].iloc[:W])
    cum, gap = g["cumulative_ah_discharged"].to_numpy(), g["gap_ah"].to_numpy()
    for t in range(W, len(g)):
        x = step_features(np.array(soh[t - W:t]), cum[t - W:t], gap[t - W:t])[None].astype(np.float32)
        soh.append(soh[-1] + float(predict_delta(models, x)[0]))
    return np.array(soh[W:])


def main() -> None:
    set_seed()
    series = cell_series(build_battery_table())
    cells = sorted(series)
    one_step, rolls, hist0 = [], [], None
    for held in cells:
        train_cells = [c for c in cells if c != held]
        models, hist = fit_ensemble(series, train_cells)
        hist0 = hist0 or hist
        g = series[held]
        X, y, last = windows(g)
        pred = last + predict_delta(models, X)
        actual = g["soh_pct"].to_numpy()[W:]
        one_step.append(pd.DataFrame({
            "cell": held, "check": np.arange(W, len(g)), "actual": actual, "lstm": pred, "persistence": last,
            "linear_trend": [linear_trend_next(g, i) for i in range(len(X))]}))
        tr = pd.concat([series[c] for c in train_cells])
        a, b = np.polyfit(tr["cumulative_ah_discharged"], tr["soh_pct"], 1)
        rolls.append(pd.DataFrame({
            "cell": held, "check": np.arange(W, len(g)), "actual": actual, "lstm_rollout": rollout(models, g),
            "global_linear_fade": a * g["cumulative_ah_discharged"].to_numpy()[W:] + b}))
        log.info("fold %s done", held)

    os_df, ro_df = pd.concat(one_step, ignore_index=True), pd.concat(rolls, ignore_index=True)
    one_m = {k: regression_metrics(os_df["actual"], os_df[k]) for k in ("lstm", "persistence", "linear_trend")}
    roll_m = {k: regression_metrics(ro_df["actual"], ro_df[k]) for k in ("lstm_rollout", "global_linear_fade")}
    per_cell = {c: {"one_step_lstm": regression_metrics(g["actual"], g["lstm"]),
                    "rollout_lstm": regression_metrics(r["actual"], r["lstm_rollout"])}
                for (c, g), (_, r) in zip(os_df.groupby("cell"), ro_df.groupby("cell"))}
    for k, v in {**one_m, **roll_m}.items():
        log.info("%-20s RMSE %.3f MAE %.3f", k, v["rmse"], v["mae"])

    out = model_dir(NAME)
    final_models, final_hist = fit_ensemble(series, cells)
    for i, m in enumerate(final_models):
        m.save(out / f"model_seed{i}.keras")
    os_df.to_csv(out / "predictions_one_step.csv", index=False)
    ro_df.to_csv(out / "predictions_rollout.csv", index=False)
    plot_actual_vs_predicted(os_df["actual"], os_df["lstm"], out / "figures" / "actual_vs_predicted_one_step.png",
                             f"{NAME}\none-step SOH forecast, unseen cells", "SOH %", groups=os_df["cell"])
    plot_history(final_hist, out / "figures" / "learning_curve_final_seed0.png", f"{NAME} (final fit, seed 0)")
    fig, axes = plt.subplots(1, len(cells), figsize=(4 * len(cells), 3.4), sharey=True)
    for ax, (c, r) in zip(axes, ro_df.groupby("cell")):
        g = series[c]
        ax.plot(g["cumulative_ah_discharged"], g["soh_pct"], "k.-", lw=1, label="measured")
        x = g["cumulative_ah_discharged"].to_numpy()[W:]
        ax.plot(x, r["lstm_rollout"], "C0-", label="LSTM rollout")
        ax.plot(x, r["global_linear_fade"], "C1--", label="linear fade")
        ax.axvline(g["cumulative_ah_discharged"].iloc[W - 1], color="grey", lw=0.8, ls=":")
        ax.set_title(f"{c} (unseen)", fontsize=9)
        ax.set_xlabel("cumulative Ah discharged")
    axes[0].set_ylabel("SOH %")
    axes[0].legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(out / "figures" / "trajectory_rollout_loco.png", dpi=150)
    plt.close(fig)

    metrics = {"model_id": MODEL_ID, "model_name": NAME, "task": "next-check battery SOH forecast (%)",
               "window_checks": W, "ensemble_seeds": len(SEEDS), "validation": "leave-one-cell-out",
               "one_step_ahead": one_m, "full_trajectory_rollout": roll_m, "per_cell": per_cell}
    save_json(metrics, out / "metrics.json")
    write_model_card(
        out / "model_card.md", name=NAME, model_id=MODEL_ID, title="Battery SOH degradation forecaster (LSTM)",
        purpose="Forecast how the battery State of Health will evolve with further use, for the battery-degradation "
                "trend in the CARA Vehicle Digital Twin.",
        data="NASA PCoE Randomized Battery Usage 2: 4 Li-ion cells, 146 chronological capacity checks.",
        match="REAL laboratory data, chronologically ordered (spec: LSTM only on time-ordered data).",
        features=INPUT_FEATURES,
        target="Change in `soh_pct` from the last observed check to the next check (model output scaled by 1/10).",
        method=f"Sequence window of {W} checks -> LSTM(32, L2 1e-4) -> Dropout 0.1 -> Dense(16, ReLU) -> Dense(1). "
               f"Adam 1e-3, MSE loss, batch {BATCH}, up to {EPOCHS} epochs with early stopping (patience {PATIENCE}) "
               f"on the chronologically last 20 % of each training cell. Ensemble of {len(SEEDS)} seeds, averaged.",
        validation="Leave-one-cell-out (4 folds). Full-trajectory rollout starts from the first "
                   f"{W} checks of the unseen cell and feeds predictions back recursively.",
        metrics_md="One-step-ahead forecast on unseen cells (SOH percentage points):\n\n"
                   + metrics_table({"LSTM ensemble (this model)": one_m["lstm"], "Persistence baseline": one_m["persistence"],
                                    "Local linear trend baseline": one_m["linear_trend"]})
                   + "\n\nFull-trajectory rollout from the first 4 checks:\n\n"
                   + metrics_table({"LSTM rollout (this model)": roll_m["lstm_rollout"],
                                    "Global linear fade baseline": roll_m["global_linear_fade"]}),
        limitations=["146 checks from 4 cells: a small sequence dataset; results are indicative.",
                     "Single laboratory protocol at room temperature.",
                     "Future usage (Ah until the next check) is assumed known, as a planned-usage scenario."],
        files=[f"model_seed{i}.keras" for i in range(len(SEEDS))] + [
            "metrics.json", "predictions_one_step.csv", "predictions_rollout.csv",
            "figures/actual_vs_predicted_one_step.png", "figures/trajectory_rollout_loco.png",
            "figures/learning_curve_final_seed0.png"],
    )
    log.info("saved %s", out)


if __name__ == "__main__":
    main()

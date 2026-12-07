"""Export the fitted C-MAPSS regime normaliser so the engine models (M04 / M05) can be used for inference.

The tree models were trained on regime-normalised sensors (engine_features.RegimeNormaliser, fitted on the training
engines). That normaliser is part of the model: without it raw sensor readings cannot be turned into model inputs.
This script fits it exactly as training did (same data, same seed), saves it as `regime_normaliser.joblib` next to
each engine tree model, and VERIFIES the export: features rebuilt with the saved normaliser must reproduce each
model's saved official-test predictions (`predictions_test.csv`) to within floating-point tolerance.

Run from the repository root:  python ml/training/engine/export_engine_inference_bundle.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from common_training import MODELS_DIR, get_logger  # noqa: E402
from engine_features import FAULT_MODES, OPS, SENSORS, WINDOW, load, tree_features  # noqa: E402

log = get_logger("engine_export")
MODELS = ("cara_veh_engine_rul_rf_v1", "cara_veh_engine_rul_xgb_v1")
TOLERANCE_CYCLES = 1e-3


def main() -> int:
    _, test, _, norm = load()
    bundle = {"kmeans": norm.km, "regime_mean": norm.mean, "regime_std": norm.std, "sensors": SENSORS, "ops": OPS,
              "ops_rounding": 2, "window": WINDOW, "fault_modes_by_subset": FAULT_MODES,
              "note": "Fitted on NASA C-MAPSS training engines only (FD001-FD004). PROXY domain."}
    feats_df, _ = tree_features(test)
    last = feats_df.loc[feats_df.groupby("engine_id")["_cycle"].idxmax()].set_index("engine_id")
    ok = True
    for name in MODELS:
        model = joblib.load(MODELS_DIR / name / "model.joblib")
        pred = pd.Series(np.clip(model["model"].predict(last[model["features"]]), 0, 125), index=last.index)
        saved = pd.read_csv(MODELS_DIR / name / "predictions_test.csv").set_index("engine_id")["predicted_rul_capped"]
        diff = float((pred.loc[saved.index] - saved).abs().max())
        log.info("%s: max |difference| vs saved test predictions = %.2e cycles over %d engines", name, diff, len(saved))
        if diff > TOLERANCE_CYCLES:
            log.error("%s: export does NOT reproduce the trained pipeline; not saved", name)
            ok = False
            continue
        joblib.dump(bundle, MODELS_DIR / name / "regime_normaliser.joblib")
        log.info("saved %s", MODELS_DIR / name / "regime_normaliser.joblib")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

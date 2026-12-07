"""Reproduce every CARA dataset artefact and model, in dependency order.

  1. preprocessing          python ml/preprocessing/run_all.py
  2. synthetic datasets     ml/synthetic/generate_*.py   (need processed VED + drivedb)
  3. model training         ml/training/**/train_*.py (+ inference bundle export, threshold calibration)
  4. analysis               ml/analysis/ers_evidence_report.py (ERS design choices vs real data)

Usage (from the repository root):
    python ml/run_training_pipeline.py              # everything (~30 min on a 16-core CPU)
    python ml/run_training_pipeline.py --models     # only step 3
Stops at the first failure and reports it.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS = {
    "preprocessing": ["ml/preprocessing/run_all.py"],
    "synthetic": ["ml/synthetic/generate_vehicle_component_wear.py", "ml/synthetic/generate_driver_wellness.py"],
    "models": [
        "ml/training/battery/train_battery_soh_tree_models.py",   # M01, M02
        "ml/training/battery/train_battery_soh_lstm.py",          # M03
        "ml/training/engine/train_engine_rul_tree_models.py",     # M04, M05
        "ml/training/engine/export_engine_inference_bundle.py",   # regime normaliser for M04 / M05 inference
        "ml/training/engine/train_engine_rul_lstm.py",            # M06
        "ml/training/vehicle/train_component_health_models.py",   # M07-M10
        "ml/training/driver/train_driver_wellness_rf.py",         # M11
        "ml/training/driver/calibrate_wellness_high_risk_threshold.py",  # high-risk decision threshold for M11
        "ml/training/driver/drivedb_segment_labels.py",          # protocol-checked stress labels (drivedb)
        "ml/training/driver/train_driver_stress_rf.py",           # M12
        "ml/training/vehicle/train_machine_failure_classifier.py",  # M13 (AI4I proxy)
    ],
    "analysis": ["ml/analysis/ers_evidence_report.py"],
}


def main(argv: list[str]) -> int:
    groups = ["models", "analysis"] if "--models" in argv else list(STEPS)
    for group in groups:
        for script in STEPS[group]:
            t0 = time.perf_counter()
            print(f"==> {script}", flush=True)
            if subprocess.run([sys.executable, script], cwd=ROOT).returncode != 0:
                print(f"[FAIL] {script}")
                return 1
            print(f"[ OK ] {script} ({time.perf_counter() - t0:.0f} s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

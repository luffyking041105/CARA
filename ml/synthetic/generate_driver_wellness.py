"""Generate SYNTHETIC dataset cara_synth_driver_wellness_v1 (driver wellness classification).

WHY SYNTHETIC: no open dataset links CARA's inputs (self-selected mood, self-reported fatigue, driving behaviour) to a
wellness outcome (dataset/README.md, "Gaps"). This simulation is used ONLY for the driver-wellness classifier.

WHAT IS REAL
- Driving behaviour (harsh braking / acceleration per 100 km, speed variability, stops): drawn from REAL VED trips.
- Resting heart rate distribution: from REAL PhysioNet drivedb drivers (median HR per recording).

DESIGN: hidden truth vs. observations (so the classifier must combine evidence, not echo one input)
-------------------------------------------------------------------------------------------------
Hidden state per driving session (NOT model inputs):
  true_fatigue (0-100)  = sleep-debt term + circadian term + time-on-task term + individual noise
                          sleep debt: 8 h - sleep, ~9 points per missing hour (reduced sleep raises crash risk);
                          circadian: two dips, night 02:00-06:00 (strong) and afternoon 14:00-16:00 (mild);
                          time on task: rises after ~2 h of continuous driving (break guidance of ~2 h).
  true_strain (0-100)   = emotional strain from the hidden emotional state (calm / happy / stressed / angry).
  aggression            = shifts which real VED trips are drawn (angry / stressed drivers -> more harsh events).
Observations (model inputs) with realistic reporting noise:
  reported_mood         : the mood the driver selects in the app; mostly the true emotional state, but tired
                          drivers often report "Normal", and some drivers under-report negative moods.
  reported_fatigue      : 0-100 slider = true fatigue x under-reporting factor + noise (self-reports are biased low).
  sleep_hours_reported  : optional (35 % missing), noisy.
  hour_of_day, continuous_driving_min : from the session (exact).
  harsh_brakes_per_100km, harsh_accels_per_100km, speed_std_kmh, stops_per_km : real VED trip values.
  heart_rate_bpm        : optional (65 % missing, e.g. no wearable), resting HR + strain / fatigue effects + noise.
Label (wellness_class), from the HIDDEN state with documented thresholds:
  high_risk          : fatigue >= 70 and strain >= 60, or fatigue >= 85, or strain >= 85 with heavy aggression
  fatigued           : fatigue >= 55                     -> decision engine "Take Rest"
  stressed_agitated  : strain >= 55                      -> decision engine "Slow Down"
  normal             : otherwise
Every row is flagged is_synthetic = True. The thresholds and effect sizes are documented design assumptions informed
by general fatigue / road-safety findings, not fitted to measured outcomes. This is not a medical or psychological
assessment.

Outputs: dataset/processed/synthetic_driver_wellness/driver_wellness_sessions.csv + quality_report.json
Run from the repository root:  python ml/synthetic/generate_driver_wellness.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "preprocessing"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from common import get_logger, output_dir, percentile_profile, raw_path, write_csv, write_report  # noqa: E402

NAME = "synthetic_driver_wellness"
DATASET_ID = "cara_synth_driver_wellness_v1"
SEED = 7
N_SESSIONS = 60_000  # realistic class prevalence is kept; size chosen so rare classes have >= ~500 examples
log = get_logger(NAME)

EMOTIONS = ["calm", "happy", "stressed", "angry"]
EMOTION_P = [0.55, 0.20, 0.17, 0.08]
STRAIN = {"calm": (12, 8), "happy": (8, 6), "stressed": (62, 14), "angry": (72, 13)}  # mean, sd of true strain
AGGRESSION_QUANTILE = {"calm": (0.0, 0.85), "happy": (0.0, 0.9), "stressed": (0.3, 1.0), "angry": (0.55, 1.0)}
SCENARIOS = {  # (probability, hour range, continuous-driving minutes range, sleep mean)
    "daytime_commute": (0.45, (6, 10), (10, 60), 7.0),
    "daytime_errand": (0.20, (10, 18), (5, 45), 7.2),
    "evening_commute": (0.15, (16, 20), (15, 75), 6.8),
    "long_trip": (0.12, (6, 22), (90, 300), 6.8),
    "night_drive": (0.08, (22, 30), (20, 240), 5.5),  # hours 24-30 wrap to 00-06
}
PARAMS = {"sleep_debt_points_per_hour": 9.0, "night_dip_points": 30.0, "afternoon_dip_points": 10.0,
          "time_on_task_points_per_hour_after_2h": 12.0, "fatigue_noise_sd": 8.0,
          "reported_fatigue_scale": 0.8, "reported_fatigue_sd": 10.0, "sleep_missing": 0.35, "hr_missing": 0.65,
          "tired_reports_normal_p": 0.45, "negative_mood_underreport_p": 0.25}


def circadian(hour: np.ndarray) -> np.ndarray:
    h = hour % 24
    night = np.exp(-0.5 * ((((h - 4) + 12) % 24 - 12) / 1.6) ** 2)  # centred 04:00
    afternoon = np.exp(-0.5 * ((h - 15) / 1.0) ** 2)  # centred 15:00
    return PARAMS["night_dip_points"] * night + PARAMS["afternoon_dip_points"] * afternoon


def load_real_inputs() -> tuple[pd.DataFrame, np.ndarray]:
    trips = pd.read_csv(raw_path("processed", "vehicle_ved", "trip_summary.csv"))
    cols = ["harsh_brakes_per_100km", "harsh_accels_per_100km", "speed_std_kmh", "stops_per_km"]
    trips = trips[trips["distance_km"] >= 2].dropna(subset=cols)[cols].copy()
    trips = trips.clip(upper=trips.quantile(0.995), axis=1)
    trips["_aggr_rank"] = (trips["harsh_brakes_per_100km"] + trips["harsh_accels_per_100km"]).rank(pct=True)
    rec = pd.read_csv(raw_path("processed", "driver_drivedb", "records.csv"))
    hr = rec.loc[rec["use_for_modelling"] & rec["hr_median_bpm"].notna(), "hr_median_bpm"].to_numpy()
    return trips.sort_values("_aggr_rank").reset_index(drop=True), hr


def main() -> None:
    rng = np.random.default_rng(SEED)
    trips, real_hr = load_real_inputs()
    n = N_SESSIONS
    names = list(SCENARIOS)
    scen = rng.choice(names, size=n, p=[SCENARIOS[s][0] for s in names])
    hour = np.array([rng.uniform(*SCENARIOS[s][1]) for s in scen]) % 24
    drive_min = np.array([rng.uniform(*SCENARIOS[s][2]) for s in scen])
    sleep = np.clip(np.array([rng.normal(SCENARIOS[s][3], 1.3) for s in scen]), 3.0, 10.0)
    emotion = rng.choice(EMOTIONS, size=n, p=EMOTION_P)

    debt = np.clip(8.0 - sleep, 0, None) * PARAMS["sleep_debt_points_per_hour"]
    tot = np.clip(drive_min / 60 - 2.0, 0, None) * PARAMS["time_on_task_points_per_hour_after_2h"]
    true_fatigue = np.clip(8 + debt + circadian(hour) + tot + rng.normal(0, PARAMS["fatigue_noise_sd"], n), 0, 100)
    true_strain = np.clip([rng.normal(*STRAIN[e]) for e in emotion], 0, 100)

    # Real driving behaviour: draw a VED trip from the aggression band of the hidden emotion
    lo_hi = np.array([AGGRESSION_QUANTILE[e] for e in emotion])
    pick = (rng.uniform(lo_hi[:, 0], lo_hi[:, 1]) * (len(trips) - 1)).astype(int)
    beh = trips.iloc[pick].reset_index(drop=True)
    aggression = beh["_aggr_rank"].to_numpy()

    # Label from hidden state
    high = ((true_fatigue >= 70) & (true_strain >= 60)) | (true_fatigue >= 85) | ((true_strain >= 85) & (aggression >= 0.9))
    label = np.where(high, "high_risk", np.where(true_fatigue >= 55, "fatigued",
                                                 np.where(true_strain >= 55, "stressed_agitated", "normal")))

    # Observations
    mood_map = {"calm": "Normal", "happy": "Happy", "stressed": "Stressed", "angry": "Angry"}
    reported_mood = np.array([mood_map[e] for e in emotion], dtype=object)
    tiredish = true_fatigue >= 50
    says_tired = tiredish & (rng.random(n) > PARAMS["tired_reports_normal_p"])
    reported_mood[says_tired & np.isin(emotion, ["calm", "happy"])] = "Tired"
    under = np.isin(emotion, ["stressed", "angry"]) & (rng.random(n) < PARAMS["negative_mood_underreport_p"])
    reported_mood[under] = "Normal"
    reported_fatigue = np.clip(true_fatigue * PARAMS["reported_fatigue_scale"] + rng.normal(0, PARAMS["reported_fatigue_sd"], n), 0, 100).round()
    sleep_rep = np.where(rng.random(n) < PARAMS["sleep_missing"], np.nan, np.clip(sleep + rng.normal(0, 0.5, n), 2, 12).round(1))
    base_hr = rng.choice(real_hr, size=n) + rng.normal(0, 4, n)
    hr = base_hr + 0.18 * true_strain - 0.06 * true_fatigue + rng.normal(0, 4, n)
    hr = np.where(rng.random(n) < PARAMS["hr_missing"], np.nan, hr.round())

    df = pd.DataFrame({
        "is_synthetic": True, "dataset_id": DATASET_ID, "session_id": np.arange(n), "scenario": scen,
        "reported_mood": reported_mood, "reported_fatigue": reported_fatigue, "sleep_hours_reported": sleep_rep,
        "hour_of_day": hour.round(2), "continuous_driving_min": drive_min.round(1),
        "harsh_brakes_per_100km": beh["harsh_brakes_per_100km"], "harsh_accels_per_100km": beh["harsh_accels_per_100km"],
        "speed_std_kmh": beh["speed_std_kmh"], "stops_per_km": beh["stops_per_km"], "heart_rate_bpm": hr,
        "wellness_class": label,
        # hidden truth, kept for analysis only (NEVER model inputs)
        "hidden_emotion": emotion, "hidden_true_fatigue": true_fatigue.round(1), "hidden_true_strain": true_strain.round(1),
        "hidden_sleep_hours": sleep.round(2),
    })
    out = output_dir(NAME)
    write_csv(df, out / "driver_wellness_sessions.csv", log)
    agree = pd.crosstab(df["reported_mood"], df["wellness_class"], normalize="index").round(3)
    report = {
        "dataset_id": DATASET_ID, "synthetic": True, "seed": SEED, "sessions": n,
        "real_inputs": {"driving_behaviour": "VED trip_summary.csv (trips >= 2 km)",
                        "heart_rate_base": f"PhysioNet drivedb median HR of {len(real_hr)} recordings (duplicate excluded)"},
        "parameters": {**PARAMS, "scenarios": SCENARIOS, "emotion_probabilities": dict(zip(EMOTIONS, EMOTION_P)),
                       "strain_by_emotion": STRAIN, "aggression_quantile_band": AGGRESSION_QUANTILE},
        "class_distribution": df["wellness_class"].value_counts().to_dict(),
        "class_share_pct": (df["wellness_class"].value_counts(normalize=True) * 100).round(2).to_dict(),
        "reported_mood_vs_class_row_share": agree.to_dict(orient="index"),
        "missing": {"sleep_hours_reported": float(df["sleep_hours_reported"].isna().mean()),
                    "heart_rate_bpm": float(df["heart_rate_bpm"].isna().mean())},
        "profiles": {c: percentile_profile(df[c]) for c in ("reported_fatigue", "hidden_true_fatigue", "hidden_true_strain", "heart_rate_bpm")},
        "model_inputs": ["reported_mood", "reported_fatigue", "sleep_hours_reported", "hour_of_day", "continuous_driving_min",
                         "harsh_brakes_per_100km", "harsh_accels_per_100km", "speed_std_kmh", "stops_per_km", "heart_rate_bpm"],
        "never_model_inputs": ["scenario", "hidden_*", "session_id"],
        "assumptions": ["All effect sizes and thresholds are documented simulation assumptions, not measured outcomes.",
                        "Not a medical or psychological diagnosis.",
                        "Models trained on this data learn the simulator; report results as simulation-based."],
    }
    write_report(NAME, report, log)
    log.info("class distribution: %s", report["class_share_pct"])


if __name__ == "__main__":
    main()

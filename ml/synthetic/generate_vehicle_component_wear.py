"""Generate SYNTHETIC dataset cara_synth_vehicle_component_wear_v1 (brake-pad and tyre-tread health).

WHY SYNTHETIC: no free, openly licensed dataset records brake-pad or tyre-tread wear over time (dataset/README.md,
"Gaps"). This generator is a documented, physics-motivated simulation, used ONLY for the brake and tyre components.

WHAT IS REAL: every simulated vehicle is a real VED vehicle (type, weight class) and its mileage is built by replaying
that vehicle's OWN real trips (bootstrap, in proportion to how often it made them): real braking energy, harsh
braking / acceleration, stops, speeds and outside temperature. Only the wear physics and the hidden per-vehicle
factors are simulated.

Wear models (parameters documented in PARAMS; sources are typical engineering / industry ranges, stated as such)
---------------------------------------------------------------------------------------------------------------
Brake pads  : thickness 12 mm new, replaced at 3 mm (health 100 -> 0 %).
              wear_mm = K_PAD * pad_factor * E_friction_MJ * (1 + HARSH_PAD * harsh_brakes_per_100km / 100)
              E_friction = mass * braking_energy_per_kg * (1 - regen_share[vehicle type])
              K_PAD is calibrated so a median ICE car's pads last ~50,000 km (typical range 40,000-70,000 km).
Tyres       : tread 8.0 mm new, legal minimum 1.6 mm (health 100 -> 0 %).
              wear_mm = BASE_TYRE * km * tyre_factor * align_factor * pressure_factor * style_factor * weight_factor
              pressure_factor = 1 + 1.5 * underinflation_fraction + 0.8 * overinflation_fraction
              BASE_TYRE gives ~60,000 km at correct pressure with all factors = 1; the realised median life is
              lower (about 46,000 km for ICE cars, about 33,000 km for the heavier EVs) because pressure, style and
              weight factors are mostly above 1. Realised lives are reported in quality_report.json.
Tyre pressure: cold target 35 psi; slow leak (hidden, 0.5-3 psi / month); ambient temperature effect -1 psi per
              5.6 °C below 20 °C (ideal-gas rule of thumb) using real trip outside temperature where logged, else
              the fleet-average temperature of that day; owner re-inflates after a hidden interval or when the TPMS
              threshold (25 % below target) is crossed.
Hidden factors (NOT given to the models): pad_factor, tyre_factor (lognormal, sigma 0.15), misalignment
              (15 % of vehicles, +10-40 % tyre wear), leak rate, re-inflation interval. They create realistic,
              irreducible prediction uncertainty.
Measurement : snapshot inspections every ~2,000 km; observed features carry sensor noise.

Outputs: dataset/processed/synthetic_vehicle_component_wear/
  - component_wear_snapshots.csv   one row per vehicle inspection: observable features + true health labels
  - quality_report.json            parameters, seeds, sanity checks (simulated pad / tyre life distributions)
Every row is flagged ``is_synthetic = True``.

Run from the repository root:  python ml/synthetic/generate_vehicle_component_wear.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "preprocessing"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from common import get_logger, output_dir, percentile_profile, raw_path, write_csv, write_report  # noqa: E402

NAME = "synthetic_vehicle_component_wear"
DATASET_ID = "cara_synth_vehicle_component_wear_v1"
SEED = 2026
log = get_logger(NAME)

PARAMS = {
    "pad_new_mm": 12.0, "pad_min_mm": 3.0, "target_pad_life_km_median_ice": 50_000,
    "harsh_pad_coeff": 0.5,
    "regen_share": {"ICE": 0.0, "HEV": 0.5, "PHEV": 0.6, "EV": 0.7},
    "tread_new_mm": 8.0, "tread_min_mm": 1.6, "target_tyre_life_km_average": 60_000,
    "pressure_target_psi": 35.0, "psi_per_degc": 1 / 5.6, "tpms_threshold_fraction": 0.75,
    "under_coeff": 1.5, "over_coeff": 0.8, "style_coeff": 0.004, "highway_coeff": 0.10,
    "hidden_factor_sigma": 0.15, "misaligned_share": 0.15, "misalign_extra": (0.10, 0.40),
    "leak_psi_per_month": (0.5, 3.0), "reinflate_days": (20, 120),
    "lifetime_km_per_vehicle": 150_000, "snapshot_every_km": 2_000,
    "lb_to_kg": 0.4536, "default_weight_lb": 3500,
}
TRIP_COLS = ["veh_id", "day_num_start", "distance_km", "duration_min", "braking_energy_j_per_kg",
             "harsh_brakes_per_100km", "harsh_accels_per_100km", "stops_per_km", "highway_speed_share",
             "mean_speed_kmh", "mean_outside_air_temp_c", "vehicle_type"]


def load_inputs() -> tuple[pd.DataFrame, pd.DataFrame]:
    proc = raw_path("processed", "vehicle_ved")
    trips = pd.read_csv(proc / "trip_summary.csv")
    missing = set(TRIP_COLS) - set(trips.columns)
    if missing:
        raise ValueError(f"trip_summary.csv lacks {missing}: re-run `python ml/preprocessing/run_all.py vehicle_ved`")
    trips = trips[TRIP_COLS]
    trips = trips[(trips["distance_km"] >= 0.5) & trips["braking_energy_j_per_kg"].notna()].copy()
    # Fleet-average outside temperature per day fills days where a vehicle did not log OAT (real data, not invented)
    day = np.floor(trips["day_num_start"])  # VED DayNum is fractional (day + time of day)
    day_temp = trips.groupby(day)["mean_outside_air_temp_c"].mean()
    trips["temp_c"] = trips["mean_outside_air_temp_c"].fillna(day.map(day_temp))
    trips["temp_c"] = trips["temp_c"].fillna(trips["mean_outside_air_temp_c"].mean())
    for c in ("harsh_brakes_per_100km", "harsh_accels_per_100km", "stops_per_km"):
        trips[c] = trips[c].clip(upper=trips[c].quantile(0.995))  # cap rare logging artefacts
    vehicles = pd.read_csv(proc / "vehicles.csv")
    vehicles["mass_kg"] = pd.to_numeric(vehicles["weight_class_lb"], errors="coerce").fillna(PARAMS["default_weight_lb"]) * PARAMS["lb_to_kg"] + 150
    return trips, vehicles


def calibrate(trips: pd.DataFrame, vehicles: pd.DataFrame) -> tuple[float, float]:
    """K_PAD so that the median ICE vehicle's pads last target km; BASE_TYRE for target tyre life."""
    t = trips.merge(vehicles[["veh_id", "mass_kg"]], on="veh_id")
    ice = t[t["vehicle_type"] == "ICE"]
    per_vehicle = ice.groupby("veh_id").apply(
        lambda g: (g["mass_kg"] * g["braking_energy_j_per_kg"] / 1e6 * (1 + PARAMS["harsh_pad_coeff"] * g["harsh_brakes_per_100km"] / 100)).sum()
        / g["distance_km"].sum(), include_groups=False)
    mj_per_km = float(per_vehicle.median())
    k_pad = (PARAMS["pad_new_mm"] - PARAMS["pad_min_mm"]) / (PARAMS["target_pad_life_km_median_ice"] * mj_per_km)
    base_tyre = (PARAMS["tread_new_mm"] - PARAMS["tread_min_mm"]) / PARAMS["target_tyre_life_km_average"]
    return k_pad, base_tyre


def simulate_vehicle(vid: int, vtrips: pd.DataFrame, veh: pd.Series, k_pad: float, base_tyre: float,
                     rng: np.random.Generator) -> tuple[list[dict], dict]:
    P = PARAMS
    vtype = veh["vehicle_type"] if isinstance(veh["vehicle_type"], str) else "ICE"
    regen = P["regen_share"].get(vtype, 0.0)
    mass = float(veh["mass_kg"])
    hidden = {
        "pad_factor": float(rng.lognormal(0, P["hidden_factor_sigma"])),
        "tyre_factor": float(rng.lognormal(0, P["hidden_factor_sigma"])),
        "misaligned": bool(rng.random() < P["misaligned_share"]),
        "leak_psi_per_day": float(rng.uniform(*P["leak_psi_per_month"]) / 30),
        "reinflate_days": float(rng.uniform(*P["reinflate_days"])),
    }
    align = 1 + (rng.uniform(*P["misalign_extra"]) if hidden["misaligned"] else 0.0)
    span_days = max(vtrips["day_num_start"].max() - vtrips["day_num_start"].min(), 7.0)
    km_per_day = vtrips["distance_km"].sum() / span_days

    arr = vtrips[["distance_km", "braking_energy_j_per_kg", "harsh_brakes_per_100km", "harsh_accels_per_100km",
                  "stops_per_km", "highway_speed_share", "temp_c"]].to_numpy()
    pad, tread, cold_psi = P["pad_new_mm"], P["tread_new_mm"], P["pressure_target_psi"]
    odo = pad_km = tyre_km = 0.0
    day = last_inflate = 0.0
    pad_life, tyre_life, rows = [], [], []
    acc = {k: 0.0 for k in ("km", "fr_mj", "harsh_b", "harsh_a", "stops", "hw", "psi_dev", "temp", "trips")}
    next_snap = P["snapshot_every_km"]
    while odo < P["lifetime_km_per_vehicle"]:
        km, e_kg, hb, ha, stops, hw, temp = arr[rng.integers(len(arr))]
        day += km / km_per_day
        cold_psi -= hidden["leak_psi_per_day"] * (km / km_per_day)
        if day - last_inflate >= hidden["reinflate_days"] or cold_psi < P["tpms_threshold_fraction"] * P["pressure_target_psi"]:
            cold_psi, last_inflate = P["pressure_target_psi"], day
        psi = cold_psi - P["psi_per_degc"] * (20.0 - temp)  # ambient temperature effect on (cold) pressure
        dev = (psi - P["pressure_target_psi"]) / P["pressure_target_psi"]

        e_fric_mj = mass * e_kg * (1 - regen) / 1e6
        pad -= k_pad * hidden["pad_factor"] * e_fric_mj * (1 + P["harsh_pad_coeff"] * hb / 100)
        style = 1 + P["style_coeff"] * (hb + ha) + P["highway_coeff"] * hw
        press = 1 + P["under_coeff"] * max(0.0, -dev) + P["over_coeff"] * max(0.0, dev)
        tread -= base_tyre * km * hidden["tyre_factor"] * align * press * style * (mass / 1700) ** 0.5
        odo += km; pad_km += km; tyre_km += km
        for k, v in (("km", km), ("fr_mj", e_fric_mj), ("harsh_b", hb * km / 100), ("harsh_a", ha * km / 100),
                     ("stops", stops * km), ("hw", hw * km), ("psi_dev", dev * km), ("temp", temp * km), ("trips", 1)):
            acc[k] += v

        if odo >= next_snap:
            next_snap += P["snapshot_every_km"]
            rows.append({
                "veh_id": vid, "vehicle_type": vtype, "vehicle_mass_kg": mass, "regen_braking": regen > 0,
                "odometer_km": odo, "km_since_pad_replacement": pad_km, "km_since_tyre_replacement": tyre_km,
                "days_since_tyre_inflation": day - last_inflate,
                # observable telematics / TPMS features, with sensor noise
                "tpms_pressure_psi": psi + rng.normal(0, 0.5),
                "mean_pressure_deviation_pct_window": acc["psi_dev"] / acc["km"] * 100 + rng.normal(0, 0.5),
                "braking_energy_mj_per_100km_window": acc["fr_mj"] / acc["km"] * 100 / max(1 - regen, 1e-6) * rng.normal(1, 0.03),
                "harsh_brakes_per_100km_window": acc["harsh_b"] / acc["km"] * 100,
                "harsh_accels_per_100km_window": acc["harsh_a"] / acc["km"] * 100,
                "stops_per_km_window": acc["stops"] / acc["km"],
                "highway_share_window": acc["hw"] / acc["km"],
                "mean_ambient_temp_c_window": acc["temp"] / acc["km"],
                "trips_in_window": acc["trips"],
                # simulator truth (labels)
                "brake_pad_mm_true": pad, "tyre_tread_mm_true": tread,
                "brake_health_pct": 100 * (pad - P["pad_min_mm"]) / (P["pad_new_mm"] - P["pad_min_mm"]),
                "tyre_health_pct": 100 * (tread - P["tread_min_mm"]) / (P["tread_new_mm"] - P["tread_min_mm"]),
            })
            acc = {k: 0.0 for k in acc}
        if pad <= P["pad_min_mm"]:
            pad_life.append(pad_km); pad, pad_km = P["pad_new_mm"], 0.0
        if tread <= P["tread_min_mm"]:
            tyre_life.append(tyre_km); tread, tyre_km = P["tread_new_mm"], 0.0
            cold_psi, last_inflate = P["pressure_target_psi"], day
    return rows, {"veh_id": vid, "vehicle_type": vtype, **hidden, "pad_lives_km": pad_life, "tyre_lives_km": tyre_life}


def main() -> None:
    rng = np.random.default_rng(SEED)
    trips, vehicles = load_inputs()
    k_pad, base_tyre = calibrate(trips, vehicles)
    log.info("calibrated K_PAD = %.4f mm/MJ, BASE_TYRE = %.3e mm/km", k_pad, base_tyre)
    rows, hidden = [], []
    vmap = vehicles.set_index("veh_id")
    for vid, g in trips.groupby("veh_id"):
        if g["distance_km"].sum() < 50 or vid not in vmap.index:
            continue  # too little real driving to characterise the vehicle
        r, h = simulate_vehicle(int(vid), g, vmap.loc[vid], k_pad, base_tyre, rng)
        rows += r
        hidden.append(h)
    df = pd.DataFrame(rows)
    df.insert(0, "is_synthetic", True)
    df.insert(1, "dataset_id", DATASET_ID)
    out = output_dir(NAME)
    write_csv(df, out / "component_wear_snapshots.csv", log)
    hid = pd.DataFrame(hidden)
    hid.drop(columns=["pad_lives_km", "tyre_lives_km"]).to_csv(out / "hidden_factors_DO_NOT_USE_AS_FEATURES.csv", index=False)
    pad_lives = pd.DataFrame([(h["vehicle_type"], x) for h in hidden for x in h["pad_lives_km"]], columns=["type", "km"])
    tyre_lives = pd.DataFrame([(h["vehicle_type"], x) for h in hidden for x in h["tyre_lives_km"]], columns=["type", "km"])
    report = {
        "dataset_id": DATASET_ID, "synthetic": True, "seed": SEED,
        "real_inputs": "VED trip_summary.csv (real driving behaviour per trip) + VED vehicles.csv (type, weight class)",
        "parameters": PARAMS, "calibrated": {"k_pad_mm_per_mj": k_pad, "base_tyre_mm_per_km": base_tyre},
        "vehicles_simulated": int(df["veh_id"].nunique()), "snapshots": len(df),
        "vehicle_type_counts": df.groupby("vehicle_type")["veh_id"].nunique().to_dict(),
        "sanity_pad_life_km_by_type": {t: percentile_profile(g["km"]) for t, g in pad_lives.groupby("type")},
        "sanity_tyre_life_km_by_type": {t: percentile_profile(g["km"]) for t, g in tyre_lives.groupby("type")},
        "label_profiles": {c: percentile_profile(df[c]) for c in ("brake_health_pct", "tyre_health_pct", "tpms_pressure_psi")},
        "hidden_factors_file": "hidden_factors_DO_NOT_USE_AS_FEATURES.csv (for analysis only; never a model input)",
        "assumptions": [
            "Wear laws and parameters are typical engineering ranges chosen for this simulation, not measured data.",
            "Pad wear proportional to friction braking energy; regenerative share by vehicle type is an assumption.",
            "Tyre wear factors for pressure, style, highway share and weight are assumptions.",
            "Driving behaviour, mileage pattern and ambient temperature are real (VED).",
            "Models trained on this data learn the simulator; report results as simulation-based.",
        ],
    }
    write_report(NAME, report, log)
    log.info("pad life (km) median by type: %s", {t: round(v.get("median", 0)) for t, v in report["sanity_pad_life_km_by_type"].items()})
    log.info("tyre life (km) median by type: %s", {t: round(v.get("median", 0)) for t, v in report["sanity_tyre_life_km_by_type"].items()})


if __name__ == "__main__":
    main()

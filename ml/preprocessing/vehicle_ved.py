"""Vehicle-telemetry preprocessing: Vehicle Energy Dataset (VED), 384 real cars, Ann Arbor MI, Nov 2017 - Nov 2018.

Input : dataset/vehicle/vehicle_telemetry_ved/extracted/dynamic_weekly/VED_*_week.csv (54 files, ~3 GB)
        dataset/vehicle/vehicle_telemetry_ved/raw/VED_Static_Data_{ICE_HEV,PHEV_EV}.xlsx
Output: dataset/processed/vehicle_ved/
  - vehicles.csv               one row per vehicle: type (ICE/HEV/PHEV/EV), class, engine, weight class
  - trip_summary.csv           one row per trip: distance, duration, speed, RPM, load, outside temp, HV battery stats
  - sample_trips_timeseries.csv full-resolution signals of one long trip per vehicle type (dashboard / twin demos)
  - signal_profiles.json       robust value ranges per signal (input-validation ranges for the Vehicle Twin)
  - quality_report.json

VED has NO component-health labels. Nothing here is a health score: these are operating-condition data.

Method notes
------------
- Distance = trapezoidal integral of vehicle speed over time within a trip. Time steps longer than 30 s are clipped
  to 30 s so logging gaps do not create phantom distance (count reported).
- Signals are logged at different rates; summary statistics use the samples where each signal is present.
- signal_profiles are computed on every 20th row (systematic sample) to bound memory.
- Driving behaviour per trip (from REAL speed traces): speed is averaged in 2 s bins first (the log has whole-km/h
  resolution at irregular, often sub-second intervals, which makes raw differences noisy);
  braking_energy_j_per_kg = sum of kinetic energy removed per kg, (v_prev^2 - v^2)/2, when decelerating;
  harsh brake / acceleration EVENTS = entries into |a| > 3.0 m/s^2; stops = entering standstill (< 1 km/h) after
  reaching >= 5 km/h since the previous standstill; per-km / per-100 km rates only for trips of at least 0.5 km.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from common import REPO_ROOT, get_logger, output_dir, percentile_profile, raw_path, write_csv, write_report, _jsonable

NAME = "vehicle_ved"
SRC = ("vehicle", "vehicle_telemetry_ved")
MAX_DT_S = 30.0
HARSH_MS2 = 3.0  # harsh braking / acceleration threshold (~0.3 g), a common telematics convention
BIN_S, BIN_MAX_GAP_S = 2, 10  # speed averaged in 2 s bins; bins further apart than 10 s are not differenced
PROFILE_EVERY = 20
log = get_logger(NAME)
RENAME = {
    "DayNum": "day_num", "VehId": "veh_id", "Trip": "trip", "Timestamp(ms)": "timestamp_ms",
    "Latitude[deg]": "latitude", "Longitude[deg]": "longitude", "Vehicle Speed[km/h]": "speed_kmh",
    "MAF[g/sec]": "maf_g_s", "Engine RPM[RPM]": "engine_rpm", "Absolute Load[%]": "absolute_load_pct",
    "OAT[DegC]": "outside_air_temp_c", "Fuel Rate[L/hr]": "fuel_rate_l_h",
    "Air Conditioning Power[kW]": "ac_power_kw", "Air Conditioning Power[Watts]": "ac_power_w",
    "Heater Power[Watts]": "heater_power_w", "HV Battery Current[A]": "hv_battery_current_a",
    "HV Battery SOC[%]": "hv_battery_soc_pct", "HV Battery Voltage[V]": "hv_battery_voltage_v",
    "Short Term Fuel Trim Bank 1[%]": "stft_b1_pct", "Short Term Fuel Trim Bank 2[%]": "stft_b2_pct",
    "Long Term Fuel Trim Bank 1[%]": "ltft_b1_pct", "Long Term Fuel Trim Bank 2[%]": "ltft_b2_pct",
}
PROFILE_COLS = ["speed_kmh", "engine_rpm", "absolute_load_pct", "maf_g_s", "outside_air_temp_c", "fuel_rate_l_h",
                "hv_battery_current_a", "hv_battery_soc_pct", "hv_battery_voltage_v"]


def load_vehicles() -> pd.DataFrame:
    a = pd.read_excel(raw_path(*SRC, "raw", "VED_Static_Data_ICE_HEV.xlsx")).rename(columns={"Vehicle Type": "vehicle_type"})
    b = pd.read_excel(raw_path(*SRC, "raw", "VED_Static_Data_PHEV_EV.xlsx")).rename(columns={"EngineType": "vehicle_type"})
    v = pd.concat([a, b], ignore_index=True).rename(columns={
        "VehId": "veh_id", "Vehicle Class": "vehicle_class", "Engine Configuration & Displacement": "engine",
        "Transmission": "transmission", "Drive Wheels": "drive_wheels", "Generalized_Weight": "weight_class_lb"})
    v = v.replace("NO DATA", np.nan)
    if v["veh_id"].duplicated().any():
        raise ValueError("duplicate VehId across static tables")
    return v


def summarise_file(path: Path) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    df = pd.read_csv(path).rename(columns=RENAME)
    df = df.sort_values(["veh_id", "trip", "timestamp_ms"], kind="stable")
    same = (df["veh_id"].eq(df["veh_id"].shift())) & (df["trip"].eq(df["trip"].shift()))
    dt = (df["timestamp_ms"].diff() / 1000.0).where(same, 0.0)
    clipped = int((dt > MAX_DT_S).sum())
    dt = dt.clip(upper=MAX_DT_S)
    df["_dist_km"] = (df["speed_kmh"] + df["speed_kmh"].shift()).where(same, 0.0) / 2 * dt / 3600

    behaviour = driving_behaviour(df)
    g = df.groupby(["veh_id", "trip"])
    s = pd.DataFrame({
        "day_num_start": g["day_num"].min(), "samples": g.size(),
        "duration_min": (g["timestamp_ms"].max() - g["timestamp_ms"].min()) / 60000,
        "distance_km": g["_dist_km"].sum(), "mean_speed_kmh": g["speed_kmh"].mean(), "max_speed_kmh": g["speed_kmh"].max(),
        "idle_share": g["speed_kmh"].apply(lambda x: (x < 1).mean()),
        "mean_engine_rpm": g["engine_rpm"].mean(), "max_engine_rpm": g["engine_rpm"].max(),
        "mean_absolute_load_pct": g["absolute_load_pct"].mean(), "mean_outside_air_temp_c": g["outside_air_temp_c"].mean(),
        "hv_soc_start_pct": g["hv_battery_soc_pct"].first(), "hv_soc_end_pct": g["hv_battery_soc_pct"].last(),
        "hv_mean_voltage_v": g["hv_battery_voltage_v"].mean(), "hv_min_voltage_v": g["hv_battery_voltage_v"].min(),
        "hv_max_voltage_v": g["hv_battery_voltage_v"].max(), "hv_mean_abs_current_a": g["hv_battery_current_a"].apply(lambda x: x.abs().mean()),
        "rpm_coverage": g["engine_rpm"].apply(lambda x: x.notna().mean()),
        "hv_coverage": g["hv_battery_soc_pct"].apply(lambda x: x.notna().mean()),
        "speed_std_kmh": g["speed_kmh"].std(),
        "urban_speed_share": g["speed_kmh"].apply(lambda x: ((x >= 1) & (x < 50)).mean()),
        "highway_speed_share": g["speed_kmh"].apply(lambda x: (x >= 80).mean()),
    }).reset_index()
    s = s.merge(behaviour, on=["veh_id", "trip"], how="left")
    km = s["distance_km"].where(s["distance_km"] >= 0.5)
    s["braking_energy_j_per_kg_per_km"] = s["braking_energy_j_per_kg"] / km
    s["harsh_brakes_per_100km"] = s["harsh_brake_events"] / km * 100
    s["harsh_accels_per_100km"] = s["harsh_accel_events"] / km * 100
    s["stops_per_km"] = s["stops"] / km
    s["hv_soc_delta_pct"] = s["hv_soc_end_pct"] - s["hv_soc_start_pct"]
    s["source_file"] = path.name
    return s, df.drop(columns=["_dist_km"]), clipped


def driving_behaviour(df: pd.DataFrame) -> pd.DataFrame:
    """Per-trip braking energy, harsh events and stops from speed averaged in 2-second bins.

    VED logs speed in whole km/h at irregular, often sub-second intervals; differentiating raw samples turns a 1 km/h
    rounding step into an apparent 1-3 m/s^2 acceleration. Averaging into 2 s bins (a common telematics practice)
    removes that artefact. Bins more than BIN_MAX_GAP_S apart are not differenced (logging gap).
    """
    b = (df.assign(_bin=df["timestamp_ms"] // (BIN_S * 1000))
           .groupby(["veh_id", "trip", "_bin"], sort=True)["speed_kmh"].mean().reset_index())
    same = b["veh_id"].eq(b["veh_id"].shift()) & b["trip"].eq(b["trip"].shift())
    dt = (b["_bin"] - b["_bin"].shift()) * BIN_S
    valid = same & (dt <= BIN_MAX_GAP_S)
    v, vp = b["speed_kmh"] / 3.6, b["speed_kmh"].shift() / 3.6
    acc = ((v - vp) / dt).where(valid)
    b["brake_e"] = ((vp ** 2 - v ** 2) / 2).where(valid & (v < vp), 0.0)  # kinetic energy removed, J/kg
    hb, ha = (acc < -HARSH_MS2).fillna(False), (acc > HARSH_MS2).fillna(False)
    b["harsh_b"] = hb & ~(hb.shift(fill_value=False) & same)  # count events, not samples
    b["harsh_a"] = ha & ~(ha.shift(fill_value=False) & same)
    # Stop = entering standstill (< 1 km/h) after the vehicle reached >= 5 km/h since its previous standstill.
    standstill = b["speed_kmh"] < 1
    entering = standstill & ~(standstill.shift(fill_value=True) & same) & same
    seg = entering.groupby([b["veh_id"], b["trip"]]).cumsum()
    seg_max = b["speed_kmh"].groupby([b["veh_id"], b["trip"], seg]).transform("max")
    prev_seg_max = seg_max.shift().where(same)
    b["stop"] = entering & (prev_seg_max >= 5)
    g = b.groupby(["veh_id", "trip"])
    return pd.DataFrame({"braking_energy_j_per_kg": g["brake_e"].sum(), "harsh_brake_events": g["harsh_b"].sum(),
                         "harsh_accel_events": g["harsh_a"].sum(), "stops": g["stop"].sum()}).reset_index()


def run() -> dict:
    out = output_dir(NAME)
    vehicles = load_vehicles()
    write_csv(vehicles, out / "vehicles.csv", log)
    vtype = dict(zip(vehicles["veh_id"], vehicles["vehicle_type"]))
    files = sorted(raw_path(*SRC, "extracted", "dynamic_weekly").glob("VED_*_week.csv"))
    if len(files) != 54:
        log.warning("expected 54 weekly files, found %d", len(files))
    summaries, profile_parts, samples, clipped_total, rows_total = [], [], {}, 0, 0
    for i, f in enumerate(files, 1):
        s, df, clipped = summarise_file(f)
        summaries.append(s)
        clipped_total += clipped
        rows_total += len(df)
        profile_parts.append(df.iloc[::PROFILE_EVERY][PROFILE_COLS + ["veh_id"]])
        if i == 1:  # demo trips from the first week: the longest trip per vehicle type with its key signals present
            s = s.assign(vehicle_type=s["veh_id"].map(vtype))
            for t, g in s.groupby("vehicle_type"):
                need = "hv_coverage" if t in ("HEV", "PHEV", "EV") else "rpm_coverage"
                g = g[g[need] > 0.05] if (g[need] > 0.05).any() else g
                best = g.sort_values("duration_min", ascending=False).iloc[0]
                samples[t] = df[(df["veh_id"] == best["veh_id"]) & (df["trip"] == best["trip"])].assign(vehicle_type=t)
        log.info("[%d/%d] %s: %d rows, %d trips", i, len(files), f.name, len(df), s.shape[0])

    trips = pd.concat(summaries, ignore_index=True)
    dup_trips = int(trips.duplicated(["veh_id", "trip"]).sum())
    trips = trips.merge(vehicles[["veh_id", "vehicle_type", "vehicle_class"]], on="veh_id", how="left")
    trips["vehicle_type"] = trips["vehicle_type"].fillna("Unknown")
    write_csv(trips, out / "trip_summary.csv", log)
    write_csv(pd.concat(samples.values(), ignore_index=True), out / "sample_trips_timeseries.csv", log)

    prof = pd.concat(profile_parts, ignore_index=True)
    prof["vehicle_type"] = prof["veh_id"].map(vtype).fillna("Unknown")
    profiles = {c: percentile_profile(prof[c]) for c in PROFILE_COLS}
    profiles_by_type = {t: {c: percentile_profile(g[c]) for c in PROFILE_COLS} for t, g in prof.groupby("vehicle_type")}
    (out / "signal_profiles.json").write_text(json.dumps(_jsonable({
        "note": f"Computed on every {PROFILE_EVERY}th row of all weekly files. p01/p99 suggest plausible input ranges; "
                "they are observed values, not manufacturer limits.",
        "all_vehicles": profiles, "by_vehicle_type": profiles_by_type}), indent=2), encoding="utf-8")

    report = {
        "source": "Vehicle Energy Dataset (VED), Oh, Leblanc & Peng 2020, Apache-2.0",
        "match": "DIRECT operating data from real cars; NO health labels",
        "weekly_files": len(files), "rows_total": rows_total, "trips": len(trips), "duplicate_trip_ids_across_files": dup_trips,
        "vehicles_in_static_tables": len(vehicles), "vehicle_type_counts": vehicles["vehicle_type"].value_counts().to_dict(),
        "vehicles_with_trips": int(trips["veh_id"].nunique()), "trips_without_static_record": int((trips["vehicle_type"] == "Unknown").sum()),
        "trips_by_vehicle_type": trips["vehicle_type"].value_counts().to_dict(),
        "time_steps_clipped_to_30s": clipped_total,
        "zero_distance_trips": int((trips["distance_km"] < 0.01).sum()),
        "trip_distance_km": percentile_profile(trips["distance_km"]), "trip_duration_min": percentile_profile(trips["duration_min"]),
        "sample_trips": {t: {"veh_id": int(d["veh_id"].iloc[0]), "trip": int(d["trip"].iloc[0]), "rows": len(d)} for t, d in samples.items()},
        "assumptions": [f"Time steps over {MAX_DT_S:.0f} s clipped when integrating distance.",
                        "Statistics per signal use only samples where that signal is present.",
                        "No health label is derived from these signals (spec Module 1)."],
    }
    write_report(NAME, report, log)
    return report


if __name__ == "__main__":
    run()

"""Telematics: turn a raw trip (time-stamped vehicle speed) into the driving statistics the twins use.

This is a line-by-line port of the VED preprocessing (ml/preprocessing/vehicle_ved.py: summarise_file and
driving_behaviour), so values computed live are identical to the ones the models were trained on (parity tested
against trip_summary.csv on real VED trips).

  trip_summary(samples)            one trip -> distance, braking energy, harsh events, stops, speed statistics
  driver_behaviour(trip)           -> the 4 behaviour inputs of the Driver Twin (wellness model M11)
  wear_window(trips, mass_kg)      -> one driving window for the brake (M07) and tyre (M09) models

Method (unchanged from preprocessing): speed is averaged in 2-second bins (removes the artefact of whole-km/h speed
logging); braking energy = kinetic energy removed per kg; harsh event = |acceleration| > 3.0 m/s^2 (counted once per
event); stop = reaching standstill (< 1 km/h) after having reached >= 5 km/h since the previous standstill.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MAX_DT_S = 30.0
HARSH_MS2 = 3.0
BIN_S, BIN_MAX_GAP_S = 2, 10
MIN_TRIP_KM = 0.5          # shorter trips give no per-km rates (as in preprocessing)
PRESSURE_TARGET_PSI = 35.0


def _behaviour(ts_ms: np.ndarray, speed: np.ndarray) -> dict:
    b = (pd.DataFrame({"_bin": ts_ms // (BIN_S * 1000), "speed_kmh": speed})
           .groupby("_bin", sort=True)["speed_kmh"].mean().reset_index())
    same = pd.Series(np.arange(len(b)) > 0)            # False only for the first bin of the trip
    dt = (b["_bin"] - b["_bin"].shift()) * BIN_S
    valid = same & (dt <= BIN_MAX_GAP_S)
    v, vp = b["speed_kmh"] / 3.6, b["speed_kmh"].shift() / 3.6
    acc = ((v - vp) / dt).where(valid)
    brake_e = ((vp ** 2 - v ** 2) / 2).where(valid & (v < vp), 0.0)
    hb, ha = (acc < -HARSH_MS2).fillna(False), (acc > HARSH_MS2).fillna(False)
    harsh_b = hb & ~(hb.shift(fill_value=False) & same)
    harsh_a = ha & ~(ha.shift(fill_value=False) & same)
    standstill = b["speed_kmh"] < 1
    entering = standstill & ~(standstill.shift(fill_value=True) & same) & same
    seg = entering.cumsum()
    seg_max = b["speed_kmh"].groupby(seg).transform("max")
    prev_seg_max = seg_max.shift().where(same)
    stop = entering & (prev_seg_max >= 5)
    return {"braking_energy_j_per_kg": float(brake_e.sum()), "harsh_brake_events": int(harsh_b.sum()),
            "harsh_accel_events": int(harsh_a.sum()), "stops": int(stop.sum())}


def trip_summary(samples: pd.DataFrame) -> dict:
    """samples: ONE trip with columns timestamp_ms, speed_kmh and optionally outside_air_temp_c."""
    if not {"timestamp_ms", "speed_kmh"} <= set(samples.columns):
        raise ValueError("trip samples need timestamp_ms and speed_kmh")
    s = samples.sort_values("timestamp_ms", kind="stable").reset_index(drop=True)
    if len(s) < 2:
        raise ValueError("a trip needs at least two samples")
    ts, v = s["timestamp_ms"].to_numpy(), s["speed_kmh"]
    dt = (s["timestamp_ms"].diff() / 1000.0).fillna(0.0).clip(upper=MAX_DT_S)
    distance = float(((v + v.shift()) / 2 * dt / 3600).fillna(0.0).sum())
    out = {"distance_km": distance, "duration_min": float((ts.max() - ts.min()) / 60000),
           "mean_speed_kmh": float(v.mean()), "max_speed_kmh": float(v.max()), "speed_std_kmh": float(v.std()),
           "highway_speed_share": float((v >= 80).mean()),
           "mean_outside_air_temp_c": float(s["outside_air_temp_c"].mean())
           if "outside_air_temp_c" in s and s["outside_air_temp_c"].notna().any() else None,
           **_behaviour(ts, v.to_numpy())}
    km = distance if distance >= MIN_TRIP_KM else np.nan
    out.update({"braking_energy_j_per_kg_per_km": out["braking_energy_j_per_kg"] / km,
                "harsh_brakes_per_100km": out["harsh_brake_events"] / km * 100,
                "harsh_accels_per_100km": out["harsh_accel_events"] / km * 100,
                "stops_per_km": out["stops"] / km, "rates_valid": distance >= MIN_TRIP_KM})
    return out


def driver_behaviour(trip: dict) -> dict:
    """The 4 behaviour inputs of the wellness model, from one trip summary (as in the training data)."""
    if not trip.get("rates_valid", True):
        raise ValueError(f"trip shorter than {MIN_TRIP_KM} km: no reliable behaviour rates")
    return {k: float(trip[k]) for k in ("harsh_brakes_per_100km", "harsh_accels_per_100km", "speed_std_kmh",
                                        "stops_per_km")}


def wear_window(trips: list[dict], mass_kg: float, ambient_temp_c: float | None = None) -> dict:
    """One driving window (about 2,000 km in training) for the brake / tyre twins, aggregated over trips exactly as
    the wear simulator aggregated them: totals per distance, and distance-weighted shares, temperatures and pressures.

    Each trip dict: a trip_summary() result, plus `tpms_psi` (mean tyre pressure during the trip). Trips without an
    outside temperature use `ambient_temp_c`."""
    trips = [t for t in trips if t.get("rates_valid", True)]
    if not trips:
        raise ValueError("no trips of at least 0.5 km in this window")
    km = np.array([t["distance_km"] for t in trips])
    total = km.sum()
    temps = []
    for t in trips:
        temp = t.get("mean_outside_air_temp_c")
        if temp is None or (isinstance(temp, float) and np.isnan(temp)):
            if ambient_temp_c is None:
                raise ValueError("a trip has no outside temperature: pass ambient_temp_c")
            temp = ambient_temp_c
        temps.append(temp)
    if any("tpms_psi" not in t for t in trips):
        raise ValueError("each trip needs tpms_psi (mean tyre pressure) for the tyre model")
    dev = np.array([(t["tpms_psi"] - PRESSURE_TARGET_PSI) / PRESSURE_TARGET_PSI for t in trips])
    return {
        "braking_energy_mj_per_100km": mass_kg * sum(t["braking_energy_j_per_kg"] for t in trips) / 1e6 / total * 100,
        "harsh_brakes_per_100km": sum(t["harsh_brake_events"] for t in trips) / total * 100,
        "harsh_accels_per_100km": sum(t["harsh_accel_events"] for t in trips) / total * 100,
        "stops_per_km": sum(t["stops"] for t in trips) / total,
        "highway_share": float((np.array([t["highway_speed_share"] for t in trips]) * km).sum() / total),
        "mean_pressure_deviation_pct": float((dev * km).sum() / total * 100),
        "mean_ambient_temp_c": float((np.array(temps) * km).sum() / total),
        "distance_km": float(total), "trips": len(trips),
    }

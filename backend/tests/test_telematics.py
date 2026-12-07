"""Telematics port: live trip statistics must equal the preprocessing values the models were trained on.

Run from the repository root:  python -m unittest discover -s backend/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cara_core.config import REPO_ROOT  # noqa: E402
from cara_core.telematics import driver_behaviour, trip_summary, wear_window  # noqa: E402

RAW = REPO_ROOT / "dataset" / "vehicle" / "vehicle_telemetry_ved" / "extracted" / "dynamic_weekly" / "VED_171101_week.csv"
SUMMARY = REPO_ROOT / "dataset" / "processed" / "vehicle_ved" / "trip_summary.csv"
COMPARE = ["distance_km", "speed_std_kmh", "highway_speed_share", "braking_energy_j_per_kg", "harsh_brake_events",
           "harsh_accel_events", "stops", "harsh_brakes_per_100km", "harsh_accels_per_100km", "stops_per_km"]


class TestSyntheticTrip(unittest.TestCase):
    def test_brake_from_72_kmh(self):
        # 72 km/h cruise, then 5 m/s^2 braking to standstill: 200 J/kg removed, one harsh brake, one stop
        t = np.arange(0, 60, 0.5)
        v = np.where(t < 30, 72.0, np.maximum(0.0, 72.0 - (t - 30) * 18.0))
        s = trip_summary(pd.DataFrame({"timestamp_ms": (t * 1000).astype(int), "speed_kmh": v}))
        self.assertAlmostEqual(s["braking_energy_j_per_kg"], 200.0, delta=1.0)
        self.assertEqual((s["harsh_brake_events"], s["harsh_accel_events"], s["stops"]), (1, 0, 1))

    def test_wear_window_weights_by_distance(self):
        trips = [{"distance_km": 10, "braking_energy_j_per_kg": 1000, "harsh_brake_events": 1, "harsh_accel_events": 0,
                  "stops": 5, "highway_speed_share": 0.0, "mean_outside_air_temp_c": 10, "tpms_psi": 35},
                 {"distance_km": 30, "braking_energy_j_per_kg": 1000, "harsh_brake_events": 1, "harsh_accel_events": 2,
                  "stops": 3, "highway_speed_share": 1.0, "mean_outside_air_temp_c": 20, "tpms_psi": 31.5}]
        w = wear_window(trips, mass_kg=1500)
        self.assertAlmostEqual(w["braking_energy_mj_per_100km"], 1500 * 2000 / 1e6 / 40 * 100)
        self.assertAlmostEqual(w["highway_share"], 0.75)
        self.assertAlmostEqual(w["mean_ambient_temp_c"], 17.5)
        self.assertAlmostEqual(w["mean_pressure_deviation_pct"], -7.5)
        self.assertAlmostEqual(w["stops_per_km"], 0.2)


@unittest.skipUnless(RAW.exists() and SUMMARY.exists(), "raw VED data not available")
class TestParityWithPreprocessing(unittest.TestCase):
    def test_real_ved_trips(self):
        raw = pd.read_csv(RAW, usecols=["VehId", "Trip", "Timestamp(ms)", "Vehicle Speed[km/h]", "OAT[DegC]"]).rename(
            columns={"VehId": "veh_id", "Trip": "trip", "Timestamp(ms)": "timestamp_ms",
                     "Vehicle Speed[km/h]": "speed_kmh", "OAT[DegC]": "outside_air_temp_c"})
        ref = pd.read_csv(SUMMARY)
        ref = ref[ref["source_file"] == RAW.name].set_index(["veh_id", "trip"])
        keys = list(ref.index)[::10]                       # every 10th trip of the week
        checked = 0
        for veh, trip in keys:
            g = raw[(raw["veh_id"] == veh) & (raw["trip"] == trip)]
            if len(g) < 2:
                continue
            live, r = trip_summary(g), ref.loc[(veh, trip)]
            for c in COMPARE:
                exp, got = r[c], live[c]
                if pd.isna(exp):
                    self.assertTrue(got is None or np.isnan(got), f"{veh}/{trip} {c}")
                else:
                    self.assertAlmostEqual(got, exp, places=6, msg=f"{veh}/{trip} {c}")
            if live["rates_valid"]:
                self.assertEqual(set(driver_behaviour(live)), {"harsh_brakes_per_100km", "harsh_accels_per_100km",
                                                               "speed_std_kmh", "stops_per_km"})
            checked += 1
        self.assertGreater(checked, 50)
        print(f"\n  telematics parity: {checked} real VED trips identical to preprocessing", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for the CARA preprocessing logic, using small synthetic inputs with known answers.

Run from the repository root:  python -m unittest discover -s ml/tests -v
These tests do not need the downloaded datasets.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "preprocessing"))

import driver_drivedb  # noqa: E402
import engine_cmapss  # noqa: E402
import environment_stats19  # noqa: E402
import vehicle_ved  # noqa: E402
from wfdb_reader import read_record  # noqa: E402


class WfdbReaderTest(unittest.TestCase):
    def _write(self, folder: Path, a: np.ndarray, b: np.ndarray, checksum_b: int | None = None) -> Path:
        # signal A: 2 samples per frame, gain 1000, baseline 0; signal B: 1 sample per frame, gain 2 with baseline 10
        frames = np.column_stack([a.reshape(-1, 2), b]).astype("<i2")
        frames.tofile(folder / "rec.dat")
        cs = lambda x: int(np.int16(np.uint16(int(x.astype(np.int64).sum()) % 65536)))  # noqa: E731
        (folder / "rec.hea").write_text(
            f"rec 2 4 {b.size}\n"
            f"rec.dat 16x2 1000 16 0 {a[0]} {cs(a)} 0 foot GSR\n"
            f"rec.dat 16 2(10)/bpm 16 0 {b[0]} {cs(b) if checksum_b is None else checksum_b} 0 HR\n")
        return folder / "rec.hea"

    def test_multifrequency_gain_baseline_and_checksum(self):
        a = np.array([1000, 2000, 3000, 4000, -1000, 0], dtype=np.int16)
        b = np.array([150, 160, 170], dtype=np.int16)
        with tempfile.TemporaryDirectory() as d:
            rec = read_record(self._write(Path(d), a, b))
        gsr, hr = rec.get("foot gsr"), rec.get("HR")
        np.testing.assert_allclose(gsr.physical, a / 1000)
        np.testing.assert_allclose(hr.physical, (b - 10) / 2)
        self.assertEqual(hr.units, "bpm")
        self.assertEqual(gsr.fs, 8.0)
        self.assertTrue(gsr.checksum_ok and hr.checksum_ok)
        self.assertAlmostEqual(rec.duration_s, 0.75)

    def test_bad_checksum_detected(self):
        a = np.zeros(4, dtype=np.int16)
        b = np.array([1, 2], dtype=np.int16)
        with tempfile.TemporaryDirectory() as d:
            rec = read_record(self._write(Path(d), a, b, checksum_b=999))
        self.assertFalse(rec.get("HR").checksum_ok)


class MarkerEventTest(unittest.TestCase):
    def test_events_within_merge_window_are_one_event(self):
        fs = 10.0
        x = np.zeros(int(600 * fs))
        for t in (100, 120, 400):  # 100 s and 120 s are within 60 s -> one event
            x[int(t * fs)] = 50
        self.assertEqual(driver_drivedb._marker_events(x, fs), [99.9, 399.9])


class CmapssTargetTest(unittest.TestCase):
    def test_rul_offset_and_cap(self):
        df = pd.DataFrame({"unit": [1] * 3 + [2] * 2, "cycle": [1, 2, 3, 1, 2]})
        out = engine_cmapss._add_targets(df.copy(), pd.Series({1: 10, 2: 200}))
        self.assertEqual(out["rul"].tolist(), [12, 11, 10, 201, 200])
        self.assertEqual(out["rul_capped"].tolist(), [12, 11, 10, 125, 125])
        self.assertAlmostEqual(out["health_pct"].iloc[-1], 100.0)
        self.assertAlmostEqual(out["health_pct"].iloc[2], 8.0)


class WilsonIntervalTest(unittest.TestCase):
    def test_known_value(self):
        lo, hi = environment_stats19._wilson(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=4)
        self.assertAlmostEqual(hi, 0.5962, places=4)

    def test_empty_group(self):
        self.assertTrue(all(np.isnan(environment_stats19._wilson(0, 0))))


class VedTripSummaryTest(unittest.TestCase):
    def test_distance_integration_and_gap_clipping(self):
        rows = []
        for i in range(101):  # trip 1: 36 km/h for 100 s, 1 s steps -> 1.0 km
            rows.append({"DayNum": 1, "VehId": 7, "Trip": 1, "Timestamp(ms)": i * 1000, "Vehicle Speed[km/h]": 36.0})
        for t in (0, 1000, 301000):  # trip 2: 300 s logging gap must be clipped to 30 s
            rows.append({"DayNum": 2, "VehId": 7, "Trip": 2, "Timestamp(ms)": t, "Vehicle Speed[km/h]": 36.0})
        df = pd.DataFrame(rows)
        for col in vehicle_ved.RENAME:
            if col not in df:
                df[col] = np.nan
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "VED_000000_week.csv"
            df.to_csv(p, index=False)
            summary, _, clipped = vehicle_ved.summarise_file(p)
        s = summary.set_index("trip")
        self.assertAlmostEqual(s.loc[1, "distance_km"], 1.0, places=6)
        self.assertAlmostEqual(s.loc[2, "distance_km"], 36.0 * 31 / 3600, places=6)
        self.assertEqual(clipped, 1)

    def test_braking_energy_and_harsh_event(self):
        # 72 km/h (20 m/s) cruise, then 5 m/s^2 braking to standstill, then stopped
        speeds = [72.0] * 10 + [54.0, 36.0, 18.0, 0.0] + [0.0] * 6
        df = pd.DataFrame({"DayNum": 1, "VehId": 1, "Trip": 1, "Timestamp(ms)": np.arange(len(speeds)) * 1000,
                           "Vehicle Speed[km/h]": speeds})
        for col in vehicle_ved.RENAME:
            if col not in df:
                df[col] = np.nan
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "VED_000001_week.csv"
            df.to_csv(p, index=False)
            s, _, _ = vehicle_ved.summarise_file(p)
        row = s.iloc[0]
        self.assertAlmostEqual(row["braking_energy_j_per_kg"], 20.0 ** 2 / 2, places=6)  # all kinetic energy removed
        self.assertEqual(row["harsh_brake_events"], 1)  # one event, although several samples exceed 3 m/s^2
        self.assertEqual(row["harsh_accel_events"], 0)
        self.assertEqual(row["stops"], 1)


if __name__ == "__main__":
    unittest.main()

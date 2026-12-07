"""Driver physiological-stress preprocessing: PhysioNet "Stress Recognition in Automobile Drivers" (drivedb).

Input : dataset/driver/driver_stress_physionet_drivedb/raw/drive*.hea / .dat (checksums verified by wfdb_reader)
Output: dataset/processed/driver_drivedb/
  - records.csv            one row per recording: duration, available signals, checksum status, notes
  - physiology_1hz.csv     1-second means: heart rate, hand / foot skin conductance (GSR), respiration, EMG RMS, marker
  - windows_60s.csv        60-second feature windows (mean / std / slope) for stress modelling
  - marker_events.csv      segment-change marker events (clustered), in minutes from record start
  - quality_report.json

What this does NOT do
---------------------
It does NOT assign stress labels. The published dataset has no per-segment stress ratings; the literature uses the
driving segment (rest / highway / city) as a stress proxy, located with the marker channel. The marker events here are
noisy (clusters, spurious bursts, a record without a marker channel), so mapping events to segments must be done as a
separate, reviewed step and documented. This module provides the events and the features to make that step possible.

Units: HR is in beats per minute. GSR, respiration and EMG are in the header's calibrated units, which the header does
not name; use them as relative within-record signals (e.g. z-score per record), not as absolute physiological values.
Wellness outputs built on this must not be presented as medical or psychological diagnosis.
"""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

from common import get_logger, output_dir, raw_path, write_csv, write_report
from wfdb_reader import Record, read_record

NAME = "driver_drivedb"
SRC = ("driver", "driver_stress_physionet_drivedb", "raw")
WINDOW_S = 60
EVENT_MERGE_S = 60  # marker crossings closer than this are one event
log = get_logger(NAME)
CANON = {"ecg": "ecg", "emg": "emg", "foot gsr": "foot_gsr", "hand gsr": "hand_gsr", "hr": "hr_bpm", "resp": "resp",
         "marker": "marker"}


def _bin_mean(x: np.ndarray, fs: float, n_bins: int) -> np.ndarray:
    idx = np.minimum((np.arange(x.size) / fs).astype(int), n_bins - 1)
    s = np.bincount(idx, weights=x, minlength=n_bins)
    c = np.bincount(idx, minlength=n_bins)
    return np.divide(s, c, out=np.full(n_bins, np.nan), where=c > 0)


def _marker_events(x: np.ndarray, fs: float) -> list[float]:
    med = np.median(x)
    thr = med + (np.percentile(x, 99.9) - med) / 2
    rises = np.flatnonzero(np.diff((x > thr).astype(np.int8)) == 1) / fs
    events: list[float] = []
    for t in rises:
        if not events or t - events[-1] > EVENT_MERGE_S:
            events.append(float(t))
    return events


def _one_hz(rec: Record) -> pd.DataFrame:
    n = int(np.ceil(rec.duration_s))
    out = {"record": rec.name, "t_s": np.arange(n)}
    for s in rec.signals:
        key = CANON.get(s.name.lower())
        if key is None or key == "ecg":
            continue  # ECG is high-frequency raw waveform; HR is provided as its own channel
        if key == "emg":
            x = s.physical - s.physical.mean()
            out["emg_rms"] = np.sqrt(_bin_mean(x * x, s.fs, n))
        else:
            out[key] = _bin_mean(s.physical, s.fs, n)
    return pd.DataFrame(out)


def _windows(df: pd.DataFrame, events_s: list[float]) -> pd.DataFrame:
    df = df.assign(window=df["t_s"] // WINDOW_S)
    feats = [c for c in ("hr_bpm", "hand_gsr", "foot_gsr", "resp", "emg_rms") if c in df]
    rows = []
    for w, g in df.groupby("window"):
        if len(g) < WINDOW_S * 0.9:
            continue  # incomplete final window
        r = {"record": g["record"].iloc[0], "window_start_min": w * WINDOW_S / 60}
        for f in feats:
            v = g[f].to_numpy()
            ok = np.isfinite(v)
            r[f"{f}_mean"] = v[ok].mean() if ok.any() else np.nan
            r[f"{f}_std"] = v[ok].std() if ok.any() else np.nan
            r[f"{f}_slope_per_min"] = np.polyfit(g["t_s"].to_numpy()[ok] / 60, v[ok], 1)[0] if ok.sum() > 2 else np.nan
        r["marker_event_in_window"] = any(w * WINDOW_S <= e < (w + 1) * WINDOW_S for e in events_s)
        rows.append(r)
    return pd.DataFrame(rows)


def run() -> dict:
    out = output_dir(NAME)
    headers = sorted(raw_path(*SRC).glob("drive*.hea"))
    rec_rows, hz_parts, win_parts, ev_rows, hashes = [], [], [], [], {}
    for h in headers:
        rec = read_record(h)
        names = [CANON.get(s.name.lower(), s.name) for s in rec.signals]
        for s, nm in zip(rec.signals, names):
            hashes.setdefault((nm, hashlib.sha1(s.physical.tobytes()).hexdigest()), []).append(rec.name)
        marker = rec.get("marker")
        events = _marker_events(marker.physical, marker.fs) if marker is not None else []
        ev_rows += [{"record": rec.name, "event_index": i, "time_min": t / 60} for i, t in enumerate(events)]
        hz = _one_hz(rec)
        hz_parts.append(hz)
        win_parts.append(_windows(hz, events))
        rec_rows.append({
            "record": rec.name, "duration_min": rec.duration_s / 60, "frame_rate_hz": rec.frame_rate,
            "signals": "|".join(names), "has_hr": "hr_bpm" in names, "has_marker": marker is not None,
            "has_hand_gsr": "hand_gsr" in names, "marker_events": len(events),
            "checksums_ok": all(s.checksum_ok for s in rec.signals),
            "hr_median_bpm": float(np.median(rec.get("hr").physical)) if rec.get("hr") is not None else np.nan,
            "original_signal_names": "|".join(s.name for s in rec.signals),
        })
    duplicates = [{"signal": k[0], "records": v} for k, v in hashes.items() if len(v) > 1]
    records = pd.DataFrame(rec_rows)
    dup_note = {r: [] for r in records["record"]}
    for d in duplicates:
        for r in d["records"]:
            dup_note[r].append(f"{d['signal']} identical to {','.join(x for x in d['records'] if x != r)}")
    records["notes"] = records["record"].map(lambda r: "; ".join(dup_note[r]))
    # Recordings sharing any identical signal are the same drive. Keep the first (alphabetical) for modelling, so one
    # drive cannot appear on both sides of a train / test split.
    dup_of = {}
    for d in duplicates:
        first, *rest = sorted(d["records"])
        for r in rest:
            dup_of.setdefault(r, first)
    records["duplicate_of"] = records["record"].map(dup_of)
    records["use_for_modelling"] = records["duplicate_of"].isna()

    write_csv(records, out / "records.csv", log)
    write_csv(pd.concat(hz_parts, ignore_index=True), out / "physiology_1hz.csv", log)
    windows = pd.concat(win_parts, ignore_index=True)
    write_csv(windows, out / "windows_60s.csv", log)
    write_csv(pd.DataFrame(ev_rows), out / "marker_events.csv", log)

    report = {
        "source": "PhysioNet drivedb v1.0.0 (ODC-By 1.0), Healey & Picard 2005",
        "match": "PARTIAL: real drivers, physiological signals only, no stress ratings",
        "records": len(records), "total_minutes": records["duration_min"].sum(),
        "all_checksums_ok": bool(records["checksums_ok"].all()),
        "records_without_hr": records.loc[~records["has_hr"], "record"].tolist(),
        "records_without_marker": records.loc[~records["has_marker"], "record"].tolist(),
        "records_without_hand_gsr": records.loc[~records["has_hand_gsr"], "record"].tolist(),
        "identical_signals_across_records": duplicates,
        "excluded_from_modelling_as_duplicate": {r: f for r, f in dup_of.items()},
        "records_for_modelling": int(records["use_for_modelling"].sum()),
        "windows_60s": len(windows), "marker_events_per_record": records.set_index("record")["marker_events"].to_dict(),
        "assumptions": [
            "No stress labels assigned; segment mapping from markers is a separate reviewed step.",
            f"Marker events: rising crossings of (median + half the distance to the 99.9th percentile), merged within {EVENT_MERGE_S} s.",
            "Channel names normalised case-insensitively (e.g. 'hand GSr' -> hand_gsr).",
            "GSR / RESP / EMG units are not named in the headers: treat as relative signals.",
            "Not a medical or psychological diagnosis.",
        ],
        "split_guidance": "Split by record (driver/drive), never by window: windows from one drive are strongly correlated.",
    }
    write_report(NAME, report, log)
    return report


if __name__ == "__main__":
    run()

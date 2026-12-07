"""Segment labels for PhysioNet drivedb, from the marker channel and the published drive protocol (rule-based,
checked, auditable; no label is guessed for records that do not pass the checks).

Protocol (Healey & Picard 2005, IEEE Trans. Intelligent Transportation Systems 6(2):156-166; the source study of
drivedb): each drive starts and ends with a ~15-minute rest with the car parked, and in between follows a fixed route
city -> highway -> city -> highway -> city. The study rates the periods as low (rest), medium (highway) and high
(city) stress. The marker channel records a pulse at each period change.

Rules applied per record (only records with use_for_modelling = True and a marker channel):
  1. Boundaries = marker times. 8 markers = start, 6 transitions, end. With 7 markers, the missing one is restored
     ONLY if the timing identifies it: first marker 13-17 min into the record -> the start marker is missing (rest
     began at 0); or the record continues 13-17 min after the last marker -> the end marker is missing (rest ends
     with the recording). Any other marker count -> rejected.
  2. Checks: first rest 13-17 min; final rest 13-17 min, or cut short by the end of the recording (flagged);
     every driving period at least 3 min. A record failing any check is rejected, with the reason.
  3. Window labels (60-s windows from preprocessing): a window is labelled only if it lies entirely inside a period,
     starts at least 1 min after the period began, and contains no marker pulse (transitions are excluded).

Outputs (dataset/processed/driver_drivedb/):
  segment_labels.csv        one row per period of each accepted record
  window_labels.csv         windows_60s.csv + segment, stress_level (low / medium / high), or unlabelled
  labelling_report.json     accepted / rejected records and the reason for each

Run from the repository root:  python ml/training/driver/drivedb_segment_labels.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from common_training import get_logger, processed  # noqa: E402

log = get_logger("drivedb_labels")
SEGMENTS = ["rest1", "city1", "highway1", "city2", "highway2", "city3", "rest2"]
LEVEL = {"rest": "low", "highway": "medium", "city": "high"}
REST_RANGE = (13.0, 17.0)
MIN_DRIVE_MIN = 3.0
SKIP_AFTER_BOUNDARY_MIN = 1.0


def boundaries(markers: list[float], duration: float) -> tuple[list[float] | None, str]:
    m = sorted(markers)
    if len(m) == 8:
        return m, "8 markers"
    if len(m) == 7:
        if REST_RANGE[0] <= m[0] <= REST_RANGE[1]:
            return [0.0] + m, "7 markers: start marker missing, first rest begins with the recording"
        if REST_RANGE[0] <= duration - m[-1] <= REST_RANGE[1]:
            return m + [duration], "7 markers: end marker missing, final rest ends with the recording"
        return None, "7 markers and the missing one cannot be identified from the timing"
    return None, f"{len(m)} markers: does not match the 8-boundary protocol"


def check(b: list[float], duration: float) -> tuple[bool, str, bool]:
    lengths = [b2 - b1 for b1, b2 in zip(b, b[1:])]
    if any(x <= 0 for x in lengths):
        return False, "boundaries not increasing", False
    if not REST_RANGE[0] <= lengths[0] <= REST_RANGE[1]:
        return False, f"first rest {lengths[0]:.1f} min (expected 13-17)", False
    truncated = False
    if not REST_RANGE[0] <= lengths[-1] <= REST_RANGE[1]:
        if b[-1] >= duration - 0.5 and lengths[-1] >= 1.5:
            truncated = True
        else:
            return False, f"final rest {lengths[-1]:.1f} min (expected 13-17)", False
    short = [f"{SEGMENTS[i + 1]} {x:.1f} min" for i, x in enumerate(lengths[1:-1]) if x < MIN_DRIVE_MIN]
    if short:
        return False, "driving period too short: " + ", ".join(short), False
    return True, "passes all checks" + ("; final rest cut short by the end of the recording" if truncated else ""), truncated


def main() -> None:
    folder = processed("driver_drivedb")
    records = pd.read_csv(folder / "records.csv")
    markers = pd.read_csv(folder / "marker_events.csv")
    windows = pd.read_csv(folder / "windows_60s.csv")
    seg_rows, report = [], {}
    for r in records.itertuples():
        if not r.use_for_modelling:
            report[r.record] = {"accepted": False, "reason": f"excluded in preprocessing (duplicate of {r.duplicate_of})"}
            continue
        mk = markers.loc[markers["record"] == r.record, "time_min"].tolist()
        if not mk:
            report[r.record] = {"accepted": False, "reason": "no marker channel / no marker events"}
            continue
        b, how = boundaries(mk, r.duration_min)
        if b is None:
            report[r.record] = {"accepted": False, "reason": how, "markers_min": [round(x, 2) for x in mk]}
            continue
        ok, why, truncated = check(b, r.duration_min)
        report[r.record] = {"accepted": ok, "reason": f"{how}; {why}", "boundaries_min": [round(x, 2) for x in b]}
        if ok:
            for i, name in enumerate(SEGMENTS):
                seg_rows.append({"record": r.record, "segment": name, "start_min": b[i], "end_min": b[i + 1],
                                 "length_min": b[i + 1] - b[i], "stress_level": LEVEL[name.rstrip("123")],
                                 "final_rest_truncated": truncated and name == "rest2"})
    segs = pd.DataFrame(seg_rows)

    windows["segment"], windows["stress_level"] = None, None
    for s in segs.itertuples():
        inside = ((windows["record"] == s.record) & (windows["window_start_min"] >= s.start_min + SKIP_AFTER_BOUNDARY_MIN)
                  & (windows["window_start_min"] + 1.0 <= s.end_min) & ~windows["marker_event_in_window"])
        windows.loc[inside, "segment"] = s.segment
        windows.loc[inside, "stress_level"] = s.stress_level
    segs.to_csv(folder / "segment_labels.csv", index=False)
    windows.to_csv(folder / "window_labels.csv", index=False)
    accepted = [k for k, v in report.items() if v["accepted"]]
    summary = {"protocol_source": "Healey & Picard 2005, IEEE T-ITS 6(2):156-166",
               "rules": {"rest_range_min": REST_RANGE, "min_driving_period_min": MIN_DRIVE_MIN,
                         "skip_after_boundary_min": SKIP_AFTER_BOUNDARY_MIN},
               "accepted_records": accepted, "rejected_records": [k for k in report if k not in accepted],
               "labelled_windows_by_level": windows["stress_level"].value_counts().to_dict(),
               "labelled_windows_by_segment": windows["segment"].value_counts().to_dict(), "records": report}
    (folder / "labelling_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    for k, v in report.items():
        log.info("%-9s %-8s %s", k, "ACCEPT" if v["accepted"] else "reject", v["reason"])
    log.info("labelled windows: %s", summary["labelled_windows_by_level"])


if __name__ == "__main__":
    main()

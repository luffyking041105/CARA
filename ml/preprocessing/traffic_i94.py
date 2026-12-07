"""Traffic + weather preprocessing: UCI Metro Interstate Traffic Volume (westbound I-94, Minneapolis-St Paul).

Input : dataset/environment/traffic_weather_metro_i94/extracted/Metro_Interstate_Traffic_Volume.csv
Output: dataset/processed/traffic_i94/
  - traffic_hourly_clean.csv   one row per hour, deduplicated, units converted, CARA traffic + weather categories
  - quality_report.json

Cleaning
--------
- Duplicate hours: the source repeats an hour once per weather description. Rows are merged per hour; all
  descriptions are joined with "|" and the most severe weather category is kept. Rows for the same hour with
  different traffic volumes are counted in the report (volume = first value).
- Physically impossible values are set to missing, not deleted: temp = 0 K, rain_1h > 100 mm (the record is
  9,831 mm in one hour).
- Holidays are marked only on the midnight row in the source; the label is applied to the whole calendar day.
- Gaps: missing hours are NOT filled. ``segment_id`` increases at every gap, so time-series models can use
  contiguous segments only.

CARA traffic density (DESIGN CHOICE, documented)
------------------------------------------------
The ERS traffic term uses density in [0, 1]. Here
    traffic_density = clip(traffic_volume / P99(traffic_volume), 0, 1)
where P99 is the 99th percentile of hourly volume on this road (stored in the report). Categories:
Low < 1/3 <= Moderate < 2/3 <= Heavy. Both are CARA design choices for this one road, not a congestion measure.

CARA weather mapping (PROTOTYPE INTERPRETATION): Clear, Clouds -> Clear | Rain, Drizzle -> Rain |
Thunderstorm, Squall -> Storm | Mist, Fog, Haze, Smoke -> Fog | Snow -> Snow (no draft category).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from common import get_logger, output_dir, percentile_profile, raw_path, write_csv, write_report

NAME = "traffic_i94"
log = get_logger(NAME)
CARA_WEATHER = {"Clear": "Clear", "Clouds": "Clear", "Rain": "Rain", "Drizzle": "Rain", "Thunderstorm": "Storm",
                "Squall": "Storm", "Mist": "Fog", "Fog": "Fog", "Haze": "Fog", "Smoke": "Fog", "Snow": "Snow"}
SEVERITY_ORDER = {"Clear": 0, "Rain": 1, "Snow": 2, "Fog": 3, "Storm": 4}  # used only to pick one category per hour


def run() -> dict:
    t = pd.read_csv(raw_path("environment", "traffic_weather_metro_i94", "extracted", "Metro_Interstate_Traffic_Volume.csv"))
    n_raw = len(t)
    t["date_time"] = pd.to_datetime(t["date_time"])
    t["cara_weather"] = t["weather_main"].map(CARA_WEATHER).fillna("Unknown")
    unmapped = sorted(t.loc[t["cara_weather"] == "Unknown", "weather_main"].unique().tolist())

    inconsistent_volume = int((t.groupby("date_time")["traffic_volume"].nunique() > 1).sum())
    t["_sev"] = t["cara_weather"].map(SEVERITY_ORDER).fillna(-1)
    t = t.sort_values(["date_time", "_sev"], ascending=[True, False])
    agg = t.groupby("date_time").agg(
        holiday=("holiday", "first"), temp_k=("temp", "first"), rain_1h_mm=("rain_1h", "first"),
        snow_1h_mm=("snow_1h", "first"), clouds_pct=("clouds_all", "first"), traffic_volume=("traffic_volume", "first"),
        cara_weather=("cara_weather", "first"),
        weather_main=("weather_main", lambda s: "|".join(dict.fromkeys(s))),
        weather_description=("weather_description", lambda s: "|".join(dict.fromkeys(s))),
    ).reset_index()

    bad_temp = agg["temp_k"] <= 0
    bad_rain = agg["rain_1h_mm"] > 100
    agg.loc[bad_temp, "temp_k"] = np.nan
    agg.loc[bad_rain, "rain_1h_mm"] = np.nan
    agg["temp_c"] = agg["temp_k"] - 273.15

    day = agg["date_time"].dt.normalize()
    hol = agg.dropna(subset=["holiday"]).loc[lambda d: d["holiday"] != "None"].assign(day=lambda d: d["date_time"].dt.normalize())
    agg["holiday"] = day.map(dict(zip(hol["day"], hol["holiday"])))
    agg["is_holiday"] = agg["holiday"].notna()

    agg["hour"] = agg["date_time"].dt.hour
    agg["day_of_week"] = agg["date_time"].dt.dayofweek
    agg["is_weekend"] = agg["day_of_week"] >= 5
    gap = agg["date_time"].diff() != pd.Timedelta(hours=1)
    agg["segment_id"] = gap.cumsum() - 1

    p99 = float(agg["traffic_volume"].quantile(0.99))
    agg["traffic_density"] = (agg["traffic_volume"] / p99).clip(0, 1)
    agg["traffic_category"] = pd.cut(agg["traffic_density"], [-np.inf, 1 / 3, 2 / 3, np.inf],
                                     labels=["Low", "Moderate", "Heavy"], right=False).astype(str)

    write_csv(agg, output_dir(NAME) / "traffic_hourly_clean.csv", log)
    seg_len = agg.groupby("segment_id").size()
    expected = int((agg["date_time"].max() - agg["date_time"].min()) / pd.Timedelta(hours=1)) + 1
    report = {
        "source": "UCI 492 Metro Interstate Traffic Volume (CC BY 4.0); weather from OpenWeather",
        "rows_raw": n_raw, "rows_clean_hours": len(agg), "duplicate_rows_merged": n_raw - len(agg),
        "hours_with_inconsistent_volume": inconsistent_volume,
        "period": {"start": agg["date_time"].min(), "end": agg["date_time"].max(), "expected_hours": expected,
                   "missing_hours": expected - len(agg)},
        "contiguous_segments": {"count": int(seg_len.size), "longest_hours": int(seg_len.max()),
                                "segments_over_168h": int((seg_len >= 168).sum())},
        "values_set_missing": {"temp_k_le_0": int(bad_temp.sum()), "rain_1h_gt_100mm": int(bad_rain.sum())},
        "unmapped_weather_main": unmapped,
        "traffic_density_reference_p99_vehicles_per_hour": p99,
        "traffic_category_counts": agg["traffic_category"].value_counts().to_dict(),
        "cara_weather_counts": agg["cara_weather"].value_counts().to_dict(),
        "holiday_days": int(agg.loc[agg["is_holiday"], "date_time"].dt.normalize().nunique()),
        "profiles": {c: percentile_profile(agg[c]) for c in ["traffic_volume", "temp_c", "rain_1h_mm", "snow_1h_mm", "clouds_pct"]},
        "assumptions": [
            "traffic_density = volume / P99 volume, clipped to [0, 1]; Low/Moderate/Heavy at 1/3 and 2/3: CARA design choices.",
            "Most severe weather category kept per hour (order Storm > Fog > Snow > Rain > Clear), all descriptions retained.",
            "Impossible values set to missing; gaps left unfilled and marked by segment_id.",
        ],
    }
    write_report(NAME, report, log)
    return report


if __name__ == "__main__":
    run()

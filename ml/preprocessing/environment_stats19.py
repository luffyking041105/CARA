"""Environmental-risk preprocessing: UK STATS19 police-recorded injury collisions, 2023 and 2024.

Input : dataset/environment/road_collisions_uk_stats19/raw/dft-road-casualty-statistics-collision-{2023,2024}.csv
        dataset/environment/road_collisions_uk_stats19/raw/stats19_schema_code_lookup.csv
Output: dataset/processed/environment_stats19/
  - collisions_clean.csv          one row per collision: decoded conditions + CARA categories + severity
  - severity_by_condition.csv     severity share per weather / road / light / speed / urban-rural / weather x road
  - quality_report.json

Severity measure
----------------
Police forces record injury severity with different systems (CRASH vs. legacy). DfT therefore publishes
adjusted severity: ``collision_adjusted_severity_serious`` is the estimated probability that a non-fatal collision
would have been serious under the injury-based system. We use
    ksi_adjusted = 1 if fatal else collision_adjusted_severity_serious
("killed or seriously injured", adjusted) as the main severity measure, and keep the unadjusted ``ksi_reported``.

CARA category mapping (PROTOTYPE INTERPRETATION)
------------------------------------------------
The CARA research draft defines weather Clear / Rain / Fog / Storm and road Dry / Wet / Icy. STATS19 codes are
mapped as below. Snow and "fine + high winds" have no draft category and are kept separate as Snow / Windy.
    weather: 1 Clear | 2 Rain | 5 Storm (rain + high winds) | 7 Fog | 3, 6 Snow | 4 Windy | 8 Other | 9, -1 Unknown
    road   : 1 Dry | 2, 5 Wet (wet/damp, flood) | 3, 4 Icy (snow, frost/ice) | 6, 7 Contaminated (oil, mud) | 9, -1 Unknown
    light  : 1 Daylight | 4 Dark_lit | 5, 6 Dark_unlit | 7, -1 Unknown

Limitation: this is severity GIVEN a collision. Without exposure data (distance driven in each condition) it does not
give crash rates. It is suitable for checking the relative ordering and spacing of ERS condition scores.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from common import get_logger, output_dir, raw_path, write_csv, write_report

NAME = "environment_stats19"
YEARS = (2023, 2024)
SRC = ("environment", "road_collisions_uk_stats19", "raw")
log = get_logger(NAME)

KEEP = ["collision_index", "collision_year", "date", "time", "day_of_week", "latitude", "longitude",
        "collision_severity", "collision_adjusted_severity_serious", "number_of_vehicles", "number_of_casualties",
        "road_type", "speed_limit", "light_conditions", "weather_conditions", "road_surface_conditions",
        "urban_or_rural_area"]
DECODE = ["collision_severity", "road_type", "light_conditions", "weather_conditions", "road_surface_conditions",
          "urban_or_rural_area", "day_of_week"]
CARA_WEATHER = {1: "Clear", 2: "Rain", 5: "Storm", 7: "Fog", 3: "Snow", 6: "Snow", 4: "Windy", 8: "Other", 9: "Unknown", -1: "Unknown"}
CARA_ROAD = {1: "Dry", 2: "Wet", 5: "Wet", 3: "Icy", 4: "Icy", 6: "Contaminated", 7: "Contaminated", 9: "Unknown", -1: "Unknown"}
CARA_LIGHT = {1: "Daylight", 4: "Dark_lit", 5: "Dark_unlit", 6: "Dark_unlit", 7: "Unknown", -1: "Unknown"}
GROUPINGS = {
    "weather": ["cara_weather"], "road": ["cara_road"], "light": ["cara_light"], "speed_limit": ["speed_limit"],
    "urban_rural": ["urban_or_rural_area_label"], "weather_x_road": ["cara_weather", "cara_road"],
}


def _wilson(k: float, n: float, z: float = 1.96) -> tuple[float, float]:
    """95 % Wilson interval for a proportion (k may be fractional with adjusted severity)."""
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def _lookup() -> dict[str, dict[int, str]]:
    s = pd.read_csv(raw_path(*SRC, "stats19_schema_code_lookup.csv"))
    s = s[(s["table"] == "collision") & s["code"].notna()]
    out = {}
    for var, g in s.groupby("variable"):
        codes = pd.to_numeric(g["code"], errors="coerce")
        out[var] = dict(zip(codes[codes.notna()].astype(int), g.loc[codes.notna(), "label"]))
    return out


def run() -> dict:
    frames = []
    for y in YEARS:
        df = pd.read_csv(raw_path(*SRC, f"dft-road-casualty-statistics-collision-{y}.csv"), low_memory=False)
        missing = set(KEEP) - set(df.columns)
        if missing:
            raise ValueError(f"{y}: missing columns {missing}")
        frames.append(df[KEEP])
    df = pd.concat(frames, ignore_index=True)
    n_raw = len(df)
    dup = int(df["collision_index"].duplicated().sum())
    df = df.drop_duplicates("collision_index")

    lut = _lookup()
    for col in DECODE:
        df[f"{col}_label"] = df[col].map(lut.get(col, {})).fillna("Undecoded")
    df["cara_weather"] = df["weather_conditions"].map(CARA_WEATHER).fillna("Unknown")
    df["cara_road"] = df["road_surface_conditions"].map(CARA_ROAD).fillna("Unknown")
    df["cara_light"] = df["light_conditions"].map(CARA_LIGHT).fillna("Unknown")
    df["speed_limit"] = df["speed_limit"].where(df["speed_limit"] > 0)  # -1 / 99 style codes -> missing

    dt = pd.to_datetime(df["date"] + " " + df["time"].fillna("00:00"), format="%d/%m/%Y %H:%M", errors="coerce")
    df["datetime"], df["hour"] = dt, dt.dt.hour
    df["ksi_reported"] = df["collision_severity"].isin([1, 2]).astype(int)
    adj = pd.to_numeric(df["collision_adjusted_severity_serious"], errors="coerce")
    df["ksi_adjusted"] = np.where(df["collision_severity"] == 1, 1.0, adj)
    df["fatal"] = (df["collision_severity"] == 1).astype(int)

    out = output_dir(NAME)
    write_csv(df, out / "collisions_clean.csv", log)

    rows = []
    for grouping, cols in GROUPINGS.items():
        for key, g in df.groupby(cols, dropna=False):
            n = len(g)
            ksi = g["ksi_adjusted"].sum()
            lo, hi = _wilson(ksi, n)
            key = key if isinstance(key, tuple) else (key,)
            rows.append({"grouping": grouping, "condition": " | ".join(str(k) for k in key), "collisions": n,
                         "share_of_collisions_pct": n / len(df) * 100, "ksi_adjusted_share_pct": ksi / n * 100,
                         "ksi_adjusted_ci95_low_pct": lo * 100, "ksi_adjusted_ci95_high_pct": hi * 100,
                         "ksi_reported_share_pct": g["ksi_reported"].mean() * 100, "fatal_share_pct": g["fatal"].mean() * 100,
                         "low_sample": n < 500})
    sev = pd.DataFrame(rows)
    base = {"weather": "Clear", "road": "Dry", "light": "Daylight"}
    for grouping, ref in base.items():
        m = sev["grouping"] == grouping
        ref_share = sev.loc[m & (sev["condition"] == ref), "ksi_adjusted_share_pct"].iloc[0]
        sev.loc[m, "ksi_ratio_vs_" + "baseline"] = sev.loc[m, "ksi_adjusted_share_pct"] / ref_share
    write_csv(sev, out / "severity_by_condition.csv", log)

    def table(grouping: str) -> dict:
        t = sev[sev["grouping"] == grouping].set_index("condition")
        return t[["collisions", "ksi_adjusted_share_pct", "ksi_ratio_vs_baseline"]].round(3).to_dict(orient="index") \
            if "ksi_ratio_vs_baseline" in t else t[["collisions", "ksi_adjusted_share_pct"]].round(3).to_dict(orient="index")

    report = {
        "source": "UK DfT Road Safety Open Data (STATS19), collisions 2023-2024 (Open Government Licence v3.0)",
        "rows_raw": n_raw, "duplicate_collision_index_removed": dup, "rows_clean": len(df),
        "unparseable_datetime": int(dt.isna().sum()), "missing_adjusted_severity": int(adj.isna().sum()),
        "undecoded_codes": {c: int((df[f"{c}_label"] == "Undecoded").sum()) for c in DECODE},
        "ksi_adjusted_share_overall_pct": df["ksi_adjusted"].mean() * 100,
        "weather": table("weather"), "road": table("road"), "light": table("light"),
        "assumptions": [
            "ksi_adjusted = 1 for fatal collisions, else DfT's collision_adjusted_severity_serious.",
            "Weather/road/light to CARA category mapping is a prototype interpretation (see module docstring).",
            "Severity given a collision, not a crash rate: no exposure data.",
            "Groups with fewer than 500 collisions are flagged low_sample.",
        ],
    }
    write_report(NAME, report, log)
    return report


if __name__ == "__main__":
    run()

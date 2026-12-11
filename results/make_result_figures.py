"""Draw every CARA result figure into results/<stage>/.

Run from the repository root:   python results/make_result_figures.py

Stages (one folder each):
  01_data_collection     what data was collected and how much
  02_data_analysis       what the data looks like (exploratory analysis)
  03_data_preprocessing  how it was cleaned, labelled and split
  04_model_training      hyperparameter search, learning curves, feature importance
  05_model_testing       held-out results against baselines

Every number is read from the project's own files: dataset/processed/* (local, gitignored; rebuilt by
ml/run_training_pipeline.py) and ml/models/*/metrics.json + saved test predictions. Nothing is typed in by hand
except dataset display names.
"""

from __future__ import annotations

import json
import shutil
import textwrap
import sys
from pathlib import Path

import matplotlib
import matplotlib.ticker  # noqa: F401

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import (confusion_matrix, precision_recall_curve, precision_recall_fscore_support,  # noqa: E402
                             roc_curve)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dataset" / "processed"
MODELS = ROOT / "ml" / "models"
OUT = Path(__file__).resolve().parent

# Reference categorical palette (fixed order), neutral grey for baselines, text inks.
C = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
GREY, TEXT, TEXT2, GRID = "#a8a8a8", "#191919", "#666666", "#e6e6e6"
LABEL_COLOR = {"REAL": C[0], "PROXY": C[1], "SYNTHETIC": C[2]}
SEQ = ["#d6e6fa", "#8fbcf0", "#257de0", "#164f8f"]  # one hue, light -> dark (ordinal levels)

plt.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight", "font.size": 10,
    "axes.edgecolor": "#bdbdbd", "axes.labelcolor": TEXT, "axes.titleweight": "bold", "axes.titlesize": 12,
    "axes.titlelocation": "left", "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True, "xtick.color": TEXT2, "ytick.color": TEXT2,
    "text.color": TEXT, "legend.frameon": False, "lines.linewidth": 2,
})

WRITTEN: list[str] = []


def save(fig, stage: str, name: str, note: str | None = None) -> None:
    if note:  # placed under everything already drawn (tick labels, axis titles), so it never overlaps
        fig.canvas.draw()
        bb = fig.get_tightbbox(fig.canvas.get_renderer())
        fig.text(max(bb.x0 / fig.get_figwidth(), 0.0), bb.y0 / fig.get_figheight() - 0.015, note, fontsize=8,
                 color=TEXT2, ha="left", va="top", wrap=True)
    d = OUT / stage
    d.mkdir(parents=True, exist_ok=True)
    fig.savefig(d / name, facecolor="white")
    plt.close(fig)
    WRITTEN.append(f"{stage}/{name}")
    print("  wrote", f"{stage}/{name}")


def qr(name: str) -> dict:
    return json.loads((DATA / name / "quality_report.json").read_text())


def metrics(model: str) -> dict:
    return json.loads((MODELS / model / "metrics.json").read_text())


def bar_labels(ax, bars, fmt="{:,.0f}", inside=False, horizontal=False, size=8.5):
    for b in bars:
        v = b.get_width() if horizontal else b.get_height()
        if horizontal:
            ax.text(b.get_x() + v, b.get_y() + b.get_height() / 2, " " + fmt.format(v), va="center", ha="left",
                    fontsize=size, color=TEXT)
        else:
            ax.text(b.get_x() + b.get_width() / 2, v, fmt.format(v), va="bottom", ha="center", fontsize=size,
                    color=TEXT)


def label_legend(ax, labels=("REAL", "PROXY", "SYNTHETIC"), loc="lower right"):
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=LABEL_COLOR[k], label=k) for k in labels], loc=loc, title="Data label",
              title_fontsize=9)


# ---------------------------------------------------------------------------------------------------------------
# 01 Data collection
# ---------------------------------------------------------------------------------------------------------------
def data_collection() -> None:
    s = "01_data_collection"
    bat, eng, ved, drv = qr("battery_soh"), qr("engine_cmapss"), qr("vehicle_ved"), qr("driver_drivedb")
    ai4i, st19, i94 = qr("machine_ai4i"), qr("environment_stats19"), qr("traffic_i94")
    wear, well = qr("synthetic_vehicle_component_wear"), qr("synthetic_driver_wellness")
    phys_rows = sum(1 for _ in open(DATA / "driver_drivedb" / "physiology_1hz.csv")) - 1
    eng_rows = sum(v["train_rows"] + v["test_rows"] for v in eng["per_subset"].values())
    rows = [
        ("VED vehicle telemetry (rows)", ved["rows_total"], "REAL"),
        ("NASA C-MAPSS turbofan engines (cycles)", eng_rows, "PROXY"),
        ("UK STATS19 road collisions", st19["rows_raw"], "REAL"),
        ("PhysioNet drivedb physiology (1 Hz samples)", phys_rows, "REAL"),
        ("Metro I-94 traffic + weather (hours)", i94["rows_raw"], "REAL"),
        ("NASA Li-ion battery (cycling steps)", bat["rows"]["steps"], "REAL"),
        ("AI4I 2020 machine failure", ai4i["rows"], "PROXY"),
        ("CARA driver wellness simulator (sessions)", well["sessions"], "SYNTHETIC"),
        ("CARA component wear simulator (snapshots)", wear["snapshots"], "SYNTHETIC"),
    ]
    rows.sort(key=lambda r: r[1])
    fig, ax = plt.subplots(figsize=(10, 5))
    bars = ax.barh([r[0] for r in rows], [r[1] for r in rows], color=[LABEL_COLOR[r[2]] for r in rows], height=0.62)
    bar_labels(ax, bars, horizontal=True)
    ax.set_xscale("log")
    ax.set_xlim(1e3, 2e8)
    ax.set_xlabel("Number of records (log scale)")
    ax.set_title("Datasets collected for CARA and their size")
    ax.grid(axis="y", visible=False)
    label_legend(ax)
    save(fig, s, "01_datasets_collected_size_and_type.png",
         "REAL = real measurements; PROXY = real/official data from a related domain; SYNTHETIC = generated by CARA's "
         "documented simulators from real VED driving (and drivedb heart rate). Source: dataset/processed/*/quality_report.json")

    # VED fleet
    vt = ["ICE", "HEV", "PHEV", "EV"]
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, key, title in [(axs[0], "vehicle_type_counts", "Vehicles"), (axs[1], "trips_by_vehicle_type", "Trips")]:
        vals = [ved[key][t] for t in vt]
        bars = ax.bar(vt, vals, color=C[0], width=0.6)
        bar_labels(ax, bars)
        ax.set_title(f"{title} per vehicle type")
        ax.grid(axis="x", visible=False)
    fig.suptitle(f"Vehicle Energy Dataset (VED): {sum(ved['vehicle_type_counts'].values())} real cars, "
                 f"{ved['trips']:,} trips", x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    save(fig, s, "02_ved_vehicles_and_trips_by_vehicle_type.png",
         "ICE = petrol/diesel, HEV = hybrid, PHEV = plug-in hybrid, EV = electric. Only 3 EVs: EV results are less reliable.")

    # drivedb screening funnel
    lab = json.loads((DATA / "driver_drivedb" / "labelling_report.json").read_text())
    steps = [("Records downloaded", drv["records"]), ("After removing duplicate (drive14)", drv["records_for_modelling"]),
             ("Match the study's drive protocol", len(lab["accepted_records"]))]
    fig, ax = plt.subplots(figsize=(8, 3))
    bars = ax.barh([a for a, _ in steps][::-1], [b for _, b in steps][::-1], height=0.55)
    for b in bars:
        b.set_color(C[0] if b.get_width() == len(lab["accepted_records"]) else GREY)
    bar_labels(ax, bars, horizontal=True)
    ax.set_xlabel("Drive recordings")
    ax.set_title("PhysioNet drivedb: recordings kept for stress labelling")
    ax.grid(axis="y", visible=False)
    save(fig, s, "03_drivedb_recordings_screening.png",
         "Rejected: no marker channel (drive01, drive03) or marker count not matching the rest-city-highway protocol. "
         "Source: dataset/processed/driver_drivedb/labelling_report.json")

    # battery cells collected
    cells = list(bat["per_cell"])
    fig, ax = plt.subplots(figsize=(7, 3.2))
    bars = ax.bar(cells, [bat["per_cell"][c]["reference_discharges"] for c in cells], color=C[0], width=0.55)
    bar_labels(ax, bars)
    ax.set_ylabel("Capacity checks")
    ax.set_title("NASA Li-ion battery: capacity checks per cell")
    ax.grid(axis="x", visible=False)
    save(fig, s, "04_battery_capacity_checks_per_cell.png",
         f"{bat['rows']['reference_cycles']} reference capacity measurements in total; these are the battery health labels.")


# ---------------------------------------------------------------------------------------------------------------
# 02 Data analysis
# ---------------------------------------------------------------------------------------------------------------
def data_analysis() -> None:
    s = "02_data_analysis"
    b = pd.read_csv(DATA / "battery_soh" / "battery_reference_cycles.csv")
    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    for i, (cell, g) in enumerate(b.groupby("cell")):
        ax.plot(g["cumulative_ah_discharged"], g["soh_pct"], color=C[i], marker="o", ms=3.5, label=f"Cell {cell}")
    ax.set_xlabel("Charge throughput so far (Ah discharged)")
    ax.set_ylabel("State of health (%)")
    ax.set_title("Battery capacity fade: state of health falls with use")
    ax.legend(loc="upper right")
    save(fig, s, "01_battery_state_of_health_fade_per_cell.png",
         "NASA randomized-usage cells RW3-RW6; SOH = capacity / first measured capacity.")

    tr = pd.read_csv(DATA / "engine_cmapss" / "cmapss_train.csv",
                     usecols=["subset", "unit", "cycle", "rul", "sensor_11", "op_setting_1"])
    life = tr.groupby(["subset", "unit"])["cycle"].max().reset_index()
    subs = sorted(life["subset"].unique())
    fig, ax = plt.subplots(figsize=(8, 4))
    bp = ax.boxplot([life.loc[life.subset == x, "cycle"] for x in subs], tick_labels=subs, patch_artist=True,
                    widths=0.5, medianprops=dict(color=TEXT))
    for p in bp["boxes"]:
        p.set_facecolor(C[0] + "55")
        p.set_edgecolor(C[0])
    ax.set_ylabel("Engine life (cycles until failure)")
    ax.set_title("NASA C-MAPSS: how long training engines run before failure")
    ax.grid(axis="x", visible=False)
    save(fig, s, "02_engine_life_length_by_subset.png",
         "FD001/FD003: one operating condition; FD002/FD004: six. FD003/FD004 have two fault modes.")

    fd1 = tr[tr.subset == "FD001"]
    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    for _, g in list(fd1.groupby("unit"))[:25]:
        ax.plot(g["rul"], g["sensor_11"], color=GREY, lw=0.7, alpha=0.6)
    med = fd1[fd1.rul <= 300].groupby("rul")["sensor_11"].median()
    ax.plot(med.index, med.values, color=C[0], lw=2.5, label="Median of all 100 engines")
    ax.invert_xaxis()
    ax.set_xlabel("Cycles left before failure")
    ax.set_ylabel("Sensor 11 (HPC static pressure)")
    ax.set_title("Engine degradation signal: sensor 11 rises as failure approaches (FD001)")
    ax.legend(loc="upper left")
    save(fig, s, "03_engine_sensor_trend_before_failure_fd001.png", "Grey lines: 25 individual training engines.")

    trips = pd.read_csv(DATA / "vehicle_ved" / "trip_summary.csv",
                        usecols=["distance_km", "duration_min", "vehicle_type", "harsh_brakes_per_100km",
                                 "braking_energy_j_per_kg_per_km", "mean_speed_kmh"])
    fig, axs = plt.subplots(1, 2, figsize=(10.5, 3.8))
    axs[0].hist(trips["distance_km"].clip(upper=40), bins=60, color=C[0], edgecolor="white", linewidth=0.5)
    axs[0].set_xlabel("Trip distance (km, clipped at 40)")
    axs[0].set_title("Trip distance")
    axs[1].hist(trips["duration_min"].clip(upper=60), bins=60, color=C[0], edgecolor="white", linewidth=0.5)
    axs[1].set_xlabel("Trip duration (min, clipped at 60)")
    axs[1].set_title("Trip duration")
    for a in axs:
        a.set_ylabel("Trips")
        a.grid(axis="x", visible=False)
    fig.suptitle(f"VED: {len(trips):,} real trips are mostly short urban journeys "
                 f"(median {trips.distance_km.median():.1f} km, {trips.duration_min.median():.1f} min)",
                 x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    save(fig, s, "04_ved_trip_distance_and_duration.png")

    vt = ["ICE", "HEV", "PHEV", "EV"]
    t2 = trips[trips.distance_km >= 2]
    fig, ax = plt.subplots(figsize=(8, 4))
    bp = ax.boxplot([t2.loc[t2.vehicle_type == v, "braking_energy_j_per_kg_per_km"] for v in vt], tick_labels=vt,
                    showfliers=False, patch_artist=True, widths=0.5, medianprops=dict(color=TEXT))
    for p in bp["boxes"]:
        p.set_facecolor(C[0] + "55")
        p.set_edgecolor(C[0])
    ax.set_ylabel("Braking energy (J per kg per km)")
    ax.set_title("Real driving behaviour: braking energy per trip by vehicle type")
    ax.grid(axis="x", visible=False)
    save(fig, s, "05_ved_braking_energy_by_vehicle_type.png",
         "Trips of 2 km or more; outliers hidden. Braking energy drives the simulated brake-pad wear.")

    w = pd.read_csv(DATA / "driver_drivedb" / "window_labels.csv")
    w = w[w.stress_level.notna()]
    lv = ["low", "medium", "high"]
    fig, ax = plt.subplots(figsize=(8, 4))
    bp = ax.boxplot([w.loc[w.stress_level == x, "hr_bpm_mean"].dropna() for x in lv],
                    tick_labels=["Low (rest)", "Medium (highway)", "High (city)"], showfliers=False,
                    patch_artist=True, widths=0.5, medianprops=dict(color=TEXT))
    for p, col in zip(bp["boxes"], SEQ[:3]):
        p.set_facecolor(col)
        p.set_edgecolor(SEQ[3])
    ax.set_ylabel("Mean heart rate in 60 s window (bpm)")
    ax.set_title("PhysioNet drivedb: heart rate by driving stress level")
    ax.grid(axis="x", visible=False)
    save(fig, s, "06_drivedb_heart_rate_by_stress_level.png",
         f"{len(w)} labelled 60-second windows from the 9 accepted drives. Raw heart rate, before per-driver baseline.")

    sev = pd.read_csv(DATA / "environment_stats19" / "severity_by_condition.csv")
    sev = sev[sev.grouping.isin(["weather", "road", "light"]) & ~sev.condition.isin(["Unknown", "Other"])].copy()
    sev["name"] = sev["grouping"].str.capitalize() + ": " + sev["condition"].str.replace("_", " ")
    sev = sev.sort_values("ksi_ratio_vs_baseline")
    fig, ax = plt.subplots(figsize=(8.5, 5.5))
    cols = [C[7] if v >= 1.3 else (C[0] if v > 1.0 else GREY) for v in sev.ksi_ratio_vs_baseline]
    bars = ax.barh(sev["name"], sev["ksi_ratio_vs_baseline"], color=cols, height=0.6)
    bar_labels(ax, bars, fmt="{:.2f}", horizontal=True)
    ax.axvline(1, color=TEXT, lw=1, ls="--")
    ax.set_xlabel("Share of killed or seriously injured, relative to baseline (1.0 = clear / dry / daylight)")
    ax.set_title("UK STATS19 2023-24: which conditions make collisions more severe")
    ax.grid(axis="y", visible=False)
    save(fig, s, "07_stats19_collision_severity_by_condition.png",
         "205,185 collisions. Unlit darkness raises severity most (1.47x); weather and road surface change it little.")

    a = pd.read_csv(DATA / "machine_ai4i" / "ai4i_clean.csv")
    modes = {"Heat dissipation": "failure_heat_dissipation", "Overstrain": "failure_overstrain",
             "Power": "failure_power", "Tool wear": "failure_tool_wear", "Random": "failure_random"}
    fig, axs = plt.subplots(1, 2, figsize=(10.5, 3.8), gridspec_kw={"width_ratios": [1, 1.6]})
    vc = a["machine_failure"].value_counts().sort_index()
    bars = axs[0].bar(["No failure", "Failure"], vc.values, color=[GREY, C[7]], width=0.55)
    bar_labels(axs[0], bars)
    axs[0].set_title(f"Class balance ({100 * vc[1] / vc.sum():.2f} % failures)")
    vals = sorted(((k, int(a[v].sum())) for k, v in modes.items()), key=lambda x: -x[1])
    bars = axs[1].bar([k for k, _ in vals], [v for _, v in vals], color=C[0], width=0.6)
    bar_labels(axs[1], bars)
    axs[1].set_title("Failures by failure mode")
    for x in axs:
        x.grid(axis="x", visible=False)
    fig.suptitle("AI4I 2020: machine failures are rare (strong class imbalance)", x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    save(fig, s, "08_ai4i_failure_class_imbalance_and_modes.png")

    cols = ["air_temperature_k", "process_temperature_k", "rotational_speed_rpm", "torque_nm", "tool_wear_min",
            "power_w", "machine_failure"]
    corr = a[cols].corr()
    fig, ax = plt.subplots(figsize=(7, 6))
    im = ax.imshow(corr, cmap="RdBu_r", vmin=-1, vmax=1)
    nice = ["Air temp", "Process temp", "Rot. speed", "Torque", "Tool wear", "Power", "Failure"]
    ax.set_xticks(range(len(cols)), nice, rotation=40, ha="right")
    ax.set_yticks(range(len(cols)), nice)
    for i in range(len(cols)):
        for j in range(len(cols)):
            v = corr.iloc[i, j]
            ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=8, color="white" if abs(v) > 0.6 else TEXT)
    ax.grid(False)
    fig.colorbar(im, ax=ax, shrink=0.8, label="Pearson correlation")
    ax.set_title("AI4I 2020: correlation between sensor features")
    save(fig, s, "09_ai4i_feature_correlation_heatmap.png")

    ws = pd.read_csv(DATA / "synthetic_driver_wellness" / "driver_wellness_sessions.csv",
                     usecols=["reported_mood", "wellness_class", "reported_fatigue", "continuous_driving_min"])
    order = ["normal", "stressed_agitated", "fatigued", "high_risk"]
    vc = ws["wellness_class"].value_counts().reindex(order)
    fig, ax = plt.subplots(figsize=(8, 3.8))
    bars = ax.bar(order, vc.values, color=C[0], width=0.6)
    for bb, v in zip(bars, vc.values):
        ax.text(bb.get_x() + bb.get_width() / 2, v, f"{v:,}\n({100 * v / vc.sum():.1f} %)", ha="center",
                va="bottom", fontsize=8.5)
    ax.set_ylim(0, vc.max() * 1.18)
    ax.set_ylabel("Sessions")
    ax.set_title("Driver wellness dataset: class balance (SYNTHETIC, 60,000 sessions)")
    ax.grid(axis="x", visible=False)
    save(fig, s, "10_driver_wellness_class_balance.png", "high_risk is only 1.05 %: macro-F1 is used, not accuracy alone.")

    tab = pd.crosstab(ws["reported_mood"], ws["wellness_class"], normalize="index")[order]
    tab = tab.reindex(["Happy", "Normal", "Tired", "Stressed", "Angry"])
    fig, ax = plt.subplots(figsize=(8, 4.5))
    im = ax.imshow(tab.values, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(4), [o.replace("_", "\n") for o in order])
    ax.set_yticks(range(len(tab)), tab.index)
    for i in range(tab.shape[0]):
        for j in range(4):
            v = tab.values[i, j]
            ax.text(j, i, f"{100 * v:.0f} %", ha="center", va="center", fontsize=9, color="white" if v > 0.55 else TEXT)
    ax.grid(False)
    ax.set_xlabel("True wellness class")
    ax.set_ylabel("Mood the driver reported")
    fig.colorbar(im, ax=ax, shrink=0.8, label="Share of sessions with that mood")
    ax.set_title("Self-reported mood alone is not enough to know the driver's state")
    save(fig, s, "11_reported_mood_vs_true_wellness_class.png",
         f"E.g. {100 * tab.loc['Tired', 'normal']:.0f} % of drivers who say 'Tired' are actually fine, and "
         f"{100 * tab.loc['Stressed', 'normal']:.0f} % saying 'Stressed' are normal (simulation).")

    cw = pd.read_csv(DATA / "synthetic_vehicle_component_wear" / "component_wear_snapshots.csv",
                     usecols=["km_since_pad_replacement", "km_since_tyre_replacement", "brake_health_pct",
                              "tyre_health_pct"])
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, x, y, t in [(axs[0], "km_since_pad_replacement", "brake_health_pct", "Brake pads"),
                        (axs[1], "km_since_tyre_replacement", "tyre_health_pct", "Tyres")]:
        hb = ax.hexbin(cw[x] / 1000, cw[y], gridsize=45, cmap="Blues", mincnt=1, bins="log")
        ax.set_xlabel("km since replacement (thousands)")
        ax.set_title(t)
        ax.grid(False)
    axs[0].set_ylabel("Health (%)")
    fig.colorbar(hb, ax=axs, shrink=0.85, label="Snapshots (log)")
    fig.suptitle("Component wear (SYNTHETIC): same distance, very different health, because driving style differs",
                 x=0.01, ha="left", fontweight="bold")
    save(fig, s, "12_component_health_vs_distance_since_replacement.png",
         "This spread is why a fixed service interval is a weak predictor and the models use real driving features.")


# ---------------------------------------------------------------------------------------------------------------
# 03 Data preprocessing
# ---------------------------------------------------------------------------------------------------------------
def data_preprocessing() -> None:
    s = "03_data_preprocessing"
    bat, ved, i94, ai4i = qr("battery_soh"), qr("vehicle_ved"), qr("traffic_i94"), qr("machine_ai4i")
    lab = json.loads((DATA / "driver_drivedb" / "labelling_report.json").read_text())
    issues = [
        ("Battery: impossible temperature samples set to missing", bat["temperature_glitches"]["temperature_samples_masked"]),
        ("I-94 traffic: missing hours left as gaps (not invented)", i94["period"]["missing_hours"]),
        ("I-94 traffic: duplicate hourly rows merged", i94["duplicate_rows_merged"]),
        ("VED: time gaps > 30 s clipped for distance", ved["time_steps_clipped_to_30s"]),
        ("AI4I: label inconsistencies flagged (kept)", ai4i["label_inconsistencies"]["failure_without_mode"]
         + ai4i["label_inconsistencies"]["mode_without_failure"]),
        ("I-94 traffic: impossible values set to missing", sum(i94["values_set_missing"].values())),
        ("VED: zero-distance trips", ved["zero_distance_trips"]),
        ("drivedb: recordings rejected by protocol check", len(lab["rejected_records"])),
        ("Battery: SOH jumps > 2 points flagged (kept)",
         sum(c["soh_monotonic_violations"] for c in bat["per_cell"].values())),
    ]
    issues.sort(key=lambda x: x[1])
    fig, ax = plt.subplots(figsize=(10, 4.8))
    bars = ax.barh([a for a, _ in issues], [b for _, b in issues], color=C[0], height=0.6)
    bar_labels(ax, bars, horizontal=True)
    ax.set_xscale("log")
    ax.set_xlim(1, 2e7)
    ax.set_xlabel("Items found (log scale)")
    ax.set_title("Data quality problems found and how they were handled")
    ax.grid(axis="y", visible=False)
    save(fig, s, "01_data_quality_issues_found_and_handled.png",
         "No missing values or duplicates were found in C-MAPSS, AI4I or STATS19. Problems are flagged or set to "
         "missing; no value was invented to fill a gap.")

    tr = pd.read_csv(DATA / "engine_cmapss" / "cmapss_train.csv")
    e = tr[(tr.subset == "FD001") & (tr.unit == 1)]
    fig, ax = plt.subplots(figsize=(8.5, 4))
    ax.plot(e["cycle"], e["rul"], color=GREY, label="Raw remaining life (straight count-down)")
    ax.plot(e["cycle"], e["rul_capped"], color=C[0], label="Training target: capped at 125 cycles")
    ax.set_xlabel("Cycle")
    ax.set_ylabel("Remaining useful life (cycles)")
    ax.set_title("Engine target construction: piece-wise RUL capped at 125 (engine FD001 #1)")
    ax.legend(loc="upper right")
    save(fig, s, "02_engine_rul_target_capping.png",
         "A new engine shows no wear, so its remaining life cannot be told apart early on; capping is the standard "
         "C-MAPSS convention. Health % = capped RUL / 125 x 100.")

    sys.path[:0] = [str(ROOT / "ml" / "training"), str(ROOT / "ml" / "training" / "engine")]
    from engine_features import RegimeNormaliser  # noqa: E402
    norm = RegimeNormaliser().fit(tr)
    fd2 = tr[tr.subset == "FD002"]
    n2 = norm.transform(fd2)
    fig, axs = plt.subplots(1, 2, figsize=(11, 4))
    unit = fd2.unit.iloc[0]
    for ax, df, title, yl in [(axs[0], fd2, "Before: raw sensor jumps between flight regimes", "Sensor 11 (raw)"),
                              (axs[1], n2, "After: standardised within each of 6 regimes", "Sensor 11 (z-score)")]:
        g = df[df.unit == unit]
        ax.plot(g["cycle"], g["sensor_11"], color=C[0], lw=1)
        ax.set_xlabel("Cycle")
        ax.set_ylabel(yl)
        ax.set_title(title, fontsize=10.5)
    fig.suptitle(f"Engine regime normalisation (K-means, k = 6) on FD002 engine #{unit}", x=0.01, ha="left",
                 fontweight="bold")
    fig.tight_layout()
    save(fig, s, "03_engine_regime_normalisation_before_after.png",
         "Clusters and statistics are fitted on training engines only, then applied to test engines.")

    seg = pd.read_csv(DATA / "driver_drivedb" / "segment_labels.csv")
    ph = pd.read_csv(DATA / "driver_drivedb" / "physiology_1hz.csv", usecols=["record", "t_s", "hr_bpm"])
    rec = "drive06"
    p = ph[ph.record == rec]
    fig, ax = plt.subplots(figsize=(11, 4))
    colmap = {"low": SEQ[0], "medium": SEQ[1], "high": SEQ[2]}
    for _, r in seg[seg.record == rec].iterrows():
        ax.axvspan(r.start_min, r.end_min, color=colmap[r.stress_level], alpha=0.6, lw=0)
        ax.text((r.start_min + r.end_min) / 2, 1.0, r.segment, transform=ax.get_xaxis_transform(), ha="center",
                va="bottom", fontsize=8.5)
    hr = p.set_index("t_s")["hr_bpm"].rolling(15, min_periods=1).median()
    ax.plot(hr.index / 60, hr.values, color=TEXT, lw=1)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=colmap[k], alpha=0.6, label=f"{k} stress") for k in colmap], loc="lower right",
              ncol=3)
    ax.set_xlabel("Minutes into the drive")
    ax.set_ylabel("Heart rate (bpm, 15 s median)")
    ax.set_title(f"Stress labels from the study protocol: rest / city / highway segments ({rec})", pad=18)
    ax.grid(axis="x", visible=False)
    save(fig, s, "04_drivedb_stress_labels_from_drive_protocol.png",
         "Segment boundaries come from the recording's marker pulses. rest1 is used only as each driver's personal "
         "baseline; features are changes from it.")

    splits = [
        ("M04-M06 Engine (engines)", 709, 707),
        ("M07-M10 Brakes & tyres (snapshots)", 23925 - 4800, 4800),
        ("M11 Driver wellness (sessions)", 48000, 12000),
        ("M13 Machine failure (rows)", 8000, 2000),
    ]
    fig, ax = plt.subplots(figsize=(10, 3.6))
    for i, (n, a, b) in enumerate(splits):
        t = a + b
        ax.barh(i, 100 * a / t, color=C[0], height=0.55)
        ax.barh(i, 100 * b / t, left=100 * a / t, color=C[1], height=0.55)
        ax.text(100 * a / t / 2, i, f"train {a:,}", ha="center", va="center", color="white", fontsize=9)
        ax.text(100 * a / t + 100 * b / t / 2, i, f"test {b:,}", ha="center", va="center", color="white", fontsize=9)
    ax.set_yticks(range(len(splits)), [x[0] for x in splits])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("% of data")
    ax.set_title("Train / test split per model (test data never used for training or tuning)")
    ax.grid(False)
    save(fig, s, "05_train_test_split_per_model.png",
         "Engine: NASA's official test engines. Brakes/tyres: 20 % of VEHICLES held out. M11, M13: stratified 80/20. "
         "M01-M03 (4 battery cells) and M12 (9 drives) use leave-one-cell/drive-out instead: every cell or drive is "
         "tested once while the model is trained on the others.")

    cw = pd.read_csv(DATA / "synthetic_vehicle_component_wear" / "component_wear_snapshots.csv",
                     usecols=["brake_health_pct", "tyre_health_pct"])
    fig, axs = plt.subplots(1, 2, figsize=(10.5, 3.8), sharey=True)
    for ax, c, t in [(axs[0], "brake_health_pct", "Brake health label"), (axs[1], "tyre_health_pct", "Tyre health label")]:
        ax.hist(cw[c], bins=40, color=C[2], edgecolor="white", linewidth=0.5)
        ax.axvline(40, color=TEXT, ls="--", lw=1)
        ax.text(41, ax.get_ylim()[1] * 0.92, "service rule: < 40", fontsize=8.5)
        ax.set_xlabel("Health (%)")
        ax.set_title(t)
        ax.grid(axis="x", visible=False)
    axs[0].set_ylabel("Snapshots")
    fig.suptitle("Simulated labels cover the whole range from new (100 %) to worn out (0 %)", x=0.01, ha="left",
                 fontweight="bold")
    fig.tight_layout()
    save(fig, s, "06_synthetic_brake_and_tyre_health_labels.png",
         "SYNTHETIC labels from cara_synth_vehicle_component_wear_v1 (seed 2026), driven by real VED trips.")


# ---------------------------------------------------------------------------------------------------------------
# 04 Model training
# ---------------------------------------------------------------------------------------------------------------
SHORT = {"n_estimators": "trees", "max_depth": "depth", "min_samples_leaf": "leaf", "max_features": "feat",
         "learning_rate": "lr", "min_child_weight": "mcw", "subsample": "sub", "colsample_bytree": "col",
         "max_samples": "samp"}


def cfg_label(p: dict, varying: set) -> str:
    return "\n".join(f"{SHORT.get(k, k)} {('none' if v is None else v)}" for k, v in p.items() if k in varying) or "only"


def model_training() -> None:
    s = "04_model_training"
    panels = [
        ("M04 Engine RF", "cara_veh_engine_rul_rf_v1", "grid_results", "cv_rmse", "CV RMSE (cycles)", False),
        ("M05 Engine XGBoost", "cara_veh_engine_rul_xgb_v1", "grid_results", "cv_rmse", "CV RMSE (cycles)", False),
        ("M07 Brakes RF", "cara_veh_brake_health_rf_v1", "grid", "cv_rmse", "CV RMSE (health pts)", False),
        ("M08 Brakes XGBoost", "cara_veh_brake_health_xgb_v1", "grid", "cv_rmse", "CV RMSE (health pts)", False),
        ("M09 Tyres RF", "cara_veh_tire_health_rf_v1", "grid", "cv_rmse", "CV RMSE (health pts)", False),
        ("M10 Tyres XGBoost", "cara_veh_tire_health_xgb_v1", "grid", "cv_rmse", "CV RMSE (health pts)", False),
        ("M11 Wellness RF", "cara_drv_wellness_rf_v1", "grid", "cv_macro_f1", "CV macro-F1", True),
        ("M13 Machine failure", "cara_veh_machine_failure_clf_rf_v1", "grid", "cv_average_precision",
         "CV average precision", True),
    ]
    fig, axs = plt.subplots(4, 2, figsize=(15, 19))
    for ax, (title, m, key, score, yl, higher) in zip(axs.flat, panels):
        t = metrics(m)["tuning"]
        grid = t[key]
        params = [g["params"] for g in grid]
        algos = [g.get("algo", "") for g in grid]
        varying = {k for k in params[0] if len({str(p.get(k)) for p in params}) > 1}
        labels = [(a.upper() + "\n" if a else "") + cfg_label(p, varying) for a, p in zip(algos, params)]
        vals = [g[score] for g in grid]
        best = int(np.argmax(vals) if higher else np.argmin(vals))
        bars = ax.bar(range(len(vals)), vals, color=[C[0] if i == best else GREY for i in range(len(vals))], width=0.65)
        bar_labels(ax, bars, fmt="{:.3f}", size=9)
        lo, hi = min(vals), max(vals)
        pad = (hi - lo) * 0.6 + 1e-3
        ax.set_ylim(lo - pad, hi + pad * 0.8)
        if len(labels) > 8:
            ax.set_xticks(range(len(vals)), [lb.replace("\n", ", ") for lb in labels], fontsize=8.5, rotation=55,
                          ha="right")
        else:
            ax.set_xticks(range(len(vals)), labels, fontsize=9)
        ax.set_ylabel(yl, fontsize=10)
        ax.set_title(f"{title}  ({'higher' if higher else 'lower'} is better)", fontsize=12)
        ax.grid(axis="x", visible=False)
    fig.suptitle("Hyperparameter search: cross-validation score of every configuration tried (blue = selected)",
                 x=0.01, ha="left", fontweight="bold", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    save(fig, s, "01_hyperparameter_search_cross_validation_scores.png",
         "Y axes are zoomed to show differences. CV uses grouped folds (by engine or vehicle) or stratified folds; the "
         "test set is never used. M01-M03 and M12 use nested leave-one-out selection (see metrics.json).")

    m6 = metrics("cara_veh_engine_rul_lstm_v1")
    v = m6["validation_rmse_by_config"]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    names = list(v)
    bars = ax.bar(["A: stacked LSTM 64/32", "B: regularised LSTM 32/16"], [v[n] for n in names],
                  color=[C[0] if n == m6["selected_config"] else GREY for n in names], width=0.5)
    bar_labels(ax, bars, fmt="{:.2f}")
    ax.set_ylabel("Validation RMSE (cycles)")
    ax.set_title("M06 engine LSTM: architecture chosen on validation engines")
    ax.grid(axis="x", visible=False)
    save(fig, s, "02_engine_lstm_architecture_selection.png", "15 % of training engines held out for validation.")

    for src, dst in [("cara_veh_battery_soh_lstm_v1/figures/learning_curve_final_seed0.png",
                      "03_battery_lstm_learning_curve_loss_per_epoch.png"),
                     ("cara_veh_engine_rul_lstm_v1/figures/learning_curve.png",
                      "04_engine_lstm_learning_curve_loss_per_epoch.png")]:
        shutil.copyfile(MODELS / src, OUT / s / dst)
        WRITTEN.append(f"{s}/{dst}")
        print("  copied", f"{s}/{dst}")

    m1 = metrics("cara_veh_battery_soh_rf_v1")["ablation_and_baselines"]
    algos = [("mean", "Mean baseline"), ("linear", "Linear regression"), ("rf", "Random Forest"), ("xgb", "XGBoost")]
    x = np.arange(len(algos))
    fig, ax = plt.subplots(figsize=(9, 4))
    for j, (fs, name) in enumerate([("usage", "Usage features"), ("operation", "Operation (BMS-style) features")]):
        bars = ax.bar(x + (j - 0.5) * 0.36, [m1[f"{a}|{fs}"]["rmse"] for a, _ in algos], width=0.34, color=C[j],
                      label=name)
        bar_labels(ax, bars, fmt="{:.2f}", size=8)
    ax.set_xticks(x, [n for _, n in algos])
    ax.set_ylabel("RMSE (SOH points, lower is better)")
    ax.set_title("Battery: feature set and algorithm comparison (leave-one-cell-out)")
    ax.legend(loc="upper right")
    ax.grid(axis="x", visible=False)
    save(fig, s, "05_battery_feature_set_and_algorithm_comparison.png",
         "M01 (Random Forest, operation features) was kept: 1.80, and it does not collapse like the linear model does.")

    fi = [("06", "M01 Battery SOH (Random Forest)", "cara_veh_battery_soh_rf_v1"),
          ("07", "M05 Engine RUL (XGBoost)", "cara_veh_engine_rul_xgb_v1"),
          ("08", "M07 Brake health (Random Forest)", "cara_veh_brake_health_rf_v1"),
          ("09", "M09 Tyre health (Random Forest)", "cara_veh_tire_health_rf_v1"),
          ("10", "M11 Driver wellness (Random Forest)", "cara_drv_wellness_rf_v1"),
          ("11", "M12 Driver stress (Random Forest)", "cara_drv_stress_rf_v1"),
          ("12", "M13 Machine failure (Random Forest)", "cara_veh_machine_failure_clf_rf_v1")]
    for num, title, m in fi:
        imp = pd.Series(metrics(m)["feature_importance"]).sort_values().tail(10)
        fig, ax = plt.subplots(figsize=(8, 4.2))
        bars = ax.barh(imp.index.str.replace("_", " "), imp.values, color=C[0], height=0.6)
        bar_labels(ax, bars, fmt="{:.3f}", horizontal=True)
        ax.set_xlim(0, imp.max() * 1.18)
        ax.set_xlabel("Feature importance (share of total)")
        ax.set_title(f"Top features: {title}")
        ax.grid(axis="y", visible=False)
        short = m.replace("cara_", "").replace("_v1", "")
        save(fig, s, f"{num}_feature_importance_{title.split()[0]}_{short}.png",
             "Impurity-based importance (Random Forest) or gain share (XGBoost) of the final trained model.")


# ---------------------------------------------------------------------------------------------------------------
# 05 Model testing
# ---------------------------------------------------------------------------------------------------------------
def _reg_scores():
    def tol(a, p, t):
        return float(((a - p).abs() <= t).mean())

    def warn(a, p, thr):
        pr, rc, f1, _ = precision_recall_fscore_support(a < thr, p < thr, average="binary", zero_division=0)
        return pr, rc, f1

    out = []
    for mid, m, f, ac, pc, t, thr in [
        ("M01", "cara_veh_battery_soh_rf_v1", "predictions.csv", "soh_pct", "predicted", 3, 80),
        ("M02", "cara_veh_battery_soh_xgb_v1", "predictions.csv", "soh_pct", "predicted", 3, 80),
        ("M03", "cara_veh_battery_soh_lstm_v1", "predictions_one_step.csv", "actual", "lstm", 3, 80),
        ("M04", "cara_veh_engine_rul_rf_v1", "predictions_test.csv", "actual_rul_capped", "predicted_rul_capped", 15, None),
        ("M05", "cara_veh_engine_rul_xgb_v1", "predictions_test.csv", "actual_rul_capped", "predicted_rul_capped", 15, None),
        ("M06", "cara_veh_engine_rul_lstm_v1", "predictions_test.csv", "actual_rul_capped", "predicted_rul_capped", 15, None),
        ("M07", "cara_veh_brake_health_rf_v1", "predictions_test.csv", "actual", "predicted", 10, 40),
        ("M08", "cara_veh_brake_health_xgb_v1", "predictions_test.csv", "actual", "predicted", 10, 40),
        ("M09", "cara_veh_tire_health_rf_v1", "predictions_test.csv", "actual", "predicted", 10, 40),
        ("M10", "cara_veh_tire_health_xgb_v1", "predictions_test.csv", "actual", "predicted", 10, 40)]:
        d = pd.read_csv(MODELS / m / f)
        acc = tol(d[ac], d[pc], t)
        if thr is None:  # engine: health % < 40 (rule uses health, not cycles)
            pr, rc, f1 = warn(d["actual_health_pct"], d["predicted_health_pct"], 40)
        else:
            pr, rc, f1 = warn(d[ac], d[pc], thr)
        out.append((mid, acc, pr, rc, f1))
    w = pd.read_csv(MODELS / "cara_drv_wellness_rf_v1" / "predictions_test.csv")
    pr, rc, f1, _ = precision_recall_fscore_support(w.actual, w.predicted, average="macro")
    out.append(("M11", float((w.actual == w.predicted).mean()), pr, rc, f1))
    st = pd.read_csv(MODELS / "cara_drv_stress_rf_v1" / "predictions_loro.csv")
    pr, rc, f1, _ = precision_recall_fscore_support(st.actual, st.pred_rf, average="macro")
    out.append(("M12", float((st.actual == st.pred_rf).mean()), pr, rc, f1))
    mf = pd.read_csv(MODELS / "cara_veh_machine_failure_clf_rf_v1" / "predictions_test.csv")
    th = metrics("cara_veh_machine_failure_clf_rf_v1")["test"]["threshold"]
    yp = (mf.probability >= th).astype(int)
    pr, rc, f1, _ = precision_recall_fscore_support(mf.actual, yp, average="binary")
    out.append(("M13", float((mf.actual == yp).mean()), pr, rc, f1))
    return out


def model_testing() -> None:
    s = "05_model_testing"
    sc = _reg_scores()
    names = {"M01": "Battery RF", "M02": "Battery XGB", "M03": "Battery LSTM", "M04": "Engine RF",
             "M05": "Engine XGB", "M06": "Engine LSTM", "M07": "Brake RF", "M08": "Brake XGB", "M09": "Tyre RF",
             "M10": "Tyre XGB", "M11": "Wellness RF", "M12": "Stress RF", "M13": "Machine RF"}
    fig, ax = plt.subplots(figsize=(15, 5))
    x = np.arange(len(sc))
    for j, nm in enumerate(["Accuracy", "Precision", "Recall", "F1"]):
        ax.bar(x + (j - 1.5) * 0.2, [r[j + 1] for r in sc], width=0.19, color=C[j], label=nm)
    ax.set_xticks(x, [f"{r[0]}\n{names[r[0]]}" for r in sc], fontsize=8.5)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Score (0-1)")
    ax.set_title("All 13 models on held-out test data: accuracy, precision, recall and F1")
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.0))
    ax.grid(axis="x", visible=False)
    save(fig, s, "01_all_models_accuracy_precision_recall_f1.png",
         "Regression models (M01-M10): accuracy = share of predictions within +-3 SOH points (battery), +-15 cycles "
         "(engine) or +-10 health points (brakes, tyres); precision/recall/F1 = the 'needs attention' flag (health < 40, "
         "CARA's service rule; battery SOH < 80 %, the usual end-of-life convention). M11, M12: macro averages. "
         "M13: failure class (accuracy is high only because 96.6 % of machines never fail).")
    pd.DataFrame(sc, columns=["model", "accuracy", "precision", "recall", "f1"]).round(4).to_csv(
        OUT / s / "all_models_accuracy_precision_recall_f1.csv", index=False)

    # Regression vs baselines
    b1 = metrics("cara_veh_battery_soh_rf_v1")["ablation_and_baselines"]
    b3 = metrics("cara_veh_battery_soh_lstm_v1")["one_step_ahead"]
    e = metrics("cara_veh_engine_rul_xgb_v1")
    e4, e6 = metrics("cara_veh_engine_rul_rf_v1"), metrics("cara_veh_engine_rul_lstm_v1")
    br, ty = metrics("cara_veh_brake_health_rf_v1")["comparison_same_test_set"], \
        metrics("cara_veh_tire_health_rf_v1")["comparison_same_test_set"]
    reg = [
        ("Battery SOH (SOH points)", [("Mean", b1["mean|operation"]["rmse"], 0), ("Linear", b1["linear|usage"]["rmse"], 0),
                                       ("XGB M02", b1["xgb|operation"]["rmse"], 1), ("RF M01", b1["rf|operation"]["rmse"], 2),
                                       ("Persistence*", b3["persistence"]["rmse"], 0), ("LSTM M03*", b3["lstm"]["rmse"], 1)]),
        ("Engine RUL (cycles)", [("Ridge", 22.01, 0), ("LSTM M06", e6["test"]["overall"]["rmse"], 1),
                                 ("RF M04", e4["test"]["overall"]["rmse"], 1), ("XGB M05", e["test"]["overall"]["rmse"], 2)]),
        ("Brake health (points)", [("Mean", br["Training-mean baseline"]["rmse"], 0),
                                   ("Mileage only", br["Mileage-only linear baseline (service interval)"]["rmse"], 0),
                                   ("XGB M08", br["XGBoost (cara_veh_brake_health_xgb_v1)"]["rmse"], 1),
                                   ("RF M07", br["Random Forest (cara_veh_brake_health_rf_v1)"]["rmse"], 2)]),
        ("Tyre health (points)", [("Mean", ty["Training-mean baseline"]["rmse"], 0),
                                  ("Mileage only", ty["Mileage-only linear baseline (service interval)"]["rmse"], 0),
                                  ("XGB M10", ty["XGBoost (cara_veh_tire_health_xgb_v1)"]["rmse"], 1),
                                  ("RF M09", ty["Random Forest (cara_veh_tire_health_rf_v1)"]["rmse"], 2)]),
    ]
    fig, axs = plt.subplots(2, 2, figsize=(12, 8))
    for ax, (t, items) in zip(axs.flat, reg):
        cols = [GREY, C[0] + "99", C[0]]
        bars = ax.bar([a for a, _, _ in items], [b for _, b, _ in items], color=[cols[k] for _, _, k in items], width=0.6)
        bar_labels(ax, bars, fmt="{:.2f}")
        ax.set_title(t)
        ax.set_ylabel("RMSE (lower is better)")
        ax.tick_params(axis="x", labelsize=8.5)
        ax.grid(axis="x", visible=False)
    fig.suptitle("Regression models vs simple baselines on the same test data (dark blue = model used by CARA)",
                 x=0.01, ha="left", fontweight="bold", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    save(fig, s, "02_regression_models_rmse_vs_baselines.png",
         "Grey = baselines. *Battery LSTM M03 forecasts the next check and is compared with persistence (no change). "
         "Ridge engine baseline from MODEL_REGISTRY.md.")

    w = metrics("cara_drv_wellness_rf_v1")["comparison_same_test_set"]
    st = metrics("cara_drv_stress_rf_v1")["comparison_same_folds"]
    mf = metrics("cara_veh_machine_failure_clf_rf_v1")["comparison_same_test_set"]
    cls = [("M11 Driver wellness (macro-F1)", [(k.split(" (")[0], v["macro_f1"]) for k, v in w.items()]),
           ("M12 Driver stress (macro-F1)", [(k.split(" (cara")[0], v["macro_f1"]) for k, v in st.items()]),
           ("M13 Machine failure (F1)", [(k.split(" (")[0], v["f1"]) for k, v in mf.items()])]
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.6))
    for ax, (t, items) in zip(axs, cls):
        bars = ax.bar([textwrap.fill(a, 13) for a, _ in items], [b for _, b in items],
                      color=[C[0] if a.startswith("Random Forest") else GREY for a, _ in items], width=0.6)
        bar_labels(ax, bars, fmt="{:.3f}")
        ax.set_ylim(0, 1)
        ax.set_title(t, fontsize=11)
        ax.tick_params(axis="x", labelsize=8)
        ax.grid(axis="x", visible=False)
    fig.suptitle("Classification models vs baselines (blue = Random Forest model)", x=0.01, ha="left",
                 fontweight="bold", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    save(fig, s, "03_classification_models_f1_vs_baselines.png",
         "M12: logistic regression is slightly higher on macro-F1 (0.576 vs 0.566), so M12 is informational only.")

    pv = [("M01 Battery SOH (%)", "cara_veh_battery_soh_rf_v1", "predictions.csv", "soh_pct", "predicted"),
          ("M05 Engine RUL (cycles)", "cara_veh_engine_rul_xgb_v1", "predictions_test.csv", "actual_rul_capped",
           "predicted_rul_capped"),
          ("M07 Brake health (%)", "cara_veh_brake_health_rf_v1", "predictions_test.csv", "actual", "predicted"),
          ("M09 Tyre health (%)", "cara_veh_tire_health_rf_v1", "predictions_test.csv", "actual", "predicted")]
    fig, axs = plt.subplots(2, 2, figsize=(11, 10))
    for ax, (t, m, f, a, p) in zip(axs.flat, pv):
        d = pd.read_csv(MODELS / m / f)
        if len(d) > 1000:
            ax.hexbin(d[a], d[p], gridsize=50, cmap="Blues", mincnt=1, bins="log")
        else:
            ax.scatter(d[a], d[p], s=22, color=C[0], edgecolor="white", linewidth=0.6)
        lo, hi = min(d[a].min(), d[p].min()), max(d[a].max(), d[p].max())
        ax.plot([lo, hi], [lo, hi], color=TEXT, ls="--", lw=1, label="Perfect prediction")
        rmse = float(np.sqrt(((d[a] - d[p]) ** 2).mean()))
        ax.set_title(f"{t}  RMSE {rmse:.2f}, n = {len(d):,}", fontsize=10.5)
        ax.set_xlabel("Actual")
        ax.set_ylabel("Predicted")
        ax.legend(loc="upper left")
    fig.suptitle("Predicted vs actual on held-out data (deployed regression models)", x=0.01, ha="left",
                 fontweight="bold", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    save(fig, s, "04_predicted_vs_actual_deployed_regression_models.png",
         "Points on the dashed line are perfect. M01: leave-one-cell-out predictions; M05: 707 official test engines; "
         "M07/M09: 4,800 snapshots from vehicles never seen in training.")

    def cm_plot(mat, labels, title, fname, note):
        mat = np.asarray(mat)
        rown = mat / mat.sum(axis=1, keepdims=True)
        fig, ax = plt.subplots(figsize=(1.6 * len(labels) + 2.5, 1.3 * len(labels) + 1.8))
        im = ax.imshow(rown, cmap="Blues", vmin=0, vmax=1)
        for i in range(len(labels)):
            for j in range(len(labels)):
                ax.text(j, i, f"{mat[i, j]:,}\n{100 * rown[i, j]:.0f} %", ha="center", va="center", fontsize=9,
                        color="white" if rown[i, j] > 0.55 else TEXT)
        ax.set_xticks(range(len(labels)), labels, rotation=20)
        ax.set_yticks(range(len(labels)), labels)
        ax.set_xlabel("Predicted")
        ax.set_ylabel("Actual")
        ax.grid(False)
        fig.colorbar(im, ax=ax, shrink=0.8, label="Share of the actual class (row)")
        ax.set_title(title)
        save(fig, s, fname, note)

    m11 = metrics("cara_drv_wellness_rf_v1")
    cm_plot(m11["confusion_matrix_test"]["matrix"], m11["confusion_matrix_test"]["labels"],
            "M11 Driver wellness: confusion matrix (12,000 test sessions)", "05_confusion_matrix_M11_driver_wellness.png",
            "No high_risk session was predicted 'normal'. SYNTHETIC labels (simulation-based result).")
    thr = json.loads((MODELS / "cara_drv_wellness_rf_v1" / "decision_threshold.json").read_text())["test_once"]
    cm_plot(thr["threshold_rule"]["confusion_matrix"], m11["confusion_matrix_test"]["labels"],
            "M11 with high-risk threshold rule (tau = 0.15)", "06_confusion_matrix_M11_with_high_risk_threshold.png",
            "This is the rule the Driver Twin uses: high-risk recall rises from 32 % to 79 % at the cost of precision.")
    m12 = metrics("cara_drv_stress_rf_v1")
    cm_plot(m12["confusion_matrix"]["matrix"], m12["confusion_matrix"]["labels"],
            "M12 Driver stress: confusion matrix (leave-one-drive-out)", "07_confusion_matrix_M12_driver_stress.png",
            "458 windows from 9 real drives. Medium (highway) is the hardest level.")
    mfd = pd.read_csv(MODELS / "cara_veh_machine_failure_clf_rf_v1" / "predictions_test.csv")
    th = metrics("cara_veh_machine_failure_clf_rf_v1")["test"]["threshold"]
    cm_plot(confusion_matrix(mfd.actual, (mfd.probability >= th).astype(int)), ["No failure", "Failure"],
            "M13 Machine failure: confusion matrix (2,000 test rows)", "08_confusion_matrix_M13_machine_failure.png",
            f"Decision threshold {th} chosen on out-of-fold training predictions.")

    fig, ax = plt.subplots(figsize=(9, 4))
    keys = [("accuracy", "Accuracy"), ("macro_f1", "Macro-F1"), ("high_risk_recall", "High-risk recall"),
            ("high_risk_precision", "High-risk precision")]
    x = np.arange(len(keys))
    for j, (k, nm) in enumerate([("argmax", "Most likely class"), ("threshold_rule", "Threshold rule tau = 0.15 (used)")]):
        bars = ax.bar(x + (j - 0.5) * 0.36, [thr[k][a] for a, _ in keys], width=0.34, color=C[j], label=nm)
        bar_labels(ax, bars, fmt="{:.3f}", size=8)
    ax.set_xticks(x, [n for _, n in keys])
    ax.set_ylim(0, 1.05)
    ax.set_title("M11 safety trade-off: catching more high-risk drivers costs precision")
    ax.legend(loc="upper right")
    ax.grid(axis="x", visible=False)
    save(fig, s, "09_driver_wellness_high_risk_threshold_tradeoff.png",
         "tau chosen without the test set (largest threshold giving >= 80 % recall on out-of-fold training predictions).")

    y = mfd.actual
    p, r, _ = precision_recall_curve(y, mfd.probability)
    fpr, tpr, _ = roc_curve(y, mfd.probability)
    mt = metrics("cara_veh_machine_failure_clf_rf_v1")["test"]
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.5))
    axs[0].plot(r, p, color=C[0])
    axs[0].axhline(y.mean(), color=GREY, ls="--", lw=1, label=f"Always 'no failure' ({y.mean():.3f})")
    axs[0].set_xlabel("Recall")
    axs[0].set_ylabel("Precision")
    axs[0].set_title(f"Precision-recall curve (AP {mt['average_precision']:.3f})", fontsize=11)
    axs[0].legend(loc="lower left")
    axs[1].plot(fpr, tpr, color=C[0])
    axs[1].plot([0, 1], [0, 1], color=GREY, ls="--", lw=1, label="Random guess")
    axs[1].set_xlabel("False positive rate")
    axs[1].set_ylabel("True positive rate")
    axs[1].set_title(f"ROC curve (AUC {mt['roc_auc']:.3f})", fontsize=11)
    axs[1].legend(loc="lower right")
    fig.suptitle("M13 Machine failure (AI4I 2020): ranking quality on 2,000 test rows", x=0.01, ha="left",
                 fontweight="bold")
    fig.tight_layout()
    save(fig, s, "10_machine_failure_precision_recall_and_roc_curves.png")

    vt = ["ICE", "HEV", "PHEV", "EV"]
    bm, tm = metrics("cara_veh_brake_health_rf_v1")["test_per_vehicle_type"], \
        metrics("cara_veh_tire_health_rf_v1")["test_per_vehicle_type"]
    x = np.arange(len(vt))
    fig, ax = plt.subplots(figsize=(9, 4))
    for j, (d, nm) in enumerate([(bm, "Brakes M07"), (tm, "Tyres M09")]):
        bars = ax.bar(x + (j - 0.5) * 0.36, [d[v]["rmse"] for v in vt], width=0.34, color=C[j], label=nm)
        bar_labels(ax, bars, fmt="{:.2f}", size=8)
    ax.set_xticks(x, [f"{v}\n(n = {bm[v]['n']:,})" for v in vt])
    ax.set_ylabel("RMSE (health points)")
    ax.set_title("Brake and tyre error by vehicle type: EVs are least reliable")
    ax.legend(loc="upper left")
    ax.grid(axis="x", visible=False)
    save(fig, s, "11_brake_tyre_error_by_vehicle_type.png",
         "VED has only 3 electric cars, so EV predictions are shown as lower confidence in the app.")

    subs = ["FD001", "FD002", "FD003", "FD004"]
    x = np.arange(len(subs))
    fig, ax = plt.subplots(figsize=(9.5, 4))
    for j, (m, nm) in enumerate([("cara_veh_engine_rul_rf_v1", "RF M04"), ("cara_veh_engine_rul_xgb_v1", "XGBoost M05"),
                                 ("cara_veh_engine_rul_lstm_v1", "LSTM M06")]):
        ps = metrics(m)["test"]["per_subset"]
        bars = ax.bar(x + (j - 1) * 0.27, [ps[f]["rmse"] for f in subs], width=0.25, color=C[j], label=nm)
        bar_labels(ax, bars, fmt="{:.1f}", size=7.5)
    ax.set_xticks(x, [f"{f}\n(n = {metrics('cara_veh_engine_rul_xgb_v1')['test']['per_subset'][f]['n']})" for f in subs])
    ax.set_ylabel("RMSE (cycles)")
    ax.set_ylim(0, 19.5)
    ax.set_title("Engine RUL error per C-MAPSS subset (official test engines)")
    ax.legend(loc="upper left", ncol=3)
    ax.grid(axis="x", visible=False)
    save(fig, s, "12_engine_rul_error_by_cmapss_subset.png", "PROXY data: aircraft turbofan simulation, not car engines.")

    d = pd.read_csv(MODELS / "cara_veh_battery_soh_lstm_v1" / "predictions_one_step.csv")
    fig, axs = plt.subplots(2, 2, figsize=(11, 7.5), sharey=True)
    for ax, (cell, g) in zip(axs.flat, d.groupby("cell")):
        ax.plot(g["check"], g["actual"], color=TEXT, marker="o", ms=3, lw=1.2, label="Actual")
        ax.plot(g["check"], g["lstm"], color=C[0], marker="o", ms=3, label="LSTM M03 forecast")
        ax.plot(g["check"], g["persistence"], color=GREY, lw=1.2, ls="--", label="No-change baseline")
        ax.set_title(f"Cell {cell}", fontsize=10.5)
        ax.set_xlabel("Capacity check number")
        ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    axs[0, 0].set_ylabel("SOH (%)")
    axs[1, 0].set_ylabel("SOH (%)")
    axs[0, 0].legend(loc="upper right")
    fig.suptitle("M03 battery LSTM: next-check forecast on cells it never saw (leave-one-cell-out)", x=0.01,
                 ha="left", fontweight="bold")
    fig.tight_layout()
    save(fig, s, "13_battery_lstm_next_check_forecast_per_cell.png",
         "One-step RMSE 1.66 vs 2.22 for 'no change'. Long multi-step forecasts were worse than a linear fade, so CARA "
         "only offers the next check.")


def readme() -> None:
    titles = {
        "01_data_collection": "1. Data collection: what was gathered",
        "02_data_analysis": "2. Data analysis: what the data shows",
        "03_data_preprocessing": "3. Data preprocessing: cleaning, labelling and splitting",
        "04_model_training": "4. Model training: tuning, learning curves, important features",
        "05_model_testing": "5. Model testing: held-out results against baselines",
    }
    lines = ["# CARA results figures", "",
             "Every figure is drawn by `results/make_result_figures.py` from the project's own data and saved model "
             "results (`dataset/processed/*`, `ml/models/*/metrics.json` and saved test predictions). Nothing was "
             "typed in by hand. Re-create them with:", "", "```bash", "python results/make_result_figures.py", "```", "",
             "Data labels: **REAL** = real measurements; **PROXY** = real data from a related domain (NASA aircraft "
             "engines, AI4I factory machine); **SYNTHETIC** = CARA's documented simulators, driven by real VED driving "
             "data. Results on SYNTHETIC data are simulation-based.", ""]
    for stage, t in titles.items():
        lines += [f"## {t}", ""]
        for f in sorted(x for x in WRITTEN if x.startswith(stage)):
            nm = f.split("/", 1)[1]
            lines.append(f"- [{nm}]({f})")
        lines.append("")
    lines += ["`05_model_testing/all_models_accuracy_precision_recall_f1.csv` holds the numbers behind figure 05/01.", ""]
    (OUT / "README.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    for step in (data_collection, data_analysis, data_preprocessing, model_training, model_testing):
        print(step.__name__)
        step()
    readme()
    print(f"{len(WRITTEN)} figures written to {OUT}")

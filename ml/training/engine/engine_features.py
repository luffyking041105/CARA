"""Feature pipeline for the engine RUL models (NASA C-MAPSS, PROXY for engine degradation).

Steps (all statistics are fitted on the TRAINING engines only, then applied to test engines):
1. Operating regime: K-means (k = 6) on the three operational settings. FD002 / FD004 fly six regimes; FD001 / FD003
   sit in one of them. Sensor readings depend strongly on the regime, so each sensor is standardised per regime.
2. Sensors: the 14 informative sensors used throughout the C-MAPSS literature (1, 5, 6, 10, 16, 18, 19 are constant or
   near-constant within regimes and are dropped).
3. Tree-model features at each cycle, over the trailing window of up to WINDOW cycles:
   last value, window mean and least-squares slope for every sensor, plus the cycle number and fault-mode count.
4. Sequence-model input: the trailing WINDOW cycles of standardised sensors (edge-padded for short histories).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans

from common_training import SEED, processed

SENSORS = [f"sensor_{i}" for i in (2, 3, 4, 7, 8, 9, 11, 12, 13, 14, 15, 17, 20, 21)]
OPS = ["op_setting_1", "op_setting_2", "op_setting_3"]
WINDOW = 30
FAULT_MODES = {"FD001": 1, "FD002": 1, "FD003": 2, "FD004": 2}
TARGET = "rul_capped"


class RegimeNormaliser:
    def fit(self, train: pd.DataFrame) -> "RegimeNormaliser":
        self.km = KMeans(n_clusters=6, n_init=10, random_state=SEED).fit(train[OPS].round(2))
        reg = self.km.predict(train[OPS].round(2))
        g = train[SENSORS].groupby(reg)
        self.mean, self.std = g.mean(), g.std().replace(0, 1.0)
        return self

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        reg = self.km.predict(df[OPS].round(2))
        df["regime"] = reg
        df[SENSORS] = (df[SENSORS].to_numpy() - self.mean.loc[reg].to_numpy()) / self.std.loc[reg].to_numpy()
        df["fault_modes"] = df["subset"].map(FAULT_MODES)
        return df


def load() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, RegimeNormaliser]:
    train = pd.read_csv(processed("engine_cmapss", "cmapss_train.csv"))
    test = pd.read_csv(processed("engine_cmapss", "cmapss_test.csv"))
    norm = RegimeNormaliser().fit(train)
    train, test = norm.transform(train), norm.transform(test)
    for d in (train, test):
        d["engine_id"] = d["subset"] + "_" + d["unit"].astype(str).str.zfill(3)
    test_last_idx = test.groupby("engine_id")["cycle"].idxmax()
    return train, test, test.loc[test_last_idx].reset_index(drop=True), norm


def _rolling_slope(x: pd.Series, w: int) -> pd.Series:
    """Least-squares slope over a trailing window (min 2 points), computed with rolling sums."""
    t = pd.Series(np.arange(len(x)), index=x.index, dtype=float)
    n = x.rolling(w, min_periods=2).count()
    st, sx = t.rolling(w, min_periods=2).sum(), x.rolling(w, min_periods=2).sum()
    stt, stx = (t * t).rolling(w, min_periods=2).sum(), (t * x).rolling(w, min_periods=2).sum()
    den = n * stt - st * st
    return ((n * stx - st * sx) / den.replace(0, np.nan)).fillna(0.0)


def tree_features(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    df = df.sort_values(["engine_id", "cycle"]).reset_index(drop=True)
    g = df.groupby("engine_id", sort=False)
    feats = {"cycle": df["cycle"], "fault_modes": df["fault_modes"]}
    for s in SENSORS:
        feats[f"{s}_last"] = df[s]
        feats[f"{s}_mean{WINDOW}"] = g[s].transform(lambda x: x.rolling(WINDOW, min_periods=1).mean())
        feats[f"{s}_slope{WINDOW}"] = g[s].transform(lambda x: _rolling_slope(x, WINDOW))
    X = pd.DataFrame(feats)
    return pd.concat([df[["engine_id", "subset", "unit", "cycle"]].rename(columns={"cycle": "_cycle"}), X,
                      df[["rul", TARGET]]], axis=1), list(feats)


def sequences(df: pd.DataFrame, last_only: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Trailing windows of standardised sensors + scaled cycle. Returns X, y (rul_capped), engine ids."""
    cols = SENSORS
    X, y, ids = [], [], []
    for eid, g in df.sort_values(["engine_id", "cycle"]).groupby("engine_id", sort=False):
        a = g[cols].to_numpy(np.float32)
        cyc = (g["cycle"].to_numpy(np.float32) / 400.0)[:, None]
        a = np.hstack([a, cyc])
        if len(a) < WINDOW:
            a = np.vstack([np.repeat(a[:1], WINDOW - len(a), axis=0), a])
        target = g[TARGET].to_numpy(np.float32)
        target = np.concatenate([np.full(max(0, WINDOW - len(g)), target[0]), target])
        ends = [len(a)] if last_only else range(WINDOW, len(a) + 1)
        for e in ends:
            X.append(a[e - WINDOW:e])
            y.append(target[e - 1])
            ids.append(eid)
    return np.stack(X), np.array(y, np.float32), np.array(ids)

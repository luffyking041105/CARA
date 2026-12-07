"""Minimal reader for PhysioNet WFDB records stored in format 16 (as used by drivedb).

Implemented with numpy only, to avoid adding the ``wfdb`` package as a dependency for this one dataset. Supports:
  - format 16 (16-bit little-endian two's complement), the only format in drivedb;
  - multi-frequency records (``16x32`` = 32 samples of that signal per frame);
  - gain with optional baseline and units: ``1000``, ``1/bpm``, ``1.0001/bpm``, ``200(10)/mV``;
  - per-signal checksum verification (sum of samples mod 65536, as signed 16-bit).
Anything else raises NotImplementedError instead of returning wrong numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

_GAIN = re.compile(r"^(?P<gain>[0-9.eE+-]+)(?:\((?P<base>-?\d+)\))?(?:/(?P<units>.+))?$")


@dataclass
class Signal:
    name: str
    samples_per_frame: int
    gain: float
    baseline: int
    units: str
    initial_value: int
    checksum: int
    fs: float  # sampling frequency of this signal (frame rate x samples per frame)
    physical: np.ndarray | None = None
    checksum_ok: bool | None = None


@dataclass
class Record:
    name: str
    frame_rate: float
    n_frames: int
    signals: list[Signal]

    @property
    def duration_s(self) -> float:
        return self.n_frames / self.frame_rate

    def get(self, name: str) -> Signal | None:
        return next((s for s in self.signals if s.name.lower() == name.lower()), None)


def read_record(header_path: Path) -> Record:
    lines = [ln.strip() for ln in header_path.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    rec_name, nsig, fs, nframes = lines[0].split()[:4]
    frame_rate, n_frames, nsig = float(fs), int(nframes), int(nsig)
    signals, dat_file = [], None
    for ln in lines[1:1 + nsig]:
        parts = ln.split()
        dat_file = dat_file or parts[0]
        if parts[0] != dat_file:
            raise NotImplementedError("signals spread over several .dat files")
        fmt, _, spf = parts[1].partition("x")
        if fmt != "16":
            raise NotImplementedError(f"WFDB format {fmt} not supported")
        m = _GAIN.match(parts[2])
        if not m:
            raise ValueError(f"cannot parse gain field {parts[2]!r}")
        adc_zero = int(parts[4])
        gain = float(m["gain"]) or 200.0  # WFDB: gain 0 means 'uncalibrated', default 200
        signals.append(Signal(name=" ".join(parts[8:]), samples_per_frame=int(spf or 1), gain=gain,
                              baseline=int(m["base"]) if m["base"] is not None else adc_zero,
                              units=m["units"] or "", initial_value=int(parts[5]), checksum=int(parts[6]),
                              fs=frame_rate * int(spf or 1)))
    raw = np.fromfile(header_path.with_name(dat_file), dtype="<i2")
    width = sum(s.samples_per_frame for s in signals)
    if raw.size != n_frames * width:
        raise ValueError(f"{rec_name}: data size {raw.size} != {n_frames} frames x {width} samples")
    frames = raw.reshape(n_frames, width)
    col = 0
    for s in signals:
        digital = frames[:, col:col + s.samples_per_frame].reshape(-1)
        col += s.samples_per_frame
        s.checksum_ok = int(np.int16(np.uint16(int(digital.astype(np.int64).sum()) % 65536))) == s.checksum
        s.physical = (digital.astype(np.float64) - s.baseline) / s.gain
    return Record(rec_name, frame_rate, n_frames, signals)

"""Fitur window ENVIRASENSE (SPEC §4.2).

Satu-satunya kode fitur: dipakai pipeline training, bridge live, dan simulasi.
Hanya numpy + stdlib. Ubah WINDOW_S / HOP_S hanya bersama retrain model.
"""
from __future__ import annotations

import math
import os
from collections import deque
from typing import Iterable

import numpy as np

WINDOW_S = 15  # panjang window (detik)
HOP_S = 3  # jarak antar prediksi (detik)
# Cap secs_since_motion (detik). 30 s dipilih lewat feature selection A/B/C
# (ml/feature_selection.py, ml/reports/evaluation.md): transisi NYAMAN->BOROS cepat.
# Harus sama dengan meta.json "since_motion_cap"; ml/train.py menolak export bila beda.
# Bridge & dashboard memakai WindowFeaturizer() tanpa argumen -> nilai ini.
SINCE_MOTION_CAP = 30.0
# Fisik: active-LOW (0 = ada objek). Set env ENVIRA_IR_ACTIVE_LOW=0 hanya saat memakai Wokwi.
IR_ACTIVE_LOW = os.environ.get("ENVIRA_IR_ACTIVE_LOW", "1").strip() != "0"
LDR_DARK_MIN_RAW = 2048  # DO modul LDR dibaca analogRead: 0 = terang, 4095 = gelap
MIN_FILL = 0.5  # window butuh >= 50% sampel nominal (1 Hz) agar fitur di-emit

# Toleransi jitter timestamp PC (sampel 1 Hz tidak persis 1.000 s)
_JITTER = 0.5

FEATURE_NAMES: tuple[str, ...] = (
    "t_mean",
    "h_mean",
    "t_slope",
    "h_slope",
    "heat_index",
    "ldr_dark_ratio",
    "pir_ratio",
    "pir_edges",
    "secs_since_motion",
    "ir_ratio",
    "ir_edges",
)


# ---------------------------------------------------------------- normalisasi
def _to_float(x) -> float:
    """Konversi nilai (str/None/angka) ke float; gagal -> NaN."""
    if x is None:
        return math.nan
    try:
        return float(x)
    except (TypeError, ValueError):
        return math.nan


def _to_bit(x) -> int:
    """Nilai digital 0/1 (str/angka). Tidak valid -> 0."""
    v = _to_float(x)
    if math.isnan(v):
        return 0
    return 1 if v >= 0.5 else 0


def ldr_dark(raw) -> int:
    """Normalisasi DO LDR (analogRead 0/4095) -> 1 gelap, 0 terang."""
    v = _to_float(raw)
    if math.isnan(v):
        return 0
    return 1 if v >= LDR_DARK_MIN_RAW else 0


def ir_obj(raw) -> int:
    """Normalisasi output IR obstacle -> 1 ada objek, 0 tidak ada."""
    level = _to_bit(raw)
    return 1 - level if IR_ACTIVE_LOW else level


def heat_index(t_c: float, h: float) -> float:
    """Heat index (°C) dari suhu (°C) dan RH (%).

    >= 26.7 °C (80 °F): regresi Rothfusz NOAA + penyesuaian RH rendah/tinggi.
    < 26.7 °C: rumus sederhana Steadman (NOAA).
    """
    t_c = _to_float(t_c)
    h = _to_float(h)
    if math.isnan(t_c) or math.isnan(h):
        return math.nan
    t = t_c * 9.0 / 5.0 + 32.0
    if t_c < 26.7:
        hi = 0.5 * (t + 61.0 + (t - 68.0) * 1.2 + h * 0.094)
    else:
        hi = (
            -42.379
            + 2.04901523 * t
            + 10.14333127 * h
            - 0.22475541 * t * h
            - 0.00683783 * t * t
            - 0.05481717 * h * h
            + 0.00122874 * t * t * h
            + 0.00085282 * t * h * h
            - 0.00000199 * t * t * h * h
        )
        if h < 13.0 and 80.0 <= t <= 112.0:
            hi -= ((13.0 - h) / 4.0) * math.sqrt((17.0 - abs(t - 95.0)) / 17.0)
        elif h > 85.0 and 80.0 <= t <= 87.0:
            hi += ((h - 85.0) / 10.0) * ((87.0 - t) / 5.0)
    return (hi - 32.0) * 5.0 / 9.0


# ---------------------------------------------------------------- statistik
def _nanmean(x: np.ndarray) -> float:
    m = ~np.isnan(x)
    return float(x[m].mean()) if m.any() else math.nan


def _slope_per_min(ts: np.ndarray, y: np.ndarray) -> float:
    """Kemiringan regresi linear y terhadap waktu, satuan /menit. NaN di-skip."""
    m = ~np.isnan(y)
    if not m.any():
        return math.nan
    x = (ts[m] - ts[m][0]) / 60.0
    yy = y[m]
    if x.size < 2:
        return 0.0
    xc = x - x.mean()
    denom = float((xc * xc).sum())
    if denom == 0.0:
        return 0.0
    return float((xc * (yy - yy.mean())).sum() / denom)


def _rising_edges(bits: np.ndarray) -> int:
    if bits.size < 2:
        return 0
    return int(np.sum((bits[1:] == 1) & (bits[:-1] == 0)))


def _all_edges(bits: np.ndarray) -> int:
    if bits.size < 2:
        return 0
    return int(np.sum(bits[1:] != bits[:-1]))


def compute_window(rows: list[tuple], secs_since_motion: float) -> dict:
    """Hitung fitur dari list (ts, t, h, ldr_dark, pir, ir_obj) yang urut waktu."""
    arr = np.asarray(rows, dtype=float)
    ts, t, h = arr[:, 0], arr[:, 1], arr[:, 2]
    ldr, pir, ir = arr[:, 3], arr[:, 4].astype(int), arr[:, 5].astype(int)
    t_mean = _nanmean(t)
    h_mean = _nanmean(h)
    return {
        "t_mean": t_mean,
        "h_mean": h_mean,
        "t_slope": _slope_per_min(ts, t),
        "h_slope": _slope_per_min(ts, h),
        "heat_index": heat_index(t_mean, h_mean),
        "ldr_dark_ratio": float(ldr.mean()),
        "pir_ratio": float(pir.mean()),
        "pir_edges": float(_rising_edges(pir)),
        "secs_since_motion": float(secs_since_motion),
        "ir_ratio": float(ir.mean()),
        "ir_edges": float(_all_edges(ir)),
    }


# ---------------------------------------------------------------- featurizer
class WindowFeaturizer:
    """Featurizer stateful untuk stream sampel 1 Hz.

    push(sample) mengembalikan dict fitur tiap HOP_S detik setelah window
    WINDOW_S penuh, selain itu None. Waktu berbasis sample["ts"] (detik).
    Dict keluaran = FEATURE_NAMES + ts_start, ts_end, n_samples.
    """

    def __init__(self, window_s: float = WINDOW_S, hop_s: float = HOP_S,
                 since_motion_cap: float | None = None):
        self.window_s = float(window_s)
        self.hop_s = float(hop_s)
        # None = pakai konstanta modul SINCE_MOTION_CAP (dibaca saat konstruksi)
        self.since_motion_cap = float(SINCE_MOTION_CAP if since_motion_cap is None else since_motion_cap)
        self.reset()

    def reset(self) -> None:
        """Reset state (pakai saat ganti sesi / file)."""
        self._buf: deque[tuple] = deque()
        self._first_ts: float | None = None
        self._last_ts: float | None = None
        self._last_emit: float | None = None
        self._last_motion: float | None = None

    def push(self, sample: dict) -> dict | None:
        ts = _to_float(sample.get("ts"))
        if math.isnan(ts):
            return None
        # timestamp mundur = sesi baru
        if self._last_ts is not None and ts < self._last_ts:
            self.reset()
        self._last_ts = ts
        if self._first_ts is None:
            self._first_ts = ts

        pir = _to_bit(sample.get("pir"))
        if pir:
            self._last_motion = ts
        row = (
            ts,
            _to_float(sample.get("t")),
            _to_float(sample.get("h")),
            ldr_dark(sample.get("ldr_raw")),
            pir,
            ir_obj(sample.get("ir_raw")),
        )
        self._buf.append(row)

        # window = sampel dengan ts dalam (ts - W + 0.5, ts]
        lower = ts - self.window_s + _JITTER
        while self._buf and self._buf[0][0] <= lower:
            self._buf.popleft()

        if ts - self._first_ts < self.window_s - 1 - _JITTER:
            return None  # window pertama belum penuh
        if self._last_emit is not None and ts - self._last_emit < self.hop_s - _JITTER:
            return None
        if len(self._buf) < max(2, int(self.window_s * MIN_FILL)):
            return None  # terlalu banyak sampel hilang

        self._last_emit = ts
        cap = self.since_motion_cap
        if self._last_motion is None:
            since = cap
        else:
            since = min(cap, max(0.0, ts - self._last_motion))
        feat = compute_window(list(self._buf), since)
        feat["ts_start"] = self._buf[0][0]
        feat["ts_end"] = ts
        feat["n_samples"] = len(self._buf)
        return feat


def featurize_samples(samples: Iterable[dict], window_s: float = WINDOW_S,
                      hop_s: float = HOP_S, since_motion_cap: float | None = None) -> list[dict]:
    """Fitur untuk satu sesi (training/simulasi). Identik dengan push berurutan."""
    fz = WindowFeaturizer(window_s, hop_s, since_motion_cap)
    out = []
    for s in samples:
        f = fz.push(s)
        if f is not None:
            out.append(f)
    return out


def feature_vector(feat: dict, names: Iterable[str] = FEATURE_NAMES) -> list[float]:
    """Susun vektor fitur sesuai urutan nama."""
    return [float(feat[n]) for n in names]

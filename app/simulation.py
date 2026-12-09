"""Simulation mode: replay CSV raw real (SPEC §4.1) tanpa ESP32.

Tidak pernah membuat data acak/sintetis. Jika tidak ada CSV di data/raw/,
status = "belum ada data real" dan tidak ada sampel yang dihasilkan.
"""
from __future__ import annotations

import csv
import math
import time
from pathlib import Path
from typing import Iterable

RAW_DIR = "data/raw"
STATUS_NO_DATA = "belum ada data real"
STATUS_READY = "siap"
_GAP_BETWEEN_FILES_S = 1.0


def _f(x) -> float:
    if x is None or str(x).strip() == "":
        return math.nan
    try:
        return float(x)
    except ValueError:
        return math.nan


def _i(x, default: int = 0) -> int:
    v = _f(x)
    return default if math.isnan(v) else int(v)


def load_raw_csv(path: str | Path) -> list[dict]:
    """Baca satu CSV raw -> list baris (kolom §4.1, nilai sudah dikonversi)."""
    rows = []
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(line for line in fh if not line.startswith("#"))
        for r in reader:
            ts = _f(r.get("ts_pc"))
            if math.isnan(ts):
                continue
            rows.append({
                "ts": ts,
                "seq": _i(r.get("seq")),
                "t": _f(r.get("t")),
                "h": _f(r.get("h")),
                "ldr_raw": _i(r.get("ldr_raw")),
                "pir": _i(r.get("pir")),
                "ir_raw": _i(r.get("ir_raw"), default=1),
                "session_id": r.get("session_id") or Path(path).stem,
                "label": r.get("label") or None,  # label sesi (ground truth), bukan prediksi
            })
    rows.sort(key=lambda s: s["ts"])
    return rows


class SimulationSource:
    """Replay sampel CSV raw sebagai stream `sample` dict, loop antar file.

    Timestamp di-rebase ke jam simulasi (mulai `start_ts`) agar kontinu.
    Sampel pertama tiap file diberi `new_session=True` (featurizer perlu reset).
    """

    def __init__(self, csv_paths: Iterable[str | Path], speed: float = 1.0,
                 start_ts: float | None = None):
        self.speed = max(0.01, float(speed))
        self.files: list[Path] = sorted(Path(p) for p in csv_paths)
        self._data: list[list[dict]] = []
        self.errors: list[str] = []
        for p in self.files:
            try:
                rows = load_raw_csv(p)
            except (OSError, csv.Error, UnicodeDecodeError) as e:
                self.errors.append(f"{p.name}: {e}")
                continue
            if rows:
                self._data.append(rows)
        self.status = STATUS_READY if self._data else STATUS_NO_DATA
        self._fi = 0  # indeks file
        self._ri = 0  # indeks baris
        self._sim_ts = time.time() if start_ts is None else float(start_ts)
        self._budget = 0.0  # detik simulasi yang belum dikonsumsi
        self.loops = 0

    @classmethod
    def from_dir(cls, raw_dir: str | Path = RAW_DIR, speed: float = 1.0,
                 start_ts: float | None = None) -> "SimulationSource":
        d = Path(raw_dir)
        paths = sorted(d.glob("*.csv")) if d.is_dir() else []
        return cls(paths, speed=speed, start_ts=start_ts)

    @property
    def available(self) -> bool:
        return bool(self._data)

    @property
    def current_session(self) -> str | None:
        if not self._data:
            return None
        return self._data[self._fi][min(self._ri, len(self._data[self._fi]) - 1)]["session_id"]

    def _dt_next(self) -> float:
        """Selisih waktu asli ke sampel berikutnya (detik simulasi)."""
        rows = self._data[self._fi]
        if self._ri == 0:
            return 0.0 if (self.loops == 0 and self._fi == 0) else _GAP_BETWEEN_FILES_S
        dt = rows[self._ri]["ts"] - rows[self._ri - 1]["ts"]
        return dt if dt > 0 else 1.0

    def next_sample(self) -> dict | None:
        """Ambil sampel berikutnya (tanpa menunggu). None jika tidak ada data."""
        if not self._data:
            return None
        rows = self._data[self._fi]
        new_session = self._ri == 0
        self._sim_ts += self._dt_next()
        s = dict(rows[self._ri])
        s["ts"] = self._sim_ts
        s["new_session"] = new_session
        s["source"] = "simulation"
        self._ri += 1
        if self._ri >= len(rows):
            self._ri = 0
            self._fi += 1
            if self._fi >= len(self._data):
                self._fi = 0
                self.loops += 1
        return s

    def advance(self, wall_seconds: float, max_samples: int = 600) -> list[dict]:
        """Ambil sampel yang 'jatuh tempo' setelah wall_seconds detik nyata × speed."""
        if not self._data:
            return []
        self._budget += max(0.0, wall_seconds) * self.speed
        out = []
        while len(out) < max_samples:
            dt = self._dt_next()
            if dt > self._budget:
                break
            self._budget -= dt
            out.append(self.next_sample())
        if len(out) >= max_samples:
            self._budget = 0.0  # cegah backlog tak terbatas
        return out

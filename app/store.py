"""Penyimpanan live ENVIRASENSE (SQLite WAL, skema SPEC §7.1).

Pola pakai: satu writer (bridge.py) + banyak reader (Streamlit, LLM context).
WAL membuat reader tidak memblok writer. Satu koneksi per objek Store,
dilindungi lock agar aman dipakai lintas thread (check_same_thread=False).

Nilai NaN (DHT gagal) disimpan sebagai NULL dan dibaca kembali sebagai None.
"""
from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings(
    id INTEGER PRIMARY KEY, ts REAL, seq INT, t REAL, h REAL,
    ldr_raw INT, pir INT, ir_raw INT, source TEXT);
CREATE TABLE IF NOT EXISTS predictions(
    id INTEGER PRIMARY KEY, ts REAL, label TEXT, confidence REAL,
    proba_json TEXT, sent_label TEXT, features_json TEXT);
CREATE TABLE IF NOT EXISTS events(
    id INTEGER PRIMARY KEY, ts REAL, kind TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS idx_readings_ts ON readings(ts);
CREATE INDEX IF NOT EXISTS idx_predictions_ts ON predictions(ts);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
"""


def _num(v) -> Optional[float]:
    """float atau None (NaN/inf/None/rusak -> None)."""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _int(v) -> Optional[int]:
    f = _num(v)
    return None if f is None else int(f)


def _json(obj) -> Optional[str]:
    if obj is None:
        return None

    def clean(o):
        # NaN/inf tidak valid di JSON standar -> null
        if isinstance(o, float) and not math.isfinite(o):
            return None
        if isinstance(o, dict):
            return {str(k): clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if hasattr(o, "tolist"):  # numpy array / scalar
            try:
                return clean(o.tolist())
            except Exception:
                return str(o)
        if hasattr(o, "item"):
            try:
                return clean(o.item())
            except Exception:
                return str(o)
        return o

    return json.dumps(clean(obj), default=str)


class Store:
    def __init__(self, path, timeout: float = 5.0):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(
            self.path, timeout=timeout, check_same_thread=False, isolation_level=None
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
            self._conn.executescript(SCHEMA)

    # ---------- tulis ----------
    def _exec(self, sql: str, args: tuple) -> int:
        with self._lock:
            cur = self._conn.execute(sql, args)
            return cur.lastrowid

    def insert_reading(self, sample: dict, source: str = "live") -> int:
        """sample = dict(ts, seq, t, h, ldr_raw, pir, ir_raw)."""
        return self._exec(
            "INSERT INTO readings(ts, seq, t, h, ldr_raw, pir, ir_raw, source)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (
                _num(sample.get("ts", time.time())),
                _int(sample.get("seq")),
                _num(sample.get("t")),
                _num(sample.get("h")),
                _int(sample.get("ldr_raw")),
                _int(sample.get("pir")),
                _int(sample.get("ir_raw")),
                source,
            ),
        )

    def insert_prediction(
        self,
        ts: float,
        label: str,
        confidence: float,
        proba: Any = None,
        sent_label: Optional[str] = None,
        features: Any = None,
    ) -> int:
        return self._exec(
            "INSERT INTO predictions(ts, label, confidence, proba_json, sent_label, features_json)"
            " VALUES (?,?,?,?,?,?)",
            (_num(ts), label, _num(confidence), _json(proba), sent_label, _json(features)),
        )

    def insert_event(self, kind: str, detail: str = "", ts: Optional[float] = None) -> int:
        return self._exec(
            "INSERT INTO events(ts, kind, detail) VALUES (?,?,?)",
            (time.time() if ts is None else _num(ts), kind, detail),
        )

    # ---------- baca ----------
    def _query(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]

    def latest_reading(self) -> Optional[dict]:
        rows = self._query("SELECT * FROM readings ORDER BY ts DESC, id DESC LIMIT 1")
        return rows[0] if rows else None

    def latest_prediction(self) -> Optional[dict]:
        rows = self._query("SELECT * FROM predictions ORDER BY ts DESC, id DESC LIMIT 1")
        return rows[0] if rows else None

    def _recent(self, table: str, minutes: float, now: Optional[float]) -> list[dict]:
        since = (time.time() if now is None else now) - float(minutes) * 60.0
        return self._query(f"SELECT * FROM {table} WHERE ts >= ? ORDER BY ts, id", (since,))

    def recent_readings(self, minutes: float = 15, now: Optional[float] = None) -> list[dict]:
        return self._recent("readings", minutes, now)

    def recent_predictions(self, minutes: float = 15, now: Optional[float] = None) -> list[dict]:
        return self._recent("predictions", minutes, now)

    def recent_events(self, minutes: float = 15, now: Optional[float] = None) -> list[dict]:
        return self._recent("events", minutes, now)

    # ---------- lain-lain ----------
    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

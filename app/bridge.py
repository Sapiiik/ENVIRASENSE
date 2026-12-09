"""Bridge live ENVIRASENSE: SATU-SATUNYA pemilik port COM (SPEC §7).

Alur: ESP32 D,... -> parse -> store.insert_reading -> WindowFeaturizer.push
      -> Predictor.predict -> Smoother.update -> kirim L,... -> insert_prediction.

Logika inti ada di `BridgeCore` (tanpa I/O serial) supaya bisa dites tanpa hardware.
`run()` hanya membungkus I/O pyserial + auto-reconnect.

Pakai:
    python -m app.bridge --port COM3
    python -m app.bridge --port COM3 --db data/live/envirasense.db --model-dir ml/models
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Callable, Optional

if __package__ in (None, ""):  # dijalankan sebagai skrip: python app/bridge.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.serial_proto import (  # noqa: E402
    LABELS, Ack, Data, Hello, Status, fmt_label, fmt_mode, fmt_ping, parse_line,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PORT = "COM3"
DEFAULT_BAUD = 115200
DEFAULT_DB = "data/live/envirasense.db"
DEFAULT_MODEL_DIR = "ml/models"
BAD_LINE_LOG_INTERVAL_S = 10.0   # batasi event BAD_LINE agar DB tidak banjir
RECONNECT_DELAY_S = 2.0


# ---------------------------------------------------------------- config .env
def load_env_file(path) -> dict:
    """Parser .env sederhana (KEY=VALUE, komentar #). Tidak menimpa os.environ."""
    out: dict = {}
    p = Path(path)
    if not p.is_file():
        return out
    for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip()
        if val[:1] in ("'", '"') and val[-1:] == val[:1] and len(val) >= 2:
            val = val[1:-1]
        elif " #" in val:  # komentar inline
            val = val.split(" #", 1)[0].rstrip()
        out[key] = val
    return out


def env_get(key: str, default: str, env_file: Optional[dict] = None) -> str:
    """Prioritas: environment proses > file .env > default."""
    if os.environ.get(key):
        return os.environ[key]
    if env_file and env_file.get(key):
        return env_file[key]
    return default


# ---------------------------------------------------------------- inti
class BridgeCore:
    """Logika bridge tanpa I/O. Input baris dari ESP32, output baris untuk dikirim.

    store      : objek dengan insert_reading/insert_prediction/insert_event
    featurizer : objek dengan push(sample)->dict|None dan reset()
    predictor  : objek dengan predict(feat)->Prediction|None, atau None (model belum ada)
    smoother   : objek dengan update(pred)->str|None dan reset()
    """

    def __init__(self, store, featurizer, predictor=None, smoother=None,
                 clock: Callable[[], float] = time.time, log: Callable[[str], None] = None):
        self.store = store
        self.featurizer = featurizer
        self.predictor = predictor
        self.smoother = smoother
        self.clock = clock
        self.log = log or (lambda msg: None)
        self.cmd_seq = 0
        self.last_sent: Optional[str] = None
        self.last_conf_pct = 0
        self.last_data_seq: Optional[int] = None
        self.n_readings = 0
        self.n_predictions = 0
        self.n_bad_lines = 0
        self._last_bad_log = -math.inf
        if self.predictor is None:
            self._event("NO_MODEL", "model belum ada; ESP32 tetap NO_AI")

    # ---- util ----
    def _next_seq(self) -> int:
        self.cmd_seq += 1
        return self.cmd_seq

    def _event(self, kind: str, detail: str = "") -> None:
        self.log(f"[{kind}] {detail}")
        try:
            self.store.insert_event(kind, detail, ts=self.clock())
        except Exception as e:  # DB error tidak boleh mematikan bridge
            self.log(f"[DB_ERR] {e}")

    # ---- siklus hidup ----
    def start_lines(self) -> list[str]:
        """Baris yang dikirim saat port terbuka: ping lalu mode AI."""
        return [fmt_ping(self._next_seq()), fmt_mode(self._next_seq(), "AI")]

    def stop_lines(self) -> list[str]:
        """Saat bridge berhenti: kembalikan ESP32 ke mode LOG (aktuator OFF)."""
        return [fmt_mode(self._next_seq(), "LOG")]

    def reset_stream(self) -> None:
        """Dipanggil setelah reconnect: buang state window & smoothing lama."""
        for obj in (self.featurizer, self.smoother):
            if obj is not None and hasattr(obj, "reset"):
                obj.reset()
        self.last_sent = None
        self.last_conf_pct = 0
        self.last_data_seq = None

    # ---- proses satu baris ----
    def handle_line(self, line) -> list[str]:
        msg = parse_line(line)
        if msg is None:
            text = line.decode("ascii", "replace") if isinstance(line, (bytes, bytearray)) else str(line)
            if text.strip():
                self.n_bad_lines += 1
                now = self.clock()
                if now - self._last_bad_log >= BAD_LINE_LOG_INTERVAL_S:
                    self._last_bad_log = now
                    self._event("BAD_LINE", text.strip()[:80])
            return []
        if isinstance(msg, Data):
            return self._on_data(msg)
        if isinstance(msg, Hello):
            # ESP32 baru boot (default LOG) atau balasan P -> pastikan mode AI
            self._event("HELLO", f"proto={msg.proto_ver} fw={msg.fw_ver}")
            return [fmt_mode(self._next_seq(), "AI")]
        if isinstance(msg, Status):
            self._event(f"ESP_{msg.code}", msg.text)
            return []
        if isinstance(msg, Ack):
            return []
        return []

    def _on_data(self, d: Data) -> list[str]:
        ts = self.clock()
        if self.last_data_seq is not None and d.seq <= self.last_data_seq:
            # seq mundur = ESP32 reset; window lama tidak relevan
            self._event("ESP_RESET", f"seq {self.last_data_seq} -> {d.seq}")
            self.reset_stream()
        self.last_data_seq = d.seq

        sample = d.to_sample(ts)
        try:
            self.store.insert_reading(sample, source="live")
            self.n_readings += 1
        except Exception as e:
            self.log(f"[DB_ERR] {e}")

        feat = self.featurizer.push(sample) if self.featurizer is not None else None
        if feat is None or self.predictor is None or self.smoother is None:
            return []

        try:
            pred = self.predictor.predict(feat)
        except Exception as e:
            self._event("PREDICT_ERR", repr(e)[:200])
            pred = None
        stable = self.smoother.update(pred)

        out: list[str] = []
        if stable is not None and stable in LABELS:
            if pred is not None:
                proba = getattr(pred, "proba", None) or {}
                p = proba.get(stable) if isinstance(proba, dict) else None
                if p is None and pred.label == stable:
                    p = pred.confidence
                if p is not None:
                    self.last_conf_pct = int(round(float(p) * 100))
            if stable != self.last_sent:
                self._event("LABEL", f"{self.last_sent} -> {stable}")
            self.last_sent = stable
            # dikirim tiap hop: perubahan label sekaligus heartbeat watchdog ESP32
            out.append(fmt_label(self._next_seq(), stable, self.last_conf_pct))
        elif stable is not None:
            self._event("BAD_LABEL", f"model mengeluarkan label di luar SPEC: {stable}")

        if pred is not None:
            try:
                self.store.insert_prediction(
                    ts, pred.label, pred.confidence, getattr(pred, "proba", None),
                    self.last_sent, feat,
                )
                self.n_predictions += 1
            except Exception as e:
                self.log(f"[DB_ERR] {e}")
        return out


# ---------------------------------------------------------------- I/O serial
def _open_serial(port: str, baud: int):
    import serial  # pyserial

    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baud
    ser.timeout = 0.2
    ser.write_timeout = 1.0
    ser.open()
    return ser


def _write_lines(ser, lines: list[str], log) -> None:
    for ln in lines:
        ser.write(ln.encode("ascii"))
        log(f">> {ln.strip()}")


def run(core: BridgeCore, port: str, baud: int, verbose: bool = False) -> None:
    import serial  # pyserial

    log = core.log
    ser = None
    status_every = 10.0
    last_status = 0.0
    try:
        while True:
            if ser is None:
                try:
                    ser = _open_serial(port, baud)
                    core._event("SERIAL_OPEN", f"{port}@{baud}")
                    core.reset_stream()
                    _write_lines(ser, core.start_lines(), log)
                except (serial.SerialException, OSError) as e:
                    log(f"[SERIAL] gagal buka {port}: {e}; coba lagi {RECONNECT_DELAY_S}s")
                    ser = None
                    time.sleep(RECONNECT_DELAY_S)
                    continue
            try:
                raw = ser.readline()
                if raw:
                    if verbose:
                        log(f"<< {raw.decode('ascii', 'replace').strip()}")
                    _write_lines(ser, core.handle_line(raw), log)
            except (serial.SerialException, OSError) as e:
                core._event("SERIAL_LOST", str(e)[:200])
                try:
                    ser.close()
                except Exception:
                    pass
                ser = None
                time.sleep(RECONNECT_DELAY_S)
                continue
            now = time.time()
            if now - last_status >= status_every:
                last_status = now
                log(f"[STAT] readings={core.n_readings} preds={core.n_predictions} "
                    f"label={core.last_sent} conf={core.last_conf_pct}% bad={core.n_bad_lines}")
    except KeyboardInterrupt:
        log("[STOP] Ctrl+C")
    finally:
        if ser is not None:
            try:
                _write_lines(ser, core.stop_lines(), log)
                ser.flush()
                ser.close()
            except Exception:
                pass
        core._event("BRIDGE_STOP", "")


def build_core(db: str, model_dir: str, log) -> BridgeCore:
    from app.store import Store

    store = Store(db)
    try:
        from app.features import WindowFeaturizer
        featurizer = WindowFeaturizer()
    except ImportError as e:
        log(f"[WARN] app.features tidak tersedia: {e}")
        featurizer = None
    predictor = smoother = None
    try:
        from app.predictor import Predictor, Smoother
        smoother = Smoother(n=2, min_conf=0.60)
        try:
            predictor = Predictor.load(model_dir)
        except Exception as e:  # model rusak / versi sklearn beda
            log(f"[WARN] gagal load model: {e!r}")
            store.insert_event("MODEL_LOAD_ERR", repr(e)[:200])
            predictor = None
    except ImportError as e:
        log(f"[WARN] app.predictor tidak tersedia: {e}")
    return BridgeCore(store, featurizer, predictor, smoother, log=log)


def main(argv=None) -> int:
    env = load_env_file(ROOT / ".env")
    ap = argparse.ArgumentParser(description="Bridge Serial ESP32 <-> model ENVIRASENSE")
    ap.add_argument("--port", default=env_get("SERIAL_PORT", DEFAULT_PORT, env))
    ap.add_argument("--baud", type=int, default=int(env_get("SERIAL_BAUD", str(DEFAULT_BAUD), env)))
    ap.add_argument("--db", default=env_get("LIVE_DB", DEFAULT_DB, env))
    ap.add_argument("--model-dir", default=DEFAULT_MODEL_DIR)
    ap.add_argument("-v", "--verbose", action="store_true", help="cetak semua baris dari ESP32")
    args = ap.parse_args(argv)

    def log(msg: str) -> None:
        print(time.strftime("%H:%M:%S"), msg, flush=True)

    db = args.db if Path(args.db).is_absolute() else str(ROOT / args.db)
    model_dir = args.model_dir if Path(args.model_dir).is_absolute() else str(ROOT / args.model_dir)
    core = build_core(db, model_dir, log)
    log(f"[START] port={args.port} baud={args.baud} db={db} "
        f"model={'OK' if core.predictor else 'TIDAK ADA'}")
    run(core, args.port, args.baud, verbose=args.verbose)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

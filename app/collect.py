"""Logger sesi rekam dataset ENVIRASENSE (SPEC §4.1).

Mengirim M,LOG + R,<label> ke ESP32 (aktuator OFF), lalu menulis setiap baris D
ke data/raw/S<nn>_<LABEL>_<YYYYMMDD-HHMM>.csv (flush tiap baris).
Label = skenario yang sedang DIPERAGAKAN (ground truth sesi), bukan dari nilai sensor.

Pakai:
    python -m app.collect --port COM3 --label NYAMAN --minutes 7 --session-num 1
Ctrl+C kapan saja: file tetap CSV valid.
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
import time
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.bridge import DEFAULT_BAUD, DEFAULT_PORT, ROOT, env_get, load_env_file  # noqa: E402
from app.serial_proto import LABELS, Data, Hello, Status, fmt_mode, fmt_ping, fmt_rec, parse_line  # noqa: E402

CSV_COLUMNS = ["ts_pc", "session_id", "label", "seq", "ms", "t", "h", "ldr_raw", "pir", "ir_raw"]
RAW_DIR = ROOT / "data" / "raw"


def make_session_id(num: int, label: str, when: datetime) -> str:
    return f"S{int(num):02d}_{label}_{when.strftime('%Y%m%d-%H%M')}"


def _fmt_num(v: float) -> str:
    return "nan" if (v is None or (isinstance(v, float) and math.isnan(v))) else f"{v:.1f}"


def make_row(ts_pc: float, session_id: str, label: str, d: Data) -> list:
    return [f"{ts_pc:.3f}", session_id, label, d.seq, d.ms,
            _fmt_num(d.t), _fmt_num(d.h), d.ldr_raw, d.pir, d.ir_raw]


def setup_lines(seq_start: int, label: str) -> list[str]:
    """Perintah awal: ping, mode LOG (aktuator OFF), label rekam di OLED."""
    return [fmt_ping(seq_start), fmt_mode(seq_start + 1, "LOG"), fmt_rec(seq_start + 2, label)]


def collect(port: str, baud: int, label: str, minutes: float, session_num: int,
            out_dir: Path = RAW_DIR) -> int:
    import serial  # pyserial

    session_id = make_session_id(session_num, label, datetime.now())
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{session_id}.csv"
    # tolak menimpa: cek juga sesi bernomor sama di menit lain
    clash = sorted(out_dir.glob(f"S{int(session_num):02d}_{label}_*.csv"))
    if path.exists() or clash:
        print(f"[TOLAK] file sesi sudah ada: {(clash or [path])[0]}. Pakai --session-num lain.")
        return 2

    try:
        ser = serial.Serial(port, baud, timeout=0.2, write_timeout=1.0)
    except (serial.SerialException, OSError) as e:
        print(f"[ERR] gagal buka {port}: {e}")
        return 1

    seq = 1

    def send(lines):
        nonlocal seq
        for ln in lines:
            ser.write(ln.encode("ascii"))
            seq += 1

    duration = float(minutes) * 60.0
    n_rows = 0
    n_nan = 0
    last_d = None
    t0 = time.time()
    print(f"[REKAM] {session_id} -> {path}  durasi {minutes} menit. Ctrl+C untuk berhenti.")
    # mode 'x' = gagal bila file muncul tiba-tiba (tidak menimpa)
    f = open(path, "x", newline="", encoding="utf-8")
    try:
        w = csv.writer(f)
        w.writerow(CSV_COLUMNS)
        f.flush()
        send(setup_lines(seq, label))
        while time.time() - t0 < duration:
            try:
                raw = ser.readline()
            except (serial.SerialException, OSError) as e:
                print(f"\n[ERR] serial putus: {e}. Data sampai titik ini tetap tersimpan.")
                break
            if not raw:
                continue
            msg = parse_line(raw)
            if isinstance(msg, Hello):
                # ESP32 reboot (mis. reset saat port dibuka) -> kirim ulang setup
                send([fmt_mode(seq, "LOG"), fmt_rec(seq + 1, label)])
                continue
            if isinstance(msg, Status):
                print(f"\n[ESP32] S,{msg.code},{msg.text}")
                continue
            if not isinstance(msg, Data):
                continue
            w.writerow(make_row(time.time(), session_id, label, msg))
            f.flush()
            n_rows += 1
            if math.isnan(msg.t) or math.isnan(msg.h):
                n_nan += 1
            last_d = msg
            sisa = max(0, int(duration - (time.time() - t0)))
            sys.stdout.write(
                f"\r  baris={n_rows:4d} nan={n_nan:3d} sisa={sisa // 60:02d}:{sisa % 60:02d} | "
                f"T={_fmt_num(msg.t)} H={_fmt_num(msg.h)} LDR={msg.ldr_raw} "
                f"PIR={msg.pir} IR={msg.ir_raw}   "
            )
            sys.stdout.flush()
    except KeyboardInterrupt:
        print("\n[STOP] Ctrl+C, menutup file.")
    finally:
        f.close()
        try:
            ser.close()
        except Exception:
            pass
    print(f"\n[SELESAI] {n_rows} baris ({n_nan} nan DHT) -> {path}")
    if last_d is None:
        print("[PERINGATAN] tidak ada baris D diterima. Cek port/baud/firmware.")
    return 0


def main(argv=None) -> int:
    env = load_env_file(ROOT / ".env")
    ap = argparse.ArgumentParser(description="Logger sesi rekam ENVIRASENSE (mode LOG)")
    ap.add_argument("--port", default=env_get("SERIAL_PORT", DEFAULT_PORT, env))
    ap.add_argument("--baud", type=int, default=int(env_get("SERIAL_BAUD", str(DEFAULT_BAUD), env)))
    ap.add_argument("--label", required=True, choices=LABELS)
    ap.add_argument("--minutes", type=float, default=7.0)
    ap.add_argument("--session-num", "--session", dest="session_num", type=int, required=True,
                    help="nomor sesi (S<nn>)")
    args = ap.parse_args(argv)
    if args.minutes <= 0 or args.session_num < 0:
        ap.error("--minutes harus > 0 dan --session-num >= 0")
    return collect(args.port, args.baud, args.label, args.minutes, args.session_num)


if __name__ == "__main__":
    raise SystemExit(main())

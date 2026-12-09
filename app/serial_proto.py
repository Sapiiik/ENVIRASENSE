"""Protokol Serial ENVIRASENSE (SPEC §5).

Parser toleran: input jelek (kosong, rusak, field kurang, angka invalid) -> None,
tidak pernah raise ke pemanggil. Formatter menghasilkan baris berakhiran '\\n'.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Union

PROTO_VER = 1
LABELS = ("KOSONG", "BOROS", "NYAMAN", "GERAH", "WASPADA")
MODES = ("LOG", "AI")


@dataclass(frozen=True)
class Hello:
    proto_ver: int
    fw_ver: str
    type: str = "H"


@dataclass(frozen=True)
class Data:
    seq: int
    ms: int
    t: float          # nan jika DHT gagal
    h: float          # nan jika DHT gagal
    ldr_raw: int
    pir: int
    ir_raw: int
    type: str = "D"

    def to_sample(self, ts: float) -> dict:
        """Ubah ke `sample` SPEC §7.1: dict(ts, seq, t, h, ldr_raw, pir, ir_raw)."""
        return {
            "ts": float(ts),
            "seq": self.seq,
            "t": self.t,
            "h": self.h,
            "ldr_raw": self.ldr_raw,
            "pir": self.pir,
            "ir_raw": self.ir_raw,
        }


@dataclass(frozen=True)
class Ack:
    seq: int
    label: str        # "-" jika belum ada label
    mode: str
    type: str = "A"


@dataclass(frozen=True)
class Status:
    code: str
    text: str
    type: str = "S"


Msg = Union[Hello, Data, Ack, Status]


def _to_int(s: str) -> Optional[int]:
    try:
        return int(s.strip())
    except (ValueError, AttributeError):
        return None


def _to_float(s: str) -> Optional[float]:
    """Float valid atau nan. 'nan'/'' -> nan. Teks rusak -> None. inf -> nan."""
    s = s.strip().lower()
    if s in ("", "nan", "-nan"):
        return math.nan
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else math.nan


def parse_line(line) -> Optional[Msg]:
    """Parse satu baris dari ESP32. Return dataclass atau None bila tidak valid."""
    try:
        if isinstance(line, (bytes, bytearray)):
            line = bytes(line).decode("ascii", errors="replace")
        if not isinstance(line, str):
            return None
        line = line.strip()
        if len(line) < 2 or line[1] != ",":
            return None
        kind = line[0]
        if kind == "S":
            parts = line.split(",", 2)   # teks status boleh mengandung koma
        else:
            parts = [p.strip() for p in line.split(",")]

        if kind == "D":
            if len(parts) != 8:
                return None
            seq, ms = _to_int(parts[1]), _to_int(parts[2])
            t, h = _to_float(parts[3]), _to_float(parts[4])
            ldr, pir, ir = _to_int(parts[5]), _to_int(parts[6]), _to_int(parts[7])
            if None in (seq, ms, t, h, ldr, pir, ir):
                return None
            return Data(seq, ms, t, h, ldr, pir, ir)
        if kind == "H":
            if len(parts) != 4 or parts[1] != "ENVIRA":
                return None
            ver = _to_int(parts[2])
            if ver is None:
                return None
            return Hello(ver, parts[3])
        if kind == "A":
            if len(parts) != 4:
                return None
            seq = _to_int(parts[1])
            if seq is None or parts[3] not in MODES:
                return None
            return Ack(seq, parts[2], parts[3])
        if kind == "S":
            if len(parts) < 2 or not parts[1].strip():
                return None
            text = parts[2].strip() if len(parts) > 2 else ""
            return Status(parts[1].strip(), text)
        return None
    except Exception:  # pragma: no cover - jaring pengaman terakhir
        return None


# ---------- Formatter PC -> ESP32 ----------

def _check_label(label: str) -> str:
    if label not in LABELS:
        raise ValueError(f"label tidak dikenal: {label!r}")
    return label


def fmt_label(seq: int, label: str, conf_pct) -> str:
    """`L,<seq>,<LABEL>,<conf_pct>`; conf_pct dibulatkan & di-clamp 0..100."""
    try:
        c = float(conf_pct)
        c = 0 if not math.isfinite(c) else int(round(c))
    except (TypeError, ValueError):
        c = 0
    c = max(0, min(100, c))
    return f"L,{int(seq)},{_check_label(label)},{c}\n"


def fmt_mode(seq: int, mode: str) -> str:
    if mode not in MODES:
        raise ValueError(f"mode tidak dikenal: {mode!r}")
    return f"M,{int(seq)},{mode}\n"


def fmt_rec(seq: int, label: str) -> str:
    return f"R,{int(seq)},{_check_label(label)}\n"


def fmt_ping(seq: int) -> str:
    return f"P,{int(seq)}\n"

"""AI Assistant ENVIRASENSE (SPEC §8): context builder, prompt, provider, guard.

Modul ini TIDAK meng-import streamlit dan bisa dites tanpa jaringan.

Prinsip keamanan:
- Konteks hanya dari data nyata (store SQLite di LIVE, state replay di SIMULATION).
  Field yang tidak ada -> None (JSON null). Tidak ada nilai karangan.
- Asisten read-only: tidak pernah menulis ke DB, tidak pernah mengirim perintah ke ESP32.
  Mapping aksi (SPEC §6) di konteks hanya penjelasan, bukan status terukur.
- API key hanya dipakai untuk membuat client; tidak pernah masuk konteks, prompt,
  teks jawaban, warning, atau log.
- Gagal apa pun (provider none, key kosong, offline, timeout, exception) ->
  jawaban template deterministik dari konteks + catatan "mode offline".
- Guard angka: angka di jawaban yang tidak ada di konteks -> warning untuk UI.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

SUMMARY_MINUTES = 15
DEFAULT_TIMEOUT_S = 20.0
# Alias resmi Gemini API yang selalu menunjuk model Flash terbaru; override via GEMINI_MODEL.
DEFAULT_GEMINI_MODEL = "gemini-flash-latest"
PROVIDERS = ("gemini", "ollama", "none")
KNOWN_LABELS = ("KOSONG", "BOROS", "NYAMAN", "GERAH", "WASPADA", "NO_AI")

NO_DATA_TEXT = "data tidak tersedia"
DISCLAIMER = ("Catatan: jawaban ini hanya saran berbasis data sensor, "
              "bukan pengganti sistem keselamatan.")
OFFLINE_NOTE = "[mode offline] Jawaban template dari data sensor, tanpa LLM."

# SPEC §6: label -> aksi aktuator (lookup penjelasan, BUKAN kendali)
ACTION_MAP: dict[str, dict[str, str]] = {
    "KOSONG": {"lampu_ch1": "OFF", "kipas_ch2": "OFF", "led_merah": "OFF", "oled": "KOSONG - hemat"},
    "BOROS": {"lampu_ch1": "OFF (dimatikan)", "kipas_ch2": "OFF", "led_merah": "KEDIP 2 Hz",
              "oled": "BOROS! lampu OFF"},
    "NYAMAN": {"lampu_ch1": "ON", "kipas_ch2": "OFF", "led_merah": "OFF", "oled": "NYAMAN"},
    "GERAH": {"lampu_ch1": "ON", "kipas_ch2": "ON", "led_merah": "OFF", "oled": "GERAH - kipas ON"},
    "NO_AI": {"lampu_ch1": "OFF", "kipas_ch2": "OFF", "led_merah": "kedip lambat 0.5 Hz",
              "oled": "AI OFFLINE"},
    "WASPADA": {"lampu_ch1": "OFF", "kipas_ch2": "OFF", "led_merah": "ON", "oled": "WASPADA!"},
}
LABEL_MEANING = {
    "KOSONG": "tidak ada orang, lampu ruang mati",
    "BOROS": "tidak ada orang, lampu ruang menyala",
    "NYAMAN": "ada orang beraktivitas, udara sejuk",
    "GERAH": "ada orang beraktivitas, udara panas/lembap",
    "WASPADA": "ruang gelap, ada gerakan/halangan",
}

SYSTEM_PROMPT = """Kamu adalah asisten dashboard ENVIRASENSE AIoT, sistem klasifikasi kondisi ruangan \
(DHT11 suhu/kelembapan, LDR cahaya, PIR gerak, IR objek) dengan model machine learning.

ATURAN WAJIB:
1. Jawab HANYA berdasarkan CONTEXT JSON yang diberikan. Jangan memakai pengetahuan atau asumsi \
tentang kondisi ruangan di luar konteks.
2. Jika field yang dibutuhkan bernilai null, kosong, atau tidak ada, katakan "data tidak tersedia". \
Jangan menebak.
3. DILARANG mengarang angka, label, confidence, waktu, atau durasi. Setiap angka yang kamu tulis \
harus tertulis di CONTEXT JSON (boleh dibulatkan). Jangan menghitung angka baru.
4. Kamu READ-ONLY: tidak bisa dan tidak boleh mengendalikan relay, lampu, kipas, LED, atau ESP32. \
Aktuator hanya digerakkan oleh label prediksi model. Jika diminta menyalakan/mematikan sesuatu, \
jelaskan bahwa kamu tidak punya akses kendali.
5. "actuator_by_label" adalah mapping aksi dari label (SPEC), bukan status hardware yang terukur.
6. Rekomendasi hanya berupa saran, bukan perintah dan bukan sistem keselamatan.
7. Jika pertanyaan di luar topik (bukan tentang ruangan, sensor, prediksi, atau sistem ini), \
tolak singkat dan arahkan kembali ke data ruangan.
8. Jawab dalam Bahasa Indonesia, ringkas (maksimal sekitar 150 kata).
9. Selalu akhiri jawaban dengan kalimat: "bukan pengganti sistem keselamatan".
"""


# ---------------------------------------------------------------- utilities
def _num(v) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None if v is None else float(v)
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _r(v, nd: int = 1) -> Optional[float]:
    f = _num(v)
    return None if f is None else round(f, nd)


def _hhmmss(ts) -> Optional[str]:
    f = _num(ts)
    return None if f is None else time.strftime("%H:%M:%S", time.localtime(f))


def _features():
    """Import lazy app.features (butuh numpy); fallback None jika gagal."""
    try:
        from app import features
        return features
    except Exception:  # noqa: BLE001
        return None


def _hop_s() -> float:
    f = _features()
    return float(getattr(f, "HOP_S", 3)) if f else 3.0


def _heat_index(t, h) -> Optional[float]:
    f = _features()
    if f is None or _num(t) is None or _num(h) is None:
        return None
    return _num(f.heat_index(float(t), float(h)))


def _ldr_dark(raw) -> Optional[bool]:
    if _num(raw) is None:
        return None
    f = _features()
    return bool(f.ldr_dark(raw)) if f else None


def _ir_obj(raw) -> Optional[bool]:
    if _num(raw) is None:
        return None
    f = _features()
    return bool(f.ir_obj(raw)) if f else None


def _proba(p: dict) -> dict:
    pr = p.get("proba")
    if pr is None and p.get("proba_json"):
        try:
            pr = json.loads(p["proba_json"])
        except (TypeError, ValueError):
            pr = None
    if not isinstance(pr, dict):
        return {}
    out = {}
    for k, v in pr.items():
        f = _num(v)
        if f is not None:
            out[str(k)] = round(f * 100.0, 1)
    return out


def _stats(vals: Iterable) -> Optional[dict]:
    xs = [x for x in (_num(v) for v in vals) if x is not None]
    if not xs:
        return None
    return {"min": round(min(xs), 1), "max": round(max(xs), 1),
            "mean": round(sum(xs) / len(xs), 1)}


# ---------------------------------------------------------------- context
def build_context(
    readings: Iterable[dict] | None,
    predictions: Iterable[dict] | None,
    mode: str,
    model_status: Optional[str] = None,
    now: Optional[float] = None,
    minutes: float = SUMMARY_MINUTES,
) -> dict:
    """Bangun konteks JSON-able dari list reading & prediksi (format store / state simulasi).

    reading    = dict(ts, t, h, ldr_raw, pir, ir_raw, ...)
    prediction = dict(ts, label, confidence[0..1], proba{label: p} | proba_json, sent_label)
    `now` default: jam PC, atau ts data terbaru bila lebih besar (replay dipercepat).
    Semua field yang tidak tersedia bernilai None.
    """
    rs = sorted((dict(r) for r in (readings or []) if _num(r.get("ts")) is not None),
                key=lambda r: float(r["ts"]))
    ps = sorted((dict(p) for p in (predictions or []) if _num(p.get("ts")) is not None),
                key=lambda p: float(p["ts"]))
    ends = ([float(rs[-1]["ts"])] if rs else []) + ([float(ps[-1]["ts"])] if ps else [])
    latest_ts = max(ends) if ends else None
    if now is None:
        now = time.time()
        if latest_ts is not None and latest_ts > now:
            now = latest_ts
    since = now - float(minutes) * 60.0
    rs_win = [r for r in rs if float(r["ts"]) >= since]
    ps_win = [p for p in ps if float(p["ts"]) >= since and p.get("label")]

    latest_reading = None
    if rs:
        r = rs[-1]
        t, h = _r(r.get("t")), _r(r.get("h"))
        dark, obj = _ldr_dark(r.get("ldr_raw")), _ir_obj(r.get("ir_raw"))
        pir = _num(r.get("pir"))
        latest_reading = {
            "time": _hhmmss(r["ts"]),
            "age_s": _r(max(0.0, now - float(r["ts"])), 0),
            "t_c": t,
            "h_pct": h,
            "heat_index_c": _r(_heat_index(t, h)),
            "light": None if dark is None else ("gelap" if dark else "terang"),
            "pir_motion": None if pir is None else bool(pir >= 0.5),
            "ir_object": obj,
        }

    latest_prediction = None
    actuator = None
    if ps:
        p = ps[-1]
        conf = _num(p.get("confidence"))
        sent = p.get("sent_label") or None
        latest_prediction = {
            "time": _hhmmss(p["ts"]),
            "age_s": _r(max(0.0, now - float(p["ts"])), 0),
            "label": p.get("label") or None,
            "label_meaning": LABEL_MEANING.get(p.get("label") or ""),
            "confidence_pct": None if conf is None else round(conf * 100.0, 1),
            "proba_pct": _proba(p) or None,
            "sent_label": sent,
        }
        if sent in ACTION_MAP:
            actuator = {"basis_label": sent, **ACTION_MAP[sent],
                        "note": "mapping SPEC §6 dari label terkirim, bukan status hardware terukur"}
        else:
            actuator = {"basis_label": None,
                        "note": "belum ada label stabil terkirim ke aktuator (smoothing: 2 prediksi "
                                "berturut sama dan confidence >= 60%)"}

    summary = None
    if rs_win or ps_win:
        per_label: dict[str, dict] = {}
        hop = _hop_s()
        for i, p in enumerate(ps_win):
            if i + 1 < len(ps_win):
                dt = float(ps_win[i + 1]["ts"]) - float(p["ts"])
                dt = min(max(dt, 0.0), 3 * hop)  # celah besar (jeda) tidak dihitung penuh
            else:
                dt = hop
            d = per_label.setdefault(p["label"], {"count": 0, "duration_s": 0.0})
            d["count"] += 1
            d["duration_s"] += dt
        for d in per_label.values():
            d["duration_s"] = round(d["duration_s"], 0)
        motion_ts = [float(r["ts"]) for r in rs_win if (_num(r.get("pir")) or 0) >= 0.5]
        his = [_heat_index(r.get("t"), r.get("h")) for r in rs_win]
        summary = {
            "minutes": _r(minutes, 0),
            "n_readings": len(rs_win),
            "n_predictions": len(ps_win),
            "per_label": per_label or None,
            "t_c": _stats(r.get("t") for r in rs_win),
            "h_pct": _stats(r.get("h") for r in rs_win),
            "heat_index_c": _stats(his),
            "last_motion_time": _hhmmss(motion_ts[-1]) if motion_ts else None,
            "secs_since_last_motion": _r(now - motion_ts[-1], 0) if motion_ts else None,
        }

    return {
        "mode": str(mode).upper() if mode else None,
        "model_status": model_status,
        "context_time": _hhmmss(now),
        "latest_reading": latest_reading,
        "latest_prediction": latest_prediction,
        "actuator_by_label": actuator,
        "summary": summary,
    }


def has_data(ctx: dict | None) -> bool:
    return bool(ctx) and any(ctx.get(k) for k in ("latest_reading", "latest_prediction", "summary"))


# ---------------------------------------------------------------- guard
_NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)?(?![\w])")
_LIST_MARK_RE = re.compile(r"^\s*\d+[.)]\s+", re.MULTILINE)


def _to_float(tok: str) -> Optional[float]:
    try:
        return float(tok.replace(",", "."))
    except ValueError:
        return None


def _context_numbers(obj) -> set[float]:
    out: set[float] = set()

    def walk(o):
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            if math.isfinite(o):
                out.add(float(o))
        elif isinstance(o, str):
            for m in _NUM_RE.findall(o):
                f = _to_float(m)
                if f is not None:
                    out.add(f)
        elif isinstance(o, dict):
            for k, v in o.items():
                walk(k)
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)

    walk(obj)
    extra = set()
    for x in out:
        extra.add(abs(x))
        if 0.0 <= x <= 1.0:
            extra.add(x * 100.0)  # pecahan -> persen
        if 0.0 <= x <= 100.0:
            extra.add(x / 100.0)  # persen -> pecahan
        if x >= 60:
            extra.add(x / 60.0)   # detik -> menit
    return out | extra


def _matches(n: float, decimals: int, allowed: set[float]) -> bool:
    tol = 0.5 * 10 ** (-decimals) + 1e-9
    for x in allowed:
        if abs(n - x) <= tol:
            return True
        if decimals == 0 and int(x) == n:  # pembulatan ke bawah (29.6 -> 29)
            return True
    return False


def check_numbers(text: str, context: dict, extra_allowed: Iterable[float] = ()) -> list[str]:
    """Return angka di `text` yang tidak bisa ditelusuri ke konteks (toleransi pembulatan)."""
    allowed = _context_numbers(context) | _context_numbers(SYSTEM_PROMPT) | {float(x) for x in extra_allowed}
    cleaned = _LIST_MARK_RE.sub("", text or "")
    bad = []
    for tok in _NUM_RE.findall(cleaned):
        n = _to_float(tok)
        if n is None:
            continue
        dec = len(tok.replace(",", ".").split(".")[1]) if re.search(r"[.,]", tok) else 0
        if not _matches(abs(n), dec, allowed) and tok not in bad:
            bad.append(tok)
    return bad


def check_labels(text: str, context: dict) -> list[str]:
    """Label kelas yang disebut di jawaban tetapi tidak muncul di konteks."""
    ctx_s = json.dumps(context, ensure_ascii=False)
    return [lab for lab in KNOWN_LABELS
            if re.search(rf"\b{lab}\b", text or "") and lab not in ctx_s]


def guard_answer(text: str, context: dict) -> list[str]:
    warnings = []
    bad = check_numbers(text, context)
    if bad:
        warnings.append("Angka tidak ditemukan di konteks data (kemungkinan dikarang LLM): "
                        + ", ".join(bad[:10]))
    labs = check_labels(text, context)
    if labs:
        warnings.append("Label tidak ada di konteks data: " + ", ".join(labs))
    return warnings


# ---------------------------------------------------------------- offline template
def _v(x, unit: str = "") -> str:
    return NO_DATA_TEXT if x is None else f"{x:g}{unit}" if isinstance(x, (int, float)) else str(x)


def offline_answer(context: dict) -> str:
    """Jawaban deterministik dari konteks (semua angka berasal dari konteks)."""
    if not has_data(context):
        return f"{NO_DATA_TEXT.capitalize()}: belum ada reading atau prediksi. {DISCLAIMER}"
    lines = [OFFLINE_NOTE, f"Mode data: {_v(context.get('mode'))}. Status model: {_v(context.get('model_status'))}."]
    r = context.get("latest_reading")
    if r:
        pir = r.get("pir_motion")
        ir = r.get("ir_object")
        lines.append(
            f"Reading terbaru ({_v(r.get('time'))}, {_v(r.get('age_s'))} s lalu): "
            f"suhu {_v(r.get('t_c'), ' °C')}, kelembapan {_v(r.get('h_pct'), ' %')}, "
            f"heat index {_v(r.get('heat_index_c'), ' °C')}, cahaya {_v(r.get('light'))}, "
            f"PIR {NO_DATA_TEXT if pir is None else ('gerak' if pir else 'diam')}, "
            f"IR {NO_DATA_TEXT if ir is None else ('ada objek' if ir else 'kosong')}."
        )
    else:
        lines.append(f"Reading terbaru: {NO_DATA_TEXT}.")
    p = context.get("latest_prediction")
    if p:
        meaning = f" ({p['label_meaning']})" if p.get("label_meaning") else ""
        conf = p.get("confidence_pct")
        lines.append(f"Prediksi model: {_v(p.get('label'))}{meaning}, confidence "
                     f"{_v(conf, '%')}. Label terkirim ke aktuator: "
                     f"{p.get('sent_label') or 'belum stabil'}.")
    else:
        lines.append(f"Prediksi model: {NO_DATA_TEXT}.")
    a = context.get("actuator_by_label")
    if a and a.get("basis_label"):
        lines.append(f"Aksi sesuai label {a['basis_label']} (SPEC §6): lampu {a['lampu_ch1']}, "
                     f"kipas {a['kipas_ch2']}, LED merah {a['led_merah']}.")
    s = context.get("summary")
    if s:
        parts = []
        for lab, d in (s.get("per_label") or {}).items():
            parts.append(f"{lab} {d['count']}x (~{_v(d['duration_s'])} s)")
        lines.append(f"Ringkasan {_v(s.get('minutes'))} menit: "
                     + (", ".join(parts) if parts else f"label {NO_DATA_TEXT}") + ".")
        for key, name, unit in (("t_c", "Suhu", " °C"), ("h_pct", "Kelembapan", " %"),
                                ("heat_index_c", "Heat index", " °C")):
            st_ = s.get(key)
            if st_:
                lines.append(f"{name} min/rata-rata/max: {_v(st_['min'])}/{_v(st_['mean'])}/"
                             f"{_v(st_['max'], unit)}.")
        lines.append(f"Gerak terakhir (PIR): {_v(s.get('last_motion_time'))}.")
    lines.append(DISCLAIMER)
    return "\n".join(lines)


# ---------------------------------------------------------------- providers
@dataclass
class LLMResult:
    text: str
    provider_used: str          # gemini | ollama | offline | none
    ok: bool                    # True jika jawaban berasal dari LLM tanpa error
    warnings: list[str] = field(default_factory=list)
    offline: bool = False


def _clean_cfg(v: Optional[str]) -> str:
    return (v or "").split("#")[0].strip()


def resolve_provider(provider: Optional[str] = None) -> str:
    p = _clean_cfg(provider if provider is not None else os.environ.get("LLM_PROVIDER")).lower()
    return p if p in PROVIDERS else "none"


def _redact(s: str, secret: Optional[str]) -> str:
    if secret and secret in (s or ""):
        s = s.replace(secret, "***")
    return s


def _make_gemini_client(api_key: str, timeout_s: float):
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=int(timeout_s * 1000),  # milidetik
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def _call_gemini(prompt: str, api_key: str, model: str, timeout_s: float,
                 client_factory: Callable = _make_gemini_client) -> str:
    from google.genai import types

    client = client_factory(api_key, timeout_s)
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT, temperature=0.2,
            # Model Gemini 3.x menghitung token "thinking" ke dalam batas output;
            # batas dinaikkan + thinking LOW agar jawaban tidak terpotong.
            max_output_tokens=_max_output_tokens(),
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)),
    )
    text = (getattr(resp, "text", None) or "").strip()
    try:
        reason = str(resp.candidates[0].finish_reason or "")
    except (AttributeError, IndexError, TypeError):
        reason = ""
    if text and "MAX_TOKENS" in reason:
        text += "\n\n(Jawaban terpotong karena batas panjang output.)"
    return text


def _max_output_tokens() -> int:
    """Batas token output Gemini (env GEMINI_MAX_OUTPUT_TOKENS, default 2048)."""
    try:
        return max(256, int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "2048")))
    except ValueError:
        return 2048


def _call_ollama(prompt: str, host: str, model: str, timeout_s: float) -> str:
    import ollama

    client = ollama.Client(host=host or None, timeout=timeout_s)
    resp = client.chat(
        model=model,
        messages=[{"role": "system", "content": SYSTEM_PROMPT},
                  {"role": "user", "content": prompt}],
        options={"temperature": 0.2},
    )
    msg = resp["message"] if isinstance(resp, dict) else resp.message
    content = msg["content"] if isinstance(msg, dict) else msg.content
    return (content or "").strip()


def build_prompt(question: str, context: dict) -> str:
    return ("CONTEXT JSON:\n```json\n" + json.dumps(context, ensure_ascii=False, indent=1)
            + "\n```\n\nPERTANYAAN PENGGUNA:\n" + (question or "").strip()[:1000])


def _ensure_disclaimer(text: str) -> str:
    if "bukan pengganti sistem keselamatan" in text.lower():
        return text
    return text.rstrip() + "\n\n" + DISCLAIMER


def ask(
    question: str,
    context: dict,
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    ollama_host: Optional[str] = None,
    gemini_client_factory: Optional[Callable] = None,
) -> LLMResult:
    """Jawab pertanyaan dari konteks. Tidak pernah raise; selalu return LLMResult."""
    try:
        prov = resolve_provider(provider)
        if not has_data(context):  # short-circuit: jangan panggil API tanpa data
            return LLMResult(text=offline_answer(context), provider_used="none", ok=True,
                             warnings=[], offline=prov == "none")
        if prov == "none":
            return LLMResult(offline_answer(context), "offline", False,
                             ["LLM_PROVIDER=none: asisten berjalan dalam mode offline."], True)

        prompt = build_prompt(question, context)
        key = None
        try:
            if prov == "gemini":
                key = _clean_cfg(api_key if api_key is not None else os.environ.get("GEMINI_API_KEY"))
                if not key:
                    return LLMResult(offline_answer(context), "offline", False,
                                     ["GEMINI_API_KEY kosong: mode offline."], True)
                mdl = _clean_cfg(model if model is not None else os.environ.get("GEMINI_MODEL")) \
                    or DEFAULT_GEMINI_MODEL
                text = _call_gemini(prompt, key, mdl, timeout_s,
                                    gemini_client_factory or _make_gemini_client)
            else:  # ollama
                mdl = _clean_cfg(model if model is not None else os.environ.get("OLLAMA_MODEL"))
                if not mdl:
                    return LLMResult(offline_answer(context), "offline", False,
                                     ["OLLAMA_MODEL kosong: mode offline."], True)
                host = _clean_cfg(ollama_host if ollama_host is not None
                                  else os.environ.get("OLLAMA_HOST")) or "http://localhost:11434"
                text = _call_ollama(prompt, host, mdl, timeout_s)
        except Exception as e:  # noqa: BLE001  (offline/timeout/quota/model salah, dll.)
            msg = _redact(str(e), key)[:160]
            return LLMResult(offline_answer(context), "offline", False,
                             [f"{prov} gagal ({type(e).__name__}: {msg}): mode offline."], True)

        text = _redact(text, key)
        if not text:
            return LLMResult(offline_answer(context), "offline", False,
                             [f"{prov} mengembalikan jawaban kosong: mode offline."], True)
        text = _ensure_disclaimer(text)
        return LLMResult(text, prov, True, guard_answer(text, context), False)
    except Exception as e:  # noqa: BLE001  (jaring pengaman terakhir)
        try:
            fallback = offline_answer(context or {})
        except Exception:  # noqa: BLE001
            fallback = f"{NO_DATA_TEXT.capitalize()}. {DISCLAIMER}"
        return LLMResult(fallback, "offline", False, [f"Asisten error ({type(e).__name__})."], True)

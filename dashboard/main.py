"""Dashboard Streamlit ENVIRASENSE AIoT (SPEC §7).

Jalankan dari root proyek:  streamlit run dashboard/main.py

Mode:
- LIVE       : hanya MEMBACA store SQLite yang ditulis app/bridge.py.
- SIMULATION : replay CSV raw real (data/raw/*.csv) -> features.py -> model yang sama.
Dashboard tidak pernah membuka port serial (port COM milik bridge.py saja).
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from collections import deque
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:  # .env opsional
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from app import llm  # noqa: E402
from app.features import FEATURE_NAMES, WindowFeaturizer, heat_index, ir_obj, ldr_dark  # noqa: E402
from app.predictor import Predictor, Smoother  # noqa: E402
from app.simulation import STATUS_NO_DATA, SimulationSource  # noqa: E402

try:
    from app.store import Store  # ditulis agent firmware-iot
    STORE_IMPORT_ERROR = None
except Exception as e:  # noqa: BLE001  (dashboard tetap start)
    Store = None
    STORE_IMPORT_ERROR = f"{type(e).__name__}: {e}"

STALE_S = 10.0  # umur data > 10 s -> bridge dianggap tidak aktif
REFRESH = "2s"
SIM_HISTORY = 3600  # maksimum sampel disimpan di memori simulasi
LABEL_COLORS = {
    "KOSONG": "#7f8c8d",
    "BOROS": "#e67e22",
    "NYAMAN": "#27ae60",
    "GERAH": "#c0392b",
    "WASPADA": "#8e44ad",
}


def _cfg(key: str, default: str) -> str:
    """Ambil konfigurasi dari env, lalu st.secrets, lalu default."""
    val = os.environ.get(key)
    if val:
        return val.split("#")[0].strip()
    try:
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:  # noqa: BLE001  (secrets.toml tidak ada)
        pass
    return default


def _abs(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else ROOT / path


LIVE_DB = _abs(_cfg("LIVE_DB", "data/live/envirasense.db"))
MODEL_DIR = _abs(_cfg("MODEL_DIR", "ml/models"))
RAW_DIR = _abs(_cfg("RAW_DIR", "data/raw"))


# ------------------------------------------------------------------ helpers
def _row(r) -> dict:
    """Normalisasi baris store (dict / sqlite3.Row / objek) ke dict."""
    if r is None:
        return {}
    if isinstance(r, dict):
        return r
    try:
        return dict(r)
    except (TypeError, ValueError):
        return dict(vars(r))


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return math.nan


def _fmt(x, unit: str = "", nd: int = 1) -> str:
    v = _num(x)
    return "n/a" if math.isnan(v) else f"{v:.{nd}f}{unit}"


def _ts_str(ts) -> str:
    v = _num(ts)
    return "n/a" if math.isnan(v) else time.strftime("%H:%M:%S", time.localtime(v))


def _to_dt(ts_list):
    import datetime as _dt

    return [_dt.datetime.fromtimestamp(float(t)) for t in ts_list]


@st.cache_resource(show_spinner=False)
def get_predictor(model_dir: str):
    return Predictor.load(model_dir)


@st.cache_resource(show_spinner=False)
def get_store(db_path: str):
    return Store(db_path)


# ------------------------------------------------------------------ UI parts
def render_reading(r: dict, title: str = "Reading terbaru") -> None:
    st.subheader(title)
    if not r:
        st.info("Belum ada reading.")
        return
    t, h = _num(r.get("t")), _num(r.get("h"))
    c = st.columns(6)
    c[0].metric("Suhu", _fmt(t, " °C"))
    c[1].metric("Kelembapan", _fmt(h, " %"))
    c[2].metric("Heat index", _fmt(heat_index(t, h), " °C"))
    ldr = r.get("ldr_raw")
    c[3].metric("LDR", "n/a" if ldr is None else ("Gelap" if ldr_dark(ldr) else "Terang"),
                help=f"ldr_raw = {ldr}")
    pir = r.get("pir")
    c[4].metric("PIR", "n/a" if pir is None else ("Gerak" if _num(pir) >= 0.5 else "Diam"))
    ir = r.get("ir_raw")
    c[5].metric("IR", "n/a" if ir is None else ("Ada objek" if ir_obj(ir) else "Kosong"),
                help=f"ir_raw = {ir}")
    st.caption(f"Waktu sampel: {_ts_str(r.get('ts'))} · seq {r.get('seq', 'n/a')}")


def render_prediction(p: dict | None, model_ok: bool, model_msg: str = "") -> None:
    st.subheader("Prediksi model")
    if not model_ok:
        st.warning(model_msg or "Model belum dilatih (ml/models/model.joblib + meta.json belum ada).")
        return
    if not p:
        st.info("Belum ada prediksi (menunggu window fitur pertama penuh).")
        return
    label = p.get("label") or "n/a"
    conf = _num(p.get("confidence"))
    sent = p.get("sent_label")
    c1, c2, c3 = st.columns([1, 1, 2])
    c1.metric("Label model", label)
    c2.metric("Confidence", "n/a" if math.isnan(conf) else f"{conf * 100:.0f}%")
    c1.caption(f"Label terkirim ke aktuator (setelah smoothing): **{sent or 'belum stabil'}**")
    proba = p.get("proba") or {}
    if proba:
        names = list(proba.keys())
        fig = go.Figure(go.Bar(
            x=[proba[n] for n in names], y=names, orientation="h",
            marker_color=[LABEL_COLORS.get(n, "#3498db") for n in names],
        ))
        fig.update_layout(height=180, margin=dict(l=0, r=0, t=10, b=0),
                          xaxis=dict(range=[0, 1], title="probabilitas"))
        c3.plotly_chart(fig, key="proba_chart")


def render_history(readings: list[dict], preds: list[dict]) -> None:
    st.subheader("Grafik historis")
    if readings:
        ts = _to_dt([r["ts"] for r in readings])
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=ts, y=[_num(r.get("t")) for r in readings],
                                 name="Suhu (°C)", line=dict(color="#c0392b")))
        fig.add_trace(go.Scatter(x=ts, y=[_num(r.get("h")) for r in readings],
                                 name="Kelembapan (%)", yaxis="y2", line=dict(color="#2980b9")))
        fig.update_layout(
            height=300, margin=dict(l=0, r=0, t=30, b=0), title="Suhu & kelembapan",
            yaxis=dict(title="°C"), yaxis2=dict(title="%", overlaying="y", side="right"),
            legend=dict(orientation="h"),
        )
        st.plotly_chart(fig, key="th_chart")
    else:
        st.info("Belum ada data historis.")

    preds = [p for p in preds if p.get("label")]
    if preds:
        fig = go.Figure()
        labels = sorted({p["label"] for p in preds})
        for lab in labels:
            pts = [p for p in preds if p["label"] == lab]
            fig.add_trace(go.Scatter(
                x=_to_dt([p["ts"] for p in pts]), y=[lab] * len(pts), mode="markers",
                name=lab, marker=dict(color=LABEL_COLORS.get(lab, "#3498db"), size=9, symbol="square"),
                text=[f"conf {(_num(p.get('confidence')) * 100):.0f}%" for p in pts],
            ))
        fig.update_layout(height=220, margin=dict(l=0, r=0, t=30, b=0),
                          title="Timeline label prediksi", showlegend=False,
                          yaxis=dict(categoryorder="array", categoryarray=labels))
        st.plotly_chart(fig, key="label_chart")


LLM_HISTORY_MAX = 20  # pesan chat yang disimpan di session_state


def _llm_context(mode: str) -> dict:
    """Konteks LLM dari data nyata: store (LIVE) atau state replay (SIMULATION). Read-only."""
    if mode == "LIVE":
        if Store is None or not LIVE_DB.is_file():
            return llm.build_context([], [], "LIVE", model_status="store live belum tersedia")
        try:
            store = get_store(str(LIVE_DB))
            readings = [_row(r) for r in store.recent_readings(llm.SUMMARY_MINUTES)]
            latest = _row(store.latest_reading())
            if latest and not any(r.get("id") == latest.get("id") for r in readings):
                readings.append(latest)  # data basi: tetap tampil dengan age_s besar
            preds = [_row(r) for r in store.recent_predictions(llm.SUMMARY_MINUTES)]
            lp = _row(store.latest_prediction())
            if lp and not any(p.get("id") == lp.get("id") for p in preds):
                preds.append(lp)
        except Exception as e:  # noqa: BLE001
            return llm.build_context([], [], "LIVE", model_status=f"gagal membaca store ({type(e).__name__})")
        status = "prediksi dari bridge tersedia" if preds else "belum ada prediksi di store"
        return llm.build_context(readings, preds, "LIVE", model_status=status)
    sim = st.session_state.get("sim")
    if not sim:
        return llm.build_context([], [], "SIMULATION", model_status="replay belum berjalan")
    readings, preds = list(sim["readings"]), list(sim["preds"])
    model_ok = get_predictor(str(MODEL_DIR)) is not None
    now = readings[-1]["ts"] if readings else None  # jam simulasi (bisa dipercepat)
    return llm.build_context(readings, preds, "SIMULATION", now=now,
                             model_status="model dimuat" if model_ok else "model belum dilatih")


def render_llm_panel(mode: str) -> None:
    """Panel chat AI Assistant. Read-only: tidak menulis DB, tidak mengirim perintah ke ESP32."""
    provider = llm.resolve_provider(_cfg("LLM_PROVIDER", "none"))
    api_key = _cfg("GEMINI_API_KEY", "") if provider == "gemini" else ""
    if provider == "gemini":
        model = _cfg("GEMINI_MODEL", "") or llm.DEFAULT_GEMINI_MODEL
    else:
        model = _cfg("OLLAMA_MODEL", "")
    ss = st.session_state
    ss.setdefault("llm_chat", [])

    st.divider()
    st.subheader("AI Assistant")
    if provider == "none":
        st.badge("Offline (LLM_PROVIDER=none): jawaban template dari data", color="gray")
    elif provider == "gemini" and not api_key:
        st.badge("Offline: GEMINI_API_KEY belum diisi", color="orange")
    elif provider == "ollama" and not model:
        st.badge("Offline: OLLAMA_MODEL belum diisi", color="orange")
    else:
        st.badge(f"Provider: {provider} · model {model}", color="green")
    st.caption("Asisten hanya membaca data (store / replay) dan tidak bisa mengendalikan aktuator. "
               "Jawaban adalah saran, bukan pengganti sistem keselamatan.")

    c1, c2 = st.columns([1, 1])
    if c1.button("Hapus percakapan", key="llm_clear"):
        ss.llm_chat = []
    show_ctx = c2.toggle("Tampilkan konteks JSON", key="llm_show_ctx")

    for i, m in enumerate(ss.llm_chat):
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m["role"] == "assistant":
                for w in m.get("warnings", []):
                    st.warning(w)
                st.caption(f"Sumber jawaban: {m.get('provider', 'n/a')}")
                if show_ctx and m.get("context") is not None:
                    with st.expander("Konteks JSON yang dipakai"):
                        st.json(m["context"])

    question = st.chat_input("Tanya kondisi ruangan, mis. 'Kenapa label GERAH dan kipas nyala?'")
    if question:
        ctx = _llm_context(mode)
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            with st.spinner("Menyusun jawaban dari data..."):
                res = llm.ask(question, ctx, provider=provider, api_key=api_key or None,
                              model=model or None, ollama_host=_cfg("OLLAMA_HOST", "") or None)
            st.markdown(res.text)
            for w in res.warnings:
                st.warning(w)
            st.caption(f"Sumber jawaban: {res.provider_used}")
            if show_ctx:
                with st.expander("Konteks JSON yang dipakai"):
                    st.json(ctx)
        ss.llm_chat.append({"role": "user", "content": question})
        ss.llm_chat.append({"role": "assistant", "content": res.text, "warnings": res.warnings,
                            "provider": res.provider_used, "context": ctx})
        ss.llm_chat = ss.llm_chat[-LLM_HISTORY_MAX:]


# ------------------------------------------------------------------ LIVE
def _parse_pred(r: dict) -> dict:
    p = dict(r)
    pj = p.get("proba_json")
    try:
        p["proba"] = json.loads(pj) if pj else {}
    except (TypeError, ValueError):
        p["proba"] = {}
    return p


def live_view(minutes: int) -> None:
    if Store is None:
        st.error(f"Modul store belum tersedia (app/store.py): {STORE_IMPORT_ERROR}. "
                 "Gunakan mode SIMULATION.")
        return
    if not LIVE_DB.is_file():
        st.error(f"Database live belum ada: `{LIVE_DB}`. Jalankan `python -m app.bridge --port <COM>` "
                 "terlebih dulu, atau gunakan mode SIMULATION.")
        return
    try:
        store = get_store(str(LIVE_DB))
        latest = _row(store.latest_reading())
        readings = [_row(r) for r in store.recent_readings(minutes)]
        preds = [_parse_pred(_row(r)) for r in store.recent_predictions(minutes)]
    except Exception as e:  # noqa: BLE001
        st.error(f"Gagal membaca store: {type(e).__name__}: {e}")
        return

    readings.sort(key=lambda r: _num(r.get("ts")))
    preds.sort(key=lambda p: _num(p.get("ts")))
    age = time.time() - _num(latest.get("ts")) if latest else math.inf
    if not latest:
        st.error("Bridge belum menulis data (tabel readings kosong).")
    elif age > STALE_S:
        st.error(f"Bridge tidak aktif: data terakhir {age:.0f} s lalu (> {STALE_S:.0f} s).")
    else:
        st.success(f"Bridge aktif · data terakhir {age:.1f} s lalu")

    render_reading(latest)
    last_pred = preds[-1] if preds else None
    render_prediction(last_pred, model_ok=True)
    if not preds and latest:
        st.caption("Belum ada prediksi di store: model belum dilatih atau bridge berjalan di mode LOG.")
    render_history(readings, preds)


# ------------------------------------------------------------------ SIMULATION
def _sim_state(speed: float) -> dict:
    ss = st.session_state
    if "sim" not in ss:
        ss.sim = {
            "source": SimulationSource.from_dir(RAW_DIR, speed=speed),
            "featurizer": WindowFeaturizer(),
            "smoother": Smoother(),
            "readings": deque(maxlen=SIM_HISTORY),
            "preds": deque(maxlen=SIM_HISTORY),
            "last_wall": time.time(),
            "last_feat": None,
        }
    ss.sim["source"].speed = speed
    return ss.sim


def sim_view(minutes: int, speed: float) -> None:
    sim = _sim_state(speed)
    src: SimulationSource = sim["source"]
    if src.status == STATUS_NO_DATA:
        st.warning(f"Simulation: {STATUS_NO_DATA}. Rekam sesi dulu dengan `python -m app.collect` "
                   f"(CSV di `{RAW_DIR}`). Dashboard tidak memakai data acak/sintetis.")
        return
    for err in src.errors:
        st.caption(f"CSV dilewati: {err}")

    predictor = get_predictor(str(MODEL_DIR))
    now = time.time()
    samples = src.advance(now - sim["last_wall"])
    sim["last_wall"] = now
    fz: WindowFeaturizer = sim["featurizer"]
    for s in samples:
        if s.get("new_session"):
            fz.reset()
        sim["readings"].append(s)
        feat = fz.push(s)
        if feat is None:
            continue
        sim["last_feat"] = feat
        if predictor is None:
            continue
        pred = predictor.predict(feat)
        sent = sim["smoother"].update(pred)
        if pred is not None:
            sim["preds"].append({"ts": s["ts"], "label": pred.label,
                                 "confidence": pred.confidence, "proba": pred.proba,
                                 "sent_label": sent})

    st.info(f"Replay sesi `{src.current_session}` · {len(src.files)} file CSV · "
            f"speed {speed:g}x · loop ke-{src.loops + 1}")
    readings = list(sim["readings"])
    latest = readings[-1] if readings else {}
    render_reading(latest)
    if latest.get("label"):
        st.caption(f"Label sesi rekaman (ground truth CSV): **{latest['label']}**")
    preds = list(sim["preds"])
    render_prediction(preds[-1] if preds else None, model_ok=predictor is not None,
                      model_msg="Model belum dilatih: `ml/models/model.joblib` + `meta.json` belum ada "
                                "(atau scikit-learn/joblib belum terpasang). Reading & grafik tetap tampil.")
    cutoff = (readings[-1]["ts"] if readings else now) - minutes * 60
    render_history([r for r in readings if r["ts"] >= cutoff],
                   [p for p in preds if p["ts"] >= cutoff])
    if sim["last_feat"] is not None:
        with st.expander("Fitur window terakhir (features.py)"):
            st.json({k: sim["last_feat"][k] for k in FEATURE_NAMES})


# ------------------------------------------------------------------ main
def main() -> None:
    st.set_page_config(page_title="ENVIRASENSE AIoT", layout="wide")
    st.title("ENVIRASENSE AIoT")
    st.caption("Klasifikasi kondisi ruangan multi-sensor (DHT11, LDR, PIR, IR) untuk kenyamanan & hemat energi")

    default_mode = "SIMULATION" if _cfg("DASHBOARD_MODE", "live").lower() == "simulation" else "LIVE"
    with st.sidebar:
        st.header("Pengaturan")
        mode = st.radio("Mode data", ["LIVE", "SIMULATION"],
                        index=0 if default_mode == "LIVE" else 1)
        minutes = st.slider("Rentang histori (menit)", 1, 60, 15)
        speed = 1.0
        if mode == "SIMULATION":
            speed = st.select_slider("Kecepatan replay", [1.0, 2.0, 5.0, 10.0], value=1.0)
            if st.button("Ulang replay dari awal"):
                st.session_state.pop("sim", None)
        st.caption(f"DB live: `{LIVE_DB}`")
        st.caption(f"Model: `{MODEL_DIR}`")

    if mode == "LIVE":
        st.markdown("### Mode: :green[LIVE] (ESP32 via bridge.py)")
    else:
        st.markdown("### Mode: :orange[SIMULATION] (replay CSV real, tanpa ESP32)")

    @st.fragment(run_every=REFRESH)
    def body() -> None:
        if mode == "LIVE":
            live_view(minutes)
        else:
            sim_view(minutes, speed)

    body()
    render_llm_panel(mode)


main()

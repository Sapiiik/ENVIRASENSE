"""Feature selection `secs_since_motion` (konfigurasi A/B/C x 4 model).

A = cap 600 s (baseline lama), B = cap 30 s, C = fitur dibuang (10 fitur).
Per konfigurasi x model dihitung:
  - macro-F1 LOSO (window ber-trim, seperti training)
  - replay tanpa trim per sesi (mirip live) + waktu sampai label ter-smoothing benar
  - kesehatan confidence (median max-proba, % window conf >= 0.60, % proba = 1.0)
  - latensi transisi pada SAMBUNGAN SESI REAL (splice). Splice HANYA untuk evaluasi,
    tidak pernah dipakai training. Model yang dipakai = model fold LOSO yang tidak
    melihat nomor sesi tersebut. Alur: WindowFeaturizer -> Predictor -> Smoother (app/).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import f1_score

from app.features import FEATURE_NAMES, HOP_S, WINDOW_S, WindowFeaturizer
from app.predictor import Predictor, Smoother

CONFIGS = {
    "A": {"cap": 600.0, "features": list(FEATURE_NAMES),
          "desc": "secs_since_motion cap 600 s (baseline)"},
    "B": {"cap": 30.0, "features": list(FEATURE_NAMES),
          "desc": "secs_since_motion cap 30 s"},
    "C": {"cap": 600.0, "features": [f for f in FEATURE_NAMES if f != "secs_since_motion"],
          "desc": "secs_since_motion dibuang (10 fitur)"},
}
# (label lama, label baru): ekor sesi lama TAIL_S detik + kepala sesi baru HEAD_S detik
TRANSITIONS = [("NYAMAN", "BOROS"), ("BOROS", "KOSONG"), ("KOSONG", "NYAMAN"),
               ("NYAMAN", "GERAH"), ("GERAH", "BOROS")]
TAIL_S = 120.0
HEAD_S = 180.0
LATENCY_TARGET_S = 30.0
SMOOTH_N = 2
SMOOTH_CONF = 0.60
DEGENERATE_PROBA = 0.999  # max-proba >= ini dianggap "0/1"


def fit_fold_models(data: pd.DataFrame, feats: list[str], models: dict) -> dict:
    """{(model, k): estimator dilatih pada semua sesi kecuali nomor k}."""
    out = {}
    for k in sorted(data["session_num"].unique()):
        tr = data["session_num"] != k
        for name, est in models.items():
            out[(name, int(k))] = clone(est).fit(data.loc[tr, feats].values, data.loc[tr, "label"].values)
    return out


def _predictor(model, feats: list[str]) -> Predictor:
    return Predictor(model, {"features": list(feats)})


def run_stream(samples: list[dict], pred: Predictor, cap: float) -> list[dict]:
    """Jalankan sampel lewat featurizer -> predictor -> smoother (persis jalur live)."""
    fz = WindowFeaturizer(WINDOW_S, HOP_S, since_motion_cap=cap)
    sm = Smoother(n=SMOOTH_N, min_conf=SMOOTH_CONF)
    out = []
    for s in samples:
        f = fz.push(s)
        if f is None:
            continue
        p = pred.predict(f)
        stable = sm.update(p)
        out.append({"ts": f["ts_end"], "last_motion": fz._last_motion, "pred": None if p is None else p.label,
                    "conf": math.nan if p is None else p.confidence, "stable": stable})
    return out


def df_to_samples(d: pd.DataFrame, t_shift: float = 0.0) -> list[dict]:
    return [{"ts": r.ts + t_shift, "t": r.t, "h": r.h, "ldr_raw": r.ldr_raw, "pir": r.pir, "ir_raw": r.ir_raw}
            for r in d.itertuples(index=False)]


def splice(a: pd.DataFrame, b: pd.DataFrame, tail_s: float = TAIL_S, head_s: float = HEAD_S):
    """Ekor `a` + kepala `b`, sumbu waktu b disambung (1 s setelah sampel terakhir a).
    Return (samples, ts_splice)."""
    ta = a[a["ts"] >= a["ts"].iloc[-1] - tail_s]
    hb = b[b["ts"] <= b["ts"].iloc[0] + head_s]
    t_splice = float(ta["ts"].iloc[-1]) + 1.0
    shift = t_splice - float(hb["ts"].iloc[0])
    return df_to_samples(ta) + df_to_samples(hb, shift), t_splice


def latency(trace: list[dict], t_splice: float, old: str, new: str) -> dict:
    pre = [r for r in trace if r["ts"] < t_splice]
    post = [r for r in trace if r["ts"] >= t_splice]
    hit = next((r for r in post if r["stable"] == new), None)
    lat = None if hit is None else float(hit["ts"] - t_splice)
    # gerak terakhir (PIR=1) setelah titik sambung, sebelum label baru tercapai
    lm = hit["last_motion"] if hit else None
    lat_motion = (float(hit["ts"] - lm) if hit and lm is not None and lm >= t_splice else lat)
    held = float(np.mean([r["stable"] == new for r in post if r["ts"] >= hit["ts"]])) if hit else 0.0
    return {
        "pre_splice_stable": pre[-1]["stable"] if pre else None,
        "pre_splice_ok": bool(pre and pre[-1]["stable"] == old),
        "latency_s": lat,
        "latency_from_last_motion_s": lat_motion,
        "reached": hit is not None,
        "within_target": lat is not None and lat <= LATENCY_TARGET_S,
        "held_after_reach": held,
        "post_labels": pd.Series([r["stable"] for r in post]).value_counts().to_dict(),
    }


def evaluate_config(cfg_name: str, data: pd.DataFrame, untrimmed: pd.DataFrame, sessions_full: dict,
                    models: dict) -> dict:
    """Semua metrik satu konfigurasi untuk semua model."""
    cfg = CONFIGS[cfg_name]
    feats, cap = cfg["features"], cfg["cap"]
    fold = fit_fold_models(data, feats, models)
    nums = [int(k) for k in sorted(data["session_num"].unique())]
    res = {}
    for name in models:
        loso_f1, conf_all, replay_f1 = [], [], []
        replay_sess, still = {}, {"n": 0, "correct": 0}
        for k in nums:
            m = fold[(name, k)]
            te = data[data["session_num"] == k]
            loso_f1.append(float(f1_score(te["label"], m.predict(te[feats].values), average="macro")))
            conf_all.extend(m.predict_proba(te[feats].values).max(axis=1).tolist())
            # orang diam: window berpenghuni tanpa gerak di dalam window
            st = te[te["label"].isin(["NYAMAN", "GERAH"]) & (te["pir_ratio"] == 0)]
            if len(st):
                still["n"] += len(st)
                still["correct"] += int((m.predict(st[feats].values) == st["label"].values).sum())
            ut = untrimmed[untrimmed["session_num"] == k]
            replay_f1.append(float(f1_score(ut["label"], m.predict(ut[feats].values), average="macro")))
            pred = _predictor(m, feats)
            for sid, d in sessions_full.items():
                if int(sid[1:3]) != k:
                    continue
                lbl = sid.split("_")[1]
                tr = run_stream(df_to_samples(d), pred, cap)
                t0 = float(d["ts"].iloc[0])
                hit = next((r for r in tr if r["stable"] == lbl), None)
                replay_sess[sid] = {
                    "window_accuracy": float(np.mean([r["pred"] == lbl for r in tr])),
                    "smoothed_accuracy": float(np.mean([r["stable"] == lbl for r in tr])),
                    "first_correct_s": None if hit is None else float(hit["ts"] - t0),
                }
        conf = np.asarray(conf_all)
        res[name] = {
            "loso_f1_mean": float(np.mean(loso_f1)), "loso_f1_std": float(np.std(loso_f1)),
            "replay_f1_mean": float(np.mean(replay_f1)), "replay_f1_std": float(np.std(replay_f1)),
            "replay_min_session_smoothed_acc": float(min(v["smoothed_accuracy"] for v in replay_sess.values())),
            "replay_sessions": replay_sess,
            "conf_median": float(np.median(conf)),
            "conf_pct_ge_060": float(100 * np.mean(conf >= SMOOTH_CONF)),
            "conf_pct_degenerate": float(100 * np.mean(conf >= DEGENERATE_PROBA)),
            "still_windows": still,
        }
    # latensi transisi (splice sesi real, evaluasi saja)
    for name in models:
        rows = []
        for k in nums:
            pred = _predictor(fold[(name, k)], feats)
            by_label = {sid.split("_")[1]: d for sid, d in sessions_full.items() if int(sid[1:3]) == k}
            for old, new in TRANSITIONS:
                samples, t_sp = splice(by_label[old], by_label[new])
                tr = run_stream(samples, pred, cap)
                rows.append({"session_num": k, "from": old, "to": new, **latency(tr, t_sp, old, new)})
        lats = [r["latency_s"] for r in rows if r["latency_s"] is not None]
        res[name]["transitions"] = rows
        res[name]["latency_n_within_target"] = int(sum(r["within_target"] for r in rows))
        res[name]["latency_n_reached"] = int(sum(r["reached"] for r in rows))
        res[name]["latency_n_total"] = len(rows)
        res[name]["latency_median_s"] = float(np.median(lats)) if lats else None
        res[name]["latency_max_s"] = float(max(lats)) if lats else None
    return {"config": cfg_name, "cap": cap, "features": feats, "desc": cfg["desc"], "models": res}


def selection_key(r: dict) -> tuple:
    """Urutan prioritas (lebih besar = lebih baik):
    1. jumlah transisi dengan latensi <= 30 s
    2. replay: akurasi ter-smoothing sesi terburuk (dibulatkan 0.05) lalu F1 replay (0.01)
    3. confidence sehat: tidak didominasi proba 0/1 (persen proba >= 0.999 < 90%)
    4. macro-F1 LOSO."""
    return (
        r["latency_n_within_target"],
        round(round(r["replay_min_session_smoothed_acc"] / 0.05) * 0.05, 2),
        round(r["replay_f1_mean"], 2),
        r["conf_pct_degenerate"] < 90.0,
        round(r["loso_f1_mean"], 4),
    )


def choose(results: dict) -> tuple[str, str, str]:
    cands = [(selection_key(r), c, n) for c, cr in results.items() for n, r in cr["models"].items()]
    cands.sort(reverse=True)
    key, cfg, name = cands[0]
    reason = (f"Kunci seleksi (latensi<=30s, replay sesi terburuk, replay F1, confidence tidak 0/1, LOSO F1) "
              f"terbaik = {key} untuk konfigurasi {cfg} + {name}. Peringkat 5 teratas: "
              + "; ".join(f"{c}/{n} {k}" for k, c, n in cands[:5]))
    return cfg, name, reason

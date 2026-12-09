"""Pipeline training ENVIRASENSE (SPEC §4): collect -> clean -> label -> featurize
-> split per sesi -> modeling -> evaluasi -> export.

Jalankan dari root repo:
    .venv/Scripts/python -m ml.train
    python ml/train.py

Output:
    data/processed/features.csv           tabel window (fitur + session_id + label)
    ml/models/model.joblib, meta.json     model deploy (dibaca app/predictor.py)
    ml/reports/metrics.json               semua angka (sumber tunggal laporan)
    ml/reports/evaluation.md              ringkasan bahasa Indonesia
    ml/reports/*.png, *.csv               gambar & tabel pendukung

Fitur TIDAK diimplementasi ulang di sini: semua lewat app.features
(featurize_samples) supaya training dan live identik (anti train/serve skew).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # agar `python ml/train.py` juga jalan
    sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import joblib  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sklearn  # noqa: E402
from sklearn.base import clone  # noqa: E402
from sklearn.ensemble import RandomForestClassifier  # noqa: E402
from sklearn.inspection import permutation_importance  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import (  # noqa: E402
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold  # noqa: E402
from sklearn.neighbors import KNeighborsClassifier  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from sklearn.tree import DecisionTreeClassifier, export_text  # noqa: E402

import app.features as app_features  # noqa: E402
from app.features import FEATURE_NAMES, HOP_S, WINDOW_S, featurize_samples  # noqa: E402
from ml import feature_selection as fsel  # noqa: E402

# ----------------------------------------------------------------- konstanta
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_CSV = ROOT / "data" / "processed" / "features.csv"
MODELS_DIR = ROOT / "ml" / "models"
REPORTS_DIR = ROOT / "ml" / "reports"

SEED = 42
TRIM_S = 30.0  # SPEC §4.1: buang 30 s awal & akhir sesi (transisi)
LABELS = ["KOSONG", "BOROS", "NYAMAN", "GERAH"]
CREATED = "2026-12-04"
HOLDOUT_TRAIN = (1, 2)
HOLDOUT_TEST = (3,)
# Batas fisik DHT11 (+ margin). Di luar ini = error sensor -> NaN.
T_RANGE = (0.0, 60.0)
H_RANGE = (5.0, 100.0)
RAW_COLS = ["ts_pc", "session_id", "label", "seq", "ms", "t", "h", "ldr_raw", "pir", "ir_raw"]
TH_FEATURES = ["t_mean", "h_mean", "t_slope", "h_slope", "heat_index"]
KEY_FEATURES = ["t_mean", "h_mean", "ldr_dark_ratio", "pir_ratio", "ir_ratio", "secs_since_motion"]
MOTION_LIGHT_FEATURES = ["ldr_dark_ratio", "pir_ratio", "pir_edges", "secs_since_motion"]


def feature_sets(feats: list[str]) -> dict:
    """Subset ablation relatif terhadap fitur konfigurasi terpilih."""
    return {
        f"semua_{len(feats)}": list(feats),
        "tanpa_suhu_lembap": [f for f in feats if f not in TH_FEATURES],
        "hanya_suhu_lembap": [f for f in feats if f in TH_FEATURES],
        "hanya_ldr_pir": [f for f in feats if f in MOTION_LIGHT_FEATURES],
    }
# Urutan preferensi saat skor seri (lihat select_best): RF memberi probabilitas
# bertingkat (berguna untuk ambang confidence Smoother 0.60) dan tidak butuh scaling;
# DT tunggal memberi proba 0/1 sehingga ambang confidence tidak bermakna.
TIE_PREFERENCE = ["RandomForest", "LogisticRegression", "KNN", "DecisionTree"]
TIE_TOL = 0.005
SESSION_RE = re.compile(r"^S(\d+)_([A-Z]+)_(\d{8})-(\d{4})$")


def rel(p: Path) -> str:
    """Path relatif dari root repo (untuk json/laporan)."""
    return Path(p).resolve().relative_to(ROOT).as_posix()


# ----------------------------------------------------------------- collect
def parse_session_id(session_id: str) -> dict:
    """S01_NYAMAN_20261204-1137 -> {num: 1, label: NYAMAN, date, hhmm}."""
    m = SESSION_RE.match(session_id)
    if not m:
        raise ValueError(f"session_id tidak sesuai format: {session_id}")
    return {"num": int(m.group(1)), "label": m.group(2), "date": m.group(3), "hhmm": m.group(4)}


def list_raw_files(raw_dir: Path = RAW_DIR) -> list[Path]:
    return sorted(Path(raw_dir).glob("*.csv"))


def read_raw(path: Path) -> pd.DataFrame:
    """Baca CSV raw (baris komentar '#' diabaikan). Kolom wajib SPEC §4.1."""
    df = pd.read_csv(path, comment="#")
    missing = [c for c in RAW_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"{path.name}: kolom hilang {missing}")
    return df[RAW_COLS].copy()


# ----------------------------------------------------------------- clean
def clean_session(df: pd.DataFrame, file_label: str, trim_s: float = TRIM_S) -> tuple[pd.DataFrame, dict]:
    """Bersihkan satu sesi. Return (df_bersih, statistik langkah demi langkah)."""
    st = {"rows_raw": int(len(df)), "nan_cells_raw": int(df.isna().sum().sum())}
    d = df.copy()
    for c in ["ts_pc", "seq", "ms", "t", "h", "ldr_raw", "pir", "ir_raw"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")

    n = len(d)
    d = d[d["ts_pc"].notna()]
    st["drop_ts_nan"] = n - len(d)

    n = len(d)
    d = d[d["label"].astype(str) == file_label]
    st["drop_label_mismatch"] = n - len(d)

    n = len(d)
    d = d.drop_duplicates(subset=["seq"], keep="first").drop_duplicates(subset=["ts_pc"], keep="first")
    st["drop_duplicate"] = n - len(d)

    n = len(d)
    ok_digital = d["ldr_raw"].between(0, 4095) & d["pir"].isin([0, 1]) & d["ir_raw"].isin([0, 1])
    d = d[ok_digital]
    st["drop_digital_invalid"] = n - len(d)

    # Urut menurut seq (jam perangkat, monoton). Jam PC (ts_pc) bisa melompat mundur
    # (sinkronisasi NTP); waktu analisis memakai jam perangkat `ms` bila konsisten.
    d = d.sort_values("seq").reset_index(drop=True)
    st["ts_pc_backward_steps"] = int((d["ts_pc"].diff() < 0).sum())
    st["ts_pc_start"] = float(d["ts_pc"].min()) if len(d) else math.nan
    ms_ok = len(d) > 1 and bool((d["ms"].diff().dropna() > 0).all())
    st["time_source"] = "ms_device" if ms_ok else "ts_pc"
    if ms_ok:
        d["ts"] = d["ts_pc"].iloc[0] + (d["ms"] - d["ms"].iloc[0]) / 1000.0
    else:
        d["ts"] = d["ts_pc"]
        d = d.sort_values("ts").reset_index(drop=True)
    t_bad = d["t"].notna() & ~d["t"].between(*T_RANGE)
    h_bad = d["h"].notna() & ~d["h"].between(*H_RANGE)
    d.loc[t_bad, "t"] = np.nan
    d.loc[h_bad, "h"] = np.nan
    st["th_out_of_range_to_nan"] = int(t_bad.sum() + h_bad.sum())
    st["th_nan_after_clean"] = int(d["t"].isna().sum() + d["h"].isna().sum())

    # verifikasi kontinuitas (sebelum trim)
    seq_diff = d["seq"].diff().dropna()
    dt = d["ts"].diff().dropna()
    st["seq_gaps"] = int((seq_diff > 1).sum())
    st["seq_missing"] = int((seq_diff[seq_diff > 1] - 1).sum())
    st["seq_resets"] = int((seq_diff <= 0).sum())
    st["dt_median_s"] = round(float(dt.median()), 3) if len(dt) else math.nan
    st["dt_max_s"] = round(float(dt.max()), 3) if len(dt) else math.nan
    st["duration_s"] = round(float(d["ts"].iloc[-1] - d["ts"].iloc[0]), 1) if len(d) else 0.0

    # trim transisi
    if len(d) and trim_s > 0:
        t0, t1 = d["ts"].iloc[0] + trim_s, d["ts"].iloc[-1] - trim_s
        n = len(d)
        d = d[(d["ts"] >= t0) & (d["ts"] <= t1)].reset_index(drop=True)
        st["drop_trim"] = n - len(d)
    else:
        st["drop_trim"] = 0
    st["rows_clean"] = int(len(d))
    return d, st


def session_summary(session_id: str, d: pd.DataFrame, st: dict) -> dict:
    """Baris tabel verifikasi per sesi (setelah clean)."""
    info = parse_session_id(session_id)
    start = datetime.fromtimestamp(st["ts_pc_start"]) if not math.isnan(st["ts_pc_start"]) else None
    return {
        "session_id": session_id,
        "session_num": info["num"],
        "label": info["label"],
        "start_local": start.strftime("%H:%M") if start else "",
        **st,
        "t_mean": round(float(d["t"].mean()), 2),
        "h_mean": round(float(d["h"].mean()), 2),
        "ldr_dark_mean": round(float((d["ldr_raw"] >= 2048).mean()), 3),
        "pir_mean": round(float(d["pir"].mean()), 3),
        "ir_obj_mean": round(float((d["ir_raw"] == 0).mean()), 3),  # active-LOW
    }


# ----------------------------------------------------------------- featurize
def to_samples(d: pd.DataFrame) -> list[dict]:
    """DataFrame bersih -> list sample dict yang diterima app.features."""
    return [
        {"ts": r.ts, "t": r.t, "h": r.h, "ldr_raw": r.ldr_raw, "pir": r.pir, "ir_raw": r.ir_raw}
        for r in d.itertuples(index=False)
    ]


def featurize_session(d: pd.DataFrame, session_id: str, cap: float | None = None) -> pd.DataFrame:
    """Window fitur satu sesi via app.features.featurize_samples (featurizer baru per sesi).
    `cap` = cap secs_since_motion (None = konstanta app.features.SINCE_MOTION_CAP)."""
    feats = featurize_samples(to_samples(d), WINDOW_S, HOP_S, since_motion_cap=cap)
    out = pd.DataFrame(feats)
    if out.empty:
        return out
    info = parse_session_id(session_id)
    out = out[list(FEATURE_NAMES) + ["ts_end"]].copy()
    out.insert(0, "session_id", session_id)
    out.insert(1, "session_num", info["num"])
    out.insert(2, "label", info["label"])
    return out


def build_dataset(raw_dir: Path = RAW_DIR, cap: float | None = None
                  ) -> tuple[pd.DataFrame, list[dict], pd.DataFrame, dict]:
    """Semua sesi -> (tabel window training [trim 30 s], tabel verifikasi,
    tabel window TANPA trim untuk uji replay mirip live, {session_id: df bersih tanpa trim})."""
    frames, verif, untrimmed, full = [], [], [], {}
    for path in list_raw_files(raw_dir):
        sid = path.stem
        info = parse_session_id(sid)
        raw = read_raw(path)
        ids = set(raw["session_id"].astype(str).unique())
        if ids != {sid}:
            raise ValueError(f"{path.name}: session_id di isi file {ids} != nama file")
        d, st = clean_session(raw, info["label"])
        d_full, _ = clean_session(raw, info["label"], trim_s=0.0)
        full[sid] = d_full
        untrimmed.append(featurize_session(d_full, sid, cap).dropna(subset=list(FEATURE_NAMES)))
        fw = featurize_session(d, sid, cap)
        n_win = len(fw)
        fw = fw.dropna(subset=list(FEATURE_NAMES))
        st["windows"] = n_win
        st["windows_nan_dropped"] = n_win - len(fw)
        verif.append(session_summary(sid, d, st))
        frames.append(fw)
    data = pd.concat(frames, ignore_index=True)
    return data, verif, pd.concat(untrimmed, ignore_index=True), full


# ----------------------------------------------------------------- model
def make_models(seed: int = SEED) -> dict:
    """4 model, hyperparameter ringan & tetap (tanpa tuning)."""
    return {
        "DecisionTree": DecisionTreeClassifier(max_depth=5, min_samples_leaf=5, random_state=seed),
        "RandomForest": RandomForestClassifier(
            n_estimators=200, min_samples_leaf=2, random_state=seed, n_jobs=1
        ),
        "LogisticRegression": Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(C=1.0, max_iter=5000, random_state=seed)),
        ]),
        "KNN": Pipeline([
            ("scaler", StandardScaler()),
            ("clf", KNeighborsClassifier(n_neighbors=7)),
        ]),
    }


def score(y_true, y_pred) -> dict:
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision_macro": float(precision_score(y_true, y_pred, labels=LABELS, average="macro", zero_division=0)),
        "recall_macro": float(recall_score(y_true, y_pred, labels=LABELS, average="macro", zero_division=0)),
        "f1_macro": float(f1_score(y_true, y_pred, labels=LABELS, average="macro", zero_division=0)),
    }


def per_class(y_true, y_pred) -> dict:
    rep = classification_report(y_true, y_pred, labels=LABELS, output_dict=True, zero_division=0)
    return {k: {m: float(v) for m, v in rep[k].items()} for k in LABELS + ["macro avg", "weighted avg"]}


def fit_predict(est, X_tr, y_tr, X_te):
    m = clone(est).fit(X_tr, y_tr)
    return m, m.predict(X_te)


def mean_std(rows: list[dict]) -> tuple[dict, dict]:
    keys = rows[0].keys()
    mean = {k: float(np.mean([r[k] for r in rows])) for k in keys}
    std = {k: float(np.std([r[k] for r in rows], ddof=0)) for k in keys}
    return mean, std


def evaluate_loso(data: pd.DataFrame, feats: list[str], models: dict) -> dict:
    """Leave-one-session-number-out: tiap fold test = S0k (4 kelas), train = 2 nomor lain."""
    nums = sorted(data["session_num"].unique())
    res = {}
    for name, est in models.items():
        folds, y_all, p_all = [], [], []
        for k in nums:
            tr, te = data["session_num"] != k, data["session_num"] == k
            _, pred = fit_predict(est, data.loc[tr, feats].values, data.loc[tr, "label"].values,
                                  data.loc[te, feats].values)
            y = data.loc[te, "label"].values
            folds.append({"test_session_num": int(k), "n_train": int(tr.sum()), "n_test": int(te.sum()),
                          **score(y, pred),
                          "recall_per_class": {c: float(recall_score(y, pred, labels=[c], average="macro",
                                                                     zero_division=0)) for c in LABELS}})
            y_all.extend(y)
            p_all.extend(pred)
        mean, std = mean_std([{k: f[k] for k in ("accuracy", "precision_macro", "recall_macro", "f1_macro")}
                              for f in folds])
        res[name] = {
            "folds": folds, "mean": mean, "std": std,
            "pooled_confusion_matrix": confusion_matrix(y_all, p_all, labels=LABELS).tolist(),
            "pooled_per_class": per_class(y_all, p_all),
        }
    return res


def evaluate_loso_replay(data: pd.DataFrame, untrimmed: pd.DataFrame, feats: list[str],
                        models: dict) -> dict:
    """Uji tambahan mirip live: model fold LOSO (dilatih pada window ber-trim) diuji pada
    window sesi test TANPA trim 30 s (termasuk transisi orang keluar/masuk)."""
    res = {}
    for name, est in models.items():
        folds, per_session = [], {}
        for k in sorted(data["session_num"].unique()):
            tr = data["session_num"] != k
            m = clone(est).fit(data.loc[tr, feats].values, data.loc[tr, "label"].values)
            te = untrimmed[untrimmed["session_num"] == k]
            pred = m.predict(te[feats].values)
            folds.append({"test_session_num": int(k), "n_test": int(len(te)), **score(te["label"].values, pred)})
            for sid, idx in te.groupby("session_id").groups.items():
                per_session[sid] = float((pred[te.index.get_indexer(idx)] == te.loc[idx, "label"].values).mean())
        mean, std = mean_std([{k: f[k] for k in ("accuracy", "precision_macro", "recall_macro", "f1_macro")}
                              for f in folds])
        res[name] = {"folds": folds, "mean": mean, "std": std, "accuracy_per_session": per_session}
    return res


def evaluate_holdout(data: pd.DataFrame, feats: list[str], models: dict) -> tuple[dict, dict]:
    """Train S01+S02, test S03 (semua kelas). Return (hasil, model terlatih)."""
    tr = data["session_num"].isin(HOLDOUT_TRAIN)
    te = data["session_num"].isin(HOLDOUT_TEST)
    res, fitted = {}, {}
    y = data.loc[te, "label"].values
    for name, est in models.items():
        m, pred = fit_predict(est, data.loc[tr, feats].values, data.loc[tr, "label"].values,
                              data.loc[te, feats].values)
        fitted[name] = m
        res[name] = {
            "n_train": int(tr.sum()), "n_test": int(te.sum()),
            **score(y, pred),
            "per_class": per_class(y, pred),
            "confusion_matrix": confusion_matrix(y, pred, labels=LABELS).tolist(),
        }
    return res, fitted


def evaluate_leaky_random(data: pd.DataFrame, feats: list[str], models: dict) -> dict:
    """PEMBANDING BOCOR: StratifiedKFold acak per baris (window overlap tersebar di train & test)."""
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    X, y = data[feats].values, data["label"].values
    res = {}
    for name, est in models.items():
        rows = []
        for tr, te in skf.split(X, y):
            _, pred = fit_predict(est, X[tr], y[tr], X[te])
            rows.append(score(y[te], pred))
        mean, std = mean_std(rows)
        res[name] = {"mean": mean, "std": std}
    return res


def select_best(loso: dict) -> tuple[str, str]:
    """Pilih model: LOSO mean macro-F1 tertinggi; seri (selisih <= TIE_TOL) -> std
    terkecil, lalu TIE_PREFERENCE."""
    best_f1 = max(r["mean"]["f1_macro"] for r in loso.values())
    tied = [n for n, r in loso.items() if best_f1 - r["mean"]["f1_macro"] <= TIE_TOL]
    min_std = min(loso[n]["std"]["f1_macro"] for n in tied)
    tied2 = [n for n in tied if loso[n]["std"]["f1_macro"] - min_std <= TIE_TOL]
    best = sorted(tied2, key=TIE_PREFERENCE.index)[0]
    reason = (f"LOSO mean macro-F1 tertinggi = {best_f1:.4f}; kandidat seri (toleransi {TIE_TOL}): "
              f"{tied}; setelah std terkecil: {tied2}; urutan preferensi seri: {TIE_PREFERENCE}")
    return best, reason


# ----------------------------------------------------------------- analisis
def feature_stats_by_session(data: pd.DataFrame) -> pd.DataFrame:
    """min/mean/max tiap fitur per kelas per sesi (bukti variasi lintas sesi)."""
    g = data.groupby(["label", "session_num"])[list(FEATURE_NAMES)]
    st = g.agg(["min", "mean", "max"])
    st.columns = [f"{f}_{s}" for f, s in st.columns]
    st = st.reset_index()
    st["label"] = pd.Categorical(st["label"], LABELS, ordered=True)
    return st.sort_values(["label", "session_num"]).reset_index(drop=True)


def single_feature_auc(data: pd.DataFrame) -> dict:
    """AUC satu fitur (one-vs-rest) per kelas, arah dibuat >= 0.5.
    AUC = 1.0 berarti SATU ambang pada satu fitur memisahkan kelas itu sempurna."""
    out = {}
    for c in LABELS:
        y = (data["label"] == c).astype(int).values
        row = {}
        for f in FEATURE_NAMES:
            x = data[f].values
            a = float(roc_auc_score(y, x)) if np.nanstd(x) > 0 else 0.5
            row[f] = max(a, 1 - a)
        out[c] = row
    return out


def correlation_pairs(data: pd.DataFrame, thr: float = 0.9) -> tuple[pd.DataFrame, list[dict]]:
    corr = data[list(FEATURE_NAMES)].corr()
    pairs = []
    names = list(FEATURE_NAMES)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            v = corr.loc[a, b]
            if not np.isnan(v) and abs(v) >= thr:
                pairs.append({"a": a, "b": b, "r": float(v)})
    return corr, pairs


def importances(data: pd.DataFrame, models_ho: dict, feats: list[str]) -> dict:
    """Importance impurity (RF & DT, holdout-train) + permutation importance RF di test S03."""
    te = data["session_num"].isin(HOLDOUT_TEST)
    rf, dt = models_ho["RandomForest"], models_ho["DecisionTree"]
    perm = permutation_importance(rf, data.loc[te, feats].values, data.loc[te, "label"].values,
                                  scoring="f1_macro", n_repeats=20, random_state=SEED, n_jobs=1)
    return {
        "rf_impurity": dict(zip(feats, map(float, rf.feature_importances_))),
        "dt_impurity": dict(zip(feats, map(float, dt.feature_importances_))),
        "rf_permutation_holdout_mean": dict(zip(feats, map(float, perm.importances_mean))),
        "rf_permutation_holdout_std": dict(zip(feats, map(float, perm.importances_std))),
    }


def run_ablation(data: pd.DataFrame, models: dict, feats_all: list[str]) -> dict:
    """LOSO + holdout untuk tiap subset fitur."""
    out = {}
    for set_name, feats in feature_sets(feats_all).items():
        lo = evaluate_loso(data, feats, models)
        ho, _ = evaluate_holdout(data, feats, models)
        out[set_name] = {
            "features": feats,
            "models": {
                n: {
                    "loso_f1_mean": lo[n]["mean"]["f1_macro"],
                    "loso_f1_std": lo[n]["std"]["f1_macro"],
                    "loso_acc_mean": lo[n]["mean"]["accuracy"],
                    "loso_recall_per_class": {c: lo[n]["pooled_per_class"][c]["recall"] for c in LABELS},
                    "loso_pooled_confusion_matrix": lo[n]["pooled_confusion_matrix"],
                    "holdout_f1": ho[n]["f1_macro"],
                    "holdout_acc": ho[n]["accuracy"],
                }
                for n in models
            },
        }
    return out


def shallow_tree_baseline(data: pd.DataFrame, feats: list[str]) -> dict:
    """Pohon kedalaman 2 (maks 3 ambang) = 'aturan sesederhana mungkin'. LOSO + aturan teks."""
    tree = DecisionTreeClassifier(max_depth=2, random_state=SEED)
    lo = evaluate_loso(data, feats, {"DT_depth2": tree})["DT_depth2"]
    full = clone(tree).fit(data[feats].values, data["label"].values)
    return {
        "loso_mean": lo["mean"], "loso_std": lo["std"],
        "loso_folds": [{k: f[k] for k in ("test_session_num", "accuracy", "f1_macro")} for f in lo["folds"]],
        "loso_pooled_confusion_matrix": lo["pooled_confusion_matrix"],
        "rules_all_data": export_text(full, feature_names=list(feats), decimals=3),
    }


def three_rule_accuracy(data: pd.DataFrame, cap: float, h_thr: float = 54.787) -> float | None:
    """Akurasi aturan 3 ambang tetap (dari pohon kedalaman 2 baseline A) pada seluruh window:
    gerak dalam `cap` s -> NYAMAN/GERAH menurut h_mean, selain itu KOSONG/BOROS menurut LDR.
    Hanya untuk analisis separabilitas (in-sample), tidak dipakai untuk aktuator."""
    if "secs_since_motion" not in data:
        return None
    moving = data["secs_since_motion"] < cap - 0.5
    pred = np.where(moving, np.where(data["h_mean"] <= h_thr, "NYAMAN", "GERAH"),
                    np.where(data["ldr_dark_ratio"] > 0.5, "KOSONG", "BOROS"))
    return float((pred == data["label"].values).mean())


def th_only_transfer(data: pd.DataFrame) -> dict:
    """Model hanya-T/H (RF) dilatih pada sesi berpenghuni (NYAMAN/GERAH), lalu diterapkan
    ke sesi KOSONG/BOROS: menunjukkan T/H mencerminkan kondisi ruang/waktu rekam, bukan
    keberadaan orang."""
    act = data["label"].isin(["NYAMAN", "GERAH"])
    rf = RandomForestClassifier(n_estimators=200, min_samples_leaf=2, random_state=SEED, n_jobs=1)
    rf.fit(data.loc[act, TH_FEATURES].values, data.loc[act, "label"].values)
    out = {}
    for sid, g in data[~act].groupby("session_id"):
        pred = rf.predict(g[TH_FEATURES].values)
        vc = pd.Series(pred).value_counts(normalize=True)
        out[sid] = {c: float(vc.get(c, 0.0)) for c in ["NYAMAN", "GERAH"]}
    return out


# ----------------------------------------------------------------- figur
def _save(fig, name: str) -> str:
    p = REPORTS_DIR / name
    fig.savefig(p, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return rel(p)


def plot_confusion(cm: list, model: str, title_extra: str) -> str:
    cm = np.asarray(cm, dtype=float)
    norm = cm / np.clip(cm.sum(axis=1, keepdims=True), 1, None)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, mat, fmt, ttl in [(axes[0], cm, "{:.0f}", "Jumlah window"), (axes[1], norm, "{:.2f}", "Ternormalisasi per kelas asli")]:
        ax.imshow(mat, cmap="Blues", vmin=0, vmax=mat.max() if mat.max() > 0 else 1)
        ax.set_xticks(range(len(LABELS)), LABELS)
        ax.set_yticks(range(len(LABELS)), LABELS)
        ax.set_xlabel("Prediksi")
        ax.set_ylabel("Label asli")
        ax.set_title(ttl)
        for i in range(len(LABELS)):
            for j in range(len(LABELS)):
                ax.text(j, i, fmt.format(mat[i, j]), ha="center", va="center",
                        color="white" if mat[i, j] > mat.max() / 2 else "black")
    fig.suptitle(f"Confusion matrix {model} ({title_extra})")
    fig.tight_layout()
    return _save(fig, f"confusion_matrix_{model}.png")


def plot_importance(imp: dict) -> list[str]:
    paths = []
    names = list(imp["rf_impurity"])
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    order = np.argsort([imp["rf_impurity"][n] for n in names])
    axes[0].barh([names[i] for i in order], [imp["rf_impurity"][names[i]] for i in order], color="tab:green")
    axes[0].set_title("RF: impurity importance (train S01+S02)")
    order = np.argsort([imp["rf_permutation_holdout_mean"][n] for n in names])
    axes[1].barh([names[i] for i in order], [imp["rf_permutation_holdout_mean"][names[i]] for i in order],
                 xerr=[imp["rf_permutation_holdout_std"][names[i]] for i in order], color="tab:orange")
    axes[1].set_title("RF: permutation importance (turun macro-F1, test S03)")
    fig.suptitle("Kepentingan fitur Random Forest")
    fig.tight_layout()
    paths.append(_save(fig, "feature_importance_rf.png"))

    fig, ax = plt.subplots(figsize=(6.5, 4.8))
    order = np.argsort([imp["dt_impurity"][n] for n in names])
    ax.barh([names[i] for i in order], [imp["dt_impurity"][names[i]] for i in order], color="tab:blue")
    ax.set_title("Decision Tree: impurity importance (train S01+S02)")
    fig.tight_layout()
    paths.append(_save(fig, "feature_importance_dt.png"))
    return paths


def plot_metrics_comparison(loso: dict) -> str:
    metrics = [("accuracy", "Accuracy"), ("precision_macro", "Precision (macro)"),
               ("recall_macro", "Recall (macro)"), ("f1_macro", "F1 (macro)")]
    names = list(loso)
    x = np.arange(len(names))
    w = 0.2
    fig, ax = plt.subplots(figsize=(10, 4.8))
    for i, (k, lbl) in enumerate(metrics):
        ax.bar(x + (i - 1.5) * w, [loso[n]["mean"][k] for n in names], w,
               yerr=[loso[n]["std"][k] for n in names], capsize=3, label=lbl)
    ax.set_xticks(x, names)
    lo = min(loso[n]["mean"][k] - loso[n]["std"][k] for n in names for k, _ in metrics)
    ax.set_ylim(max(0.0, lo - 0.05), 1.02)
    ax.set_ylabel("Skor (rata-rata 3 fold LOSO, error bar = std)")
    ax.set_title("Perbandingan model - leave-one-session-out (S01/S02/S03)")
    ax.legend(loc="lower right", fontsize=8)
    ax.grid(axis="y", alpha=0.3)
    return _save(fig, "metrics_comparison.png")


def plot_ablation(abl: dict) -> str:
    sets = list(abl)
    names = list(next(iter(abl.values()))["models"])
    x = np.arange(len(sets))
    w = 0.8 / len(names)
    fig, ax = plt.subplots(figsize=(11, 4.8))
    for i, n in enumerate(names):
        ax.bar(x + (i - (len(names) - 1) / 2) * w, [abl[s]["models"][n]["loso_f1_mean"] for s in sets], w,
               yerr=[abl[s]["models"][n]["loso_f1_std"] for s in sets], capsize=3, label=n)
    ax.set_xticks(x, [s.replace("_", " ") for s in sets])
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Macro-F1 LOSO (mean +/- std)")
    ax.set_title("Ablation subset fitur")
    ax.legend(fontsize=8, loc="lower left")
    ax.grid(axis="y", alpha=0.3)
    return _save(fig, "ablation.png")


def plot_feature_distribution(data: pd.DataFrame) -> str:
    nums = sorted(data["session_num"].unique())
    colors = {1: "tab:blue", 2: "tab:orange", 3: "tab:green"}
    fig, axes = plt.subplots(2, 3, figsize=(14, 7.5))
    w = 0.25
    for ax, f in zip(axes.ravel(), KEY_FEATURES):
        for j, k in enumerate(nums):
            vals = [data.loc[(data["label"] == c) & (data["session_num"] == k), f].values for c in LABELS]
            pos = np.arange(len(LABELS)) + (j - (len(nums) - 1) / 2) * w
            bp = ax.boxplot(vals, positions=pos, widths=w * 0.9, patch_artist=True, showfliers=True,
                            flierprops={"markersize": 2})
            for b in bp["boxes"]:
                b.set_facecolor(colors.get(k, "gray"))
                b.set_alpha(0.7)
        ax.set_xticks(range(len(LABELS)), LABELS)
        ax.set_title(f)
        ax.grid(axis="y", alpha=0.3)
    handles = [plt.Rectangle((0, 0), 1, 1, color=colors.get(k, "gray"), alpha=0.7) for k in nums]
    fig.legend(handles, [f"S{k:02d}" for k in nums], loc="upper right")
    fig.suptitle("Distribusi fitur kunci per kelas, warna = nomor sesi")
    fig.tight_layout(rect=(0, 0, 0.95, 0.96))
    return _save(fig, "feature_distribution.png")


def plot_correlation(corr: pd.DataFrame) -> str:
    fig, ax = plt.subplots(figsize=(8, 7))
    im = ax.imshow(corr.values, cmap="coolwarm", vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr)), corr.columns, rotation=60, ha="right")
    ax.set_yticks(range(len(corr)), corr.columns)
    for i in range(len(corr)):
        for j in range(len(corr)):
            v = corr.values[i, j]
            ax.text(j, i, "nan" if np.isnan(v) else f"{v:.2f}", ha="center", va="center", fontsize=7)
    fig.colorbar(im, ax=ax, fraction=0.046)
    ax.set_title("Korelasi Pearson antar fitur (semua window)")
    fig.tight_layout()
    return _save(fig, "feature_correlation.png")


def plot_feature_selection(res: dict) -> str:
    """Bar: LOSO F1, replay F1, dan % transisi <= 30 s per konfigurasi x model."""
    cfgs = list(res)
    names = list(next(iter(res.values()))["models"])
    panels = [("loso_f1_mean", "Macro-F1 LOSO"), ("replay_f1_mean", "Macro-F1 replay tanpa trim"),
              ("lat_pct", "% transisi <= 30 s (splice)")]
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    x = np.arange(len(cfgs))
    w = 0.8 / len(names)
    for ax, (key, ttl) in zip(axes, panels):
        for i, n in enumerate(names):
            if key == "lat_pct":
                vals = [100 * res[c]["models"][n]["latency_n_within_target"] / res[c]["models"][n]["latency_n_total"]
                        for c in cfgs]
            else:
                vals = [res[c]["models"][n][key] for c in cfgs]
            ax.bar(x + (i - (len(names) - 1) / 2) * w, vals, w, label=n)
        ax.set_xticks(x, [f"{c}: {res[c]['desc'].replace('secs_since_motion ', '')}" for c in cfgs], fontsize=7)
        ax.set_title(ttl)
        ax.grid(axis="y", alpha=0.3)
    axes[0].set_ylim(0, 1.05)
    axes[1].set_ylim(0, 1.05)
    axes[2].set_ylim(0, 105)
    axes[0].legend(fontsize=7, loc="lower left")
    fig.suptitle("Feature selection secs_since_motion (A = cap 600, B = cap 30, C = dibuang)")
    fig.tight_layout()
    return _save(fig, "feature_selection.png")


def plot_transition_latency(res: dict, model: str) -> str:
    """Latensi (s) tiap transisi splice untuk model terpilih, per konfigurasi; tak tercapai = batang abu."""
    cfgs = list(res)
    rows = res[cfgs[0]]["models"][model]["transitions"]
    labels = [f"S0{r['session_num']} {r['from']}->{r['to']}" for r in rows]
    fig, ax = plt.subplots(figsize=(12, 5.5))
    y = np.arange(len(labels))
    h = 0.8 / len(cfgs)
    cap_plot = fsel.HEAD_S
    for i, c in enumerate(cfgs):
        tr = res[c]["models"][model]["transitions"]
        vals = [r["latency_s"] if r["latency_s"] is not None else cap_plot for r in tr]
        bars = ax.barh(y + (i - (len(cfgs) - 1) / 2) * h, vals, h, label=f"{c}")
        for b, r in zip(bars, tr):
            if r["latency_s"] is None:  # tidak tercapai: arsir, warna konfigurasi tetap
                b.set_alpha(0.3)
                b.set_hatch("//")
    ax.axvline(fsel.LATENCY_TARGET_S, color="red", ls="--", label="target 30 s")
    ax.set_yticks(y, labels, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel(f"Detik dari titik sambung sampai label ter-smoothing = label baru (arsir = tidak tercapai dalam {cap_plot:.0f} s)")
    ax.set_title(f"Latensi transisi {model} (SAMBUNGAN SESI REAL, evaluasi saja)")
    ax.legend(fontsize=8)
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    return _save(fig, "transition_latency.png")


# ----------------------------------------------------------------- export
def _json_default(o):
    """numpy scalar -> tipe Python (json)."""
    if isinstance(o, np.generic):
        return o.item()
    raise TypeError(f"tidak bisa diserialisasi: {type(o).__name__}")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    h.update(Path(p).read_bytes())
    return h.hexdigest()


def export_model(data: pd.DataFrame, best: str, models: dict, summary: dict, feats: list[str],
                 cap: float, config: str) -> dict:
    """Refit model terbaik pada SEMUA sesi -> model.joblib + meta.json."""
    feats = list(feats)
    model = clone(models[best]).fit(data[feats].values, data["label"].values)
    classes = [str(c) for c in model.classes_]
    assert sorted(classes) == sorted(LABELS), classes
    assert hasattr(model, "predict_proba")
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODELS_DIR / "model.joblib")
    meta = {
        "model_name": best,
        "features": feats,
        "labels": classes,
        "window_s": WINDOW_S,
        "hop_s": HOP_S,
        "trim_s": TRIM_S,
        "feature_config": config,
        "since_motion_cap": cap,
        "since_motion_used": "secs_since_motion" in feats,
        "impute": {f: round(float(data[f].median()), 6) + 0.0 for f in feats},
        "allow_nan": False,
        "sklearn_version": sklearn.__version__,
        "created": CREATED,
        "seed": SEED,
        "train_sessions": sorted(data["session_id"].unique().tolist()),
        "n_train_windows": int(len(data)),
        "dataset_file": rel(PROCESSED_CSV),
        "dataset_sha256": sha256_file(PROCESSED_CSV),
        "params": {k: (v if isinstance(v, (int, float, str, bool, type(None))) else str(v))
                   for k, v in model.get_params(deep=True).items()
                   if not hasattr(v, "fit")},
        "metrics": summary,
        "note": "Model deploy dilatih ulang pada 12 sesi. Angka di 'metrics' berasal dari evaluasi "
                "LOSO / holdout (model dilatih tanpa sesi test), bukan dari model deploy ini.",
    }
    (MODELS_DIR / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta


# ----------------------------------------------------------------- sanity
def sanity_check(data: pd.DataFrame, raw_file: Path, cap: float) -> dict:
    """Muat via Predictor (jalur yang sama dengan bridge/dashboard) lalu prediksi."""
    from app.predictor import Predictor
    from app.simulation import load_raw_csv

    pred = Predictor.load(MODELS_DIR)
    assert pred is not None, "Predictor.load gagal"
    out = {"classes": pred.classes, "windows": []}
    for c in LABELS:
        row = data[data["label"] == c].iloc[len(data[data["label"] == c]) // 2]
        p = pred.predict(row.to_dict())
        out["windows"].append({"session_id": row["session_id"], "label": c, "pred": p.label,
                               "confidence": round(p.confidence, 3)})
    # replay raw CSV tanpa trim (seperti mode simulasi)
    replay = {}
    for path in list_raw_files():
        samples = load_raw_csv(path)
        preds = [pred.predict(f) for f in featurize_samples(samples, since_motion_cap=cap)]
        preds = [p for p in preds if p is not None]
        labels = pd.Series([p.label for p in preds])
        replay[path.stem] = {
            "n_windows": len(preds),
            "majority": str(labels.mode().iloc[0]),
            "agree_with_session_label": float((labels == parse_session_id(path.stem)["label"]).mean()),
            "mean_confidence": float(np.mean([p.confidence for p in preds])),
        }
    out["replay_raw_all_sessions_in_sample"] = replay
    out["replay_file_checked"] = raw_file.stem
    return out


# ----------------------------------------------------------------- main
def check_serving_cap(cfg_cap: float, feats: list[str]) -> None:
    """Cap yang dipakai training harus sama dengan default featurizer live
    (bridge & dashboard memakai WindowFeaturizer() tanpa argumen)."""
    if "secs_since_motion" in feats and float(app_features.SINCE_MOTION_CAP) != float(cfg_cap):
        raise SystemExit(
            f"app.features.SINCE_MOTION_CAP = {app_features.SINCE_MOTION_CAP} tetapi konfigurasi terpilih "
            f"memakai cap {cfg_cap}. Samakan dulu agar training dan serving identik.")


def run_feature_selection(models: dict) -> tuple[dict, dict, str, str, str]:
    """Bandingkan konfigurasi A/B/C x 4 model. Return (hasil, dataset per konfigurasi,
    konfigurasi terpilih, model terpilih, alasan)."""
    results, datasets = {}, {}
    for c, cfg in fsel.CONFIGS.items():
        data, verif, untrimmed, full = build_dataset(cap=cfg["cap"])
        datasets[c] = (data, verif, untrimmed, full)
        results[c] = fsel.evaluate_config(c, data, untrimmed, full, models)
        print(f"konfigurasi {c} selesai")
    cfg, model, reason = fsel.choose(results)
    return results, datasets, cfg, model, reason


def main() -> dict:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_CSV.parent.mkdir(parents=True, exist_ok=True)
    np.random.seed(SEED)
    models = make_models()

    # 0. feature selection secs_since_motion (A/B/C) -> konfigurasi + model terpilih
    fs_results, datasets, cfg_name, best, reason = run_feature_selection(models)
    cfg = fsel.CONFIGS[cfg_name]
    feats, cap = list(cfg["features"]), float(cfg["cap"])
    check_serving_cap(cap, feats)

    # 1-3. collect, clean, label, featurize (konfigurasi terpilih)
    data, verif, untrimmed, _ = datasets[cfg_name]
    data.to_csv(PROCESSED_CSV, index=False, float_format="%.6g")
    n_rows_raw = sum(v["rows_raw"] for v in verif)
    n_rows_clean = sum(v["rows_clean"] for v in verif)
    class_dist = data["label"].value_counts().reindex(LABELS).fillna(0).astype(int)
    if len(data) < 150 or (class_dist > 0).sum() < 3:
        raise SystemExit("Dataset tidak memenuhi syarat (>=150 baris, >=3 kelas)")
    pd.DataFrame(verif).to_csv(REPORTS_DIR / "verification.csv", index=False)

    # 4-6. evaluasi (konfigurasi terpilih)
    loso = evaluate_loso(data, feats, models)
    holdout, fitted_ho = evaluate_holdout(data, feats, models)
    leaky = evaluate_leaky_random(data, feats, models)
    replay = evaluate_loso_replay(data, untrimmed, feats, models)
    loso_only_best, loso_only_reason = select_best(loso)

    # analisis
    corr, corr_pairs = correlation_pairs(data)
    imp = importances(data, fitted_ho, feats)
    auc = single_feature_auc(data)
    stats = feature_stats_by_session(data)
    stats.to_csv(REPORTS_DIR / "feature_stats_by_session.csv", index=False, float_format="%.4g")
    ablation = run_ablation(data, models, feats)
    data_a = datasets["A"][0]
    shallow = {"A_cap600_11fitur": shallow_tree_baseline(data_a, list(fsel.CONFIGS["A"]["features"])),
               "terpilih": shallow_tree_baseline(data, feats),
               "three_rule_accuracy_terpilih": three_rule_accuracy(data, cap)}
    transfer = th_only_transfer(data)

    # figur
    figures = []
    for n in models:
        figures.append(plot_confusion(holdout[n]["confusion_matrix"], n,
                                      f"konfigurasi {cfg_name}, train S01+S02, test S03"))
    figures += plot_importance(imp)
    figures.append(plot_metrics_comparison(loso))
    figures.append(plot_ablation(ablation))
    figures.append(plot_feature_distribution(data_a))
    figures.append(plot_correlation(corr))
    figures.append(plot_feature_selection(fs_results))
    figures.append(plot_transition_latency(fs_results, best))

    summary = {
        "evaluation": "LOSO (leave-one-session-number-out, 3 fold) + holdout (train S01+S02, test S03)",
        "feature_config": cfg_name,
        "loso_mean": loso[best]["mean"], "loso_std": loso[best]["std"],
        "holdout": {k: holdout[best][k] for k in ("accuracy", "precision_macro", "recall_macro", "f1_macro")},
        "replay_f1_mean": fs_results[cfg_name]["models"][best]["replay_f1_mean"],
        "transition_latency_median_s": fs_results[cfg_name]["models"][best]["latency_median_s"],
        "transition_latency_max_s": fs_results[cfg_name]["models"][best]["latency_max_s"],
        "transitions_within_30s": f"{fs_results[cfg_name]['models'][best]['latency_n_within_target']}/"
                                  f"{fs_results[cfg_name]['models'][best]['latency_n_total']}",
    }

    metrics = {
        "created": CREATED,
        "sklearn_version": sklearn.__version__,
        "pandas_version": pd.__version__,
        "seed": SEED,
        "config": {"window_s": WINDOW_S, "hop_s": HOP_S, "trim_s": TRIM_S, "labels": LABELS,
                   "feature_config": cfg_name, "since_motion_cap": cap,
                   "features": feats, "holdout_train_sessions": list(HOLDOUT_TRAIN),
                   "holdout_test_sessions": list(HOLDOUT_TEST),
                   "models": {n: str(m) for n, m in models.items()}},
        "dataset": {
            "raw_files": len(verif),
            "raw_rows_total": n_rows_raw,
            "clean_rows_total": n_rows_clean,
            "windows_total": int(len(data)),
            "class_distribution": {c: int(class_dist[c]) for c in LABELS},
            "class_distribution_pct": {c: round(100 * class_dist[c] / len(data), 2) for c in LABELS},
            "processed_csv": rel(PROCESSED_CSV),
            "processed_sha256": sha256_file(PROCESSED_CSV),
        },
        "verification": verif,
        "secs_since_motion_selection": {
            "configs": {c: {"cap": r["cap"], "features": r["features"], "desc": r["desc"]}
                        for c, r in fs_results.items()},
            "transitions": [f"{a}->{b}" for a, b in fsel.TRANSITIONS],
            "splice_tail_s": fsel.TAIL_S, "splice_head_s": fsel.HEAD_S,
            "latency_target_s": fsel.LATENCY_TARGET_S,
            "smoother": {"n": fsel.SMOOTH_N, "min_conf": fsel.SMOOTH_CONF},
            "note": "Splice = sambungan sesi real untuk EVALUASI saja, tidak dipakai training.",
            "results": {c: r["models"] for c, r in fs_results.items()},
            "chosen_config": cfg_name,
            "chosen_model": best,
            "reason": reason,
        },
        "loso": loso,
        "holdout": holdout,
        "loso_replay_untrimmed": replay,
        "leaky_random_split_DO_NOT_REPORT_AS_HEADLINE": leaky,
        "best_model": best,
        "selection_reason": reason,
        "loso_only_best": {"model": loso_only_best, "reason": loso_only_reason},
        "feature_selection": {
            "correlation_pairs_abs_ge_0.9": corr_pairs,
            "importance": imp,
            "single_feature_auc_ovr": auc,
            "decision": f"Konfigurasi {cfg_name}: {cfg['desc']} (lihat evaluation.md).",
        },
        "ablation": ablation,
        "shallow_tree_depth2": shallow,
        "th_only_model_on_unoccupied_sessions": transfer,
        "figures": figures,
    }

    # 7. export + 9. sanity
    meta = export_model(data, best, models, summary, feats, cap, cfg_name)
    metrics["export"] = {"model": rel(MODELS_DIR / "model.joblib"), "meta": rel(MODELS_DIR / "meta.json"),
                         "model_name": meta["model_name"], "labels": meta["labels"],
                         "features": meta["features"], "since_motion_cap": cap}
    metrics["sanity"] = sanity_check(data, RAW_DIR / "S03_GERAH_20261204-1753.csv", app_features.SINCE_MOTION_CAP)
    (REPORTS_DIR / "metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False, default=_json_default), encoding="utf-8")

    from ml.report import write_evaluation_md  # noqa: E402

    write_evaluation_md(metrics, stats, REPORTS_DIR / "evaluation.md")
    print_summary(metrics)
    return metrics


def print_summary(m: dict) -> None:
    d = m["dataset"]
    print(f"raw rows {d['raw_rows_total']} -> clean {d['clean_rows_total']} -> windows {d['windows_total']}")
    print("distribusi:", d["class_distribution"])
    print("LOSO mean macro-F1 / holdout macro-F1:")
    for n in m["loso"]:
        lo, ho = m["loso"][n], m["holdout"][n]
        print(f"  {n:20s} LOSO acc {lo['mean']['accuracy']:.4f} F1 {lo['mean']['f1_macro']:.4f}"
              f"+/-{lo['std']['f1_macro']:.4f} | holdout acc {ho['accuracy']:.4f} F1 {ho['f1_macro']:.4f}")
    print("konfigurasi:", m["config"]["feature_config"], "| best:", m["best_model"])


if __name__ == "__main__":
    main()

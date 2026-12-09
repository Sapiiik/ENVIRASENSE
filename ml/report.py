"""Tulis ml/reports/evaluation.md dari metrics.json (semua angka berasal dari metrics).

Dipanggil oleh ml/train.py. Bisa juga dijalankan ulang tanpa training:
    .venv/Scripts/python -m ml.report
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

M_KEYS = [("accuracy", "Accuracy"), ("precision_macro", "Precision (macro)"),
          ("recall_macro", "Recall (macro)"), ("f1_macro", "F1 (macro)")]


def table(header: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def f3(x: float) -> str:
    return f"{x:.3f}"


def pm(mean: float, std: float) -> str:
    return f"{mean:.3f} ± {std:.3f}"


def cm_table(cm: list, labels: list[str]) -> str:
    rows = [[f"**{labels[i]}**"] + list(r) for i, r in enumerate(cm)]
    return table(["Asli \\ Prediksi"] + labels, rows)


def _fails(per_session: dict, thr: float = 0.95) -> list[str]:
    return [f"{s} ({v:.2f})" for s, v in per_session.items() if v < thr]


def write_evaluation_md(m: dict, stats: pd.DataFrame, path: Path) -> None:
    L = m["config"]["labels"]
    ds = m["dataset"]
    best = m["best_model"]
    ver = m["verification"]
    loso, ho, rep = m["loso"], m["holdout"], m["loso_replay_untrimmed"]
    leaky = m["leaky_random_split_DO_NOT_REPORT_AS_HEADLINE"]
    abl = m["ablation"]
    sh = m["shallow_tree_depth2"]
    fs = m["feature_selection"]
    imp = fs["importance"]
    feats = m["config"]["features"]
    s = []
    w = s.append

    w("# Evaluasi Model ENVIRASENSE AIoT\n")
    w(f"Dokumen ini dibuat otomatis oleh `ml/train.py` (tanggal {m['created']}, scikit-learn "
      f"{m['sklearn_version']}, pandas {m['pandas_version']}, seed {m['seed']}). Semua angka berasal dari "
      "`ml/reports/metrics.json`. Gambar ada di `ml/reports/`.\n")

    # ------------------------------------------------------------ 1 dataset
    w("## 1. Dataset\n")
    w(f"Data mentah berasal dari ESP32 fisik (DHT11, LDR, PIR, IR) yang direkam oleh `app/collect.py` pada 1 Hz. "
      f"Ada {ds['raw_files']} sesi (S01 sampai S03 untuk masing-masing dari 4 label). Satu file = satu sesi = satu "
      f"skenario yang diperagakan. Total {ds['raw_rows_total']} baris mentah, {ds['clean_rows_total']} baris setelah "
      f"cleaning dan pemotongan transisi, lalu {ds['windows_total']} baris window fitur di "
      f"`{ds['processed_csv']}`.\n")
    w("**Tabel verifikasi per sesi** (jam mulai = jam lokal PC; rata-rata dihitung setelah cleaning):\n")
    rows = [[v["session_id"], v["label"], v["start_local"], v["rows_raw"], v["nan_cells_raw"], v["drop_duplicate"],
             v["seq_gaps"], v["ts_pc_backward_steps"], v["duration_s"], v["rows_clean"], v["windows"],
             f"{v['t_mean']:.2f}", f"{v['h_mean']:.2f}", f"{v['ldr_dark_mean']:.2f}", f"{v['pir_mean']:.2f}",
             f"{v['ir_obj_mean']:.2f}"] for v in ver]
    w(table(["Sesi", "Label", "Mulai", "Baris raw", "NaN", "Duplikat", "Gap seq", "Jam PC mundur", "Durasi (s)",
             "Baris bersih", "Window", "T (°C)", "RH (%)", "LDR gelap", "PIR", "IR objek"], rows) + "\n")
    w("**Distribusi kelas (window):**\n")
    w(table(["Kelas", "Jumlah window", "Persen"],
            [[c, ds["class_distribution"][c], f"{ds['class_distribution_pct'][c]:.2f}%"] for c in L]) + "\n")
    w("Semua kelas seimbang (tidak ada kelas di bawah 15%). Syarat rubrik terpenuhi: ≥150 baris, ≥3 kelas, CSV "
      "berlabel.\n")

    # ------------------------------------------------------------ 2 metode
    w("## 2. Metode\n")
    w("1. **Collect.** Logger serial menyimpan `ts_pc, session_id, label, seq, ms, t, h, ldr_raw, pir, ir_raw`.")
    w("2. **Clean.** Buang baris tanpa timestamp, label yang tidak cocok dengan nama sesi, duplikat `seq`/`ts_pc`, "
      "dan nilai digital tidak valid. Suhu di luar 0–60 °C atau RH di luar 5–100% dianggap error DHT dan dijadikan "
      "NaN. Data diurutkan menurut `seq`. Waktu analisis memakai jam perangkat (`ms`) karena jam PC bisa melompat "
      "mundur saat sinkronisasi NTP. Ini terjadi sekali di S03_NYAMAN (lihat kolom *Jam PC mundur*). Lalu 30 s awal "
      "dan 30 s akhir tiap sesi dibuang (transisi orang keluar/masuk, SPEC §4.1).")
    w("3. **Label.** Label = skenario sesi yang diperagakan (ground truth dari `session_id`), bukan dihitung dari "
      "nilai sensor. KOSONG: ruang gelap tanpa orang. BOROS: lampu menyala tanpa orang. NYAMAN/GERAH: orang "
      "beraktivitas di meja pada kondisi sejuk/panas.")
    w(f"4. **Fitur.** `app/features.py` (`featurize_samples`, kode yang sama dengan bridge live), window "
      f"{m['config']['window_s']} s, hop {m['config']['hop_s']} s, dihitung per sesi. Konfigurasi {m['config']['feature_config']} (cap `secs_since_motion` "
      f"{m['config']['since_motion_cap']:.0f} s), {len(feats)} fitur: "
      f"{', '.join('`' + f + '`' for f in feats)}.")
    w("5. **Split anti-leakage.** Window bertumpuk 12 dari 15 detik, jadi split acak per baris akan bocor. Evaluasi "
      "utama memakai *leave-one-session-number-out* (LOSO, 3 fold). Fold k menguji S0k untuk keempat kelas dan "
      "melatih pada dua nomor sesi lainnya. Selain itu ada holdout tetap: train S01+S02, test S03 (dipakai untuk "
      "confusion matrix utama). Scaler ada di dalam `Pipeline`, sehingga hanya di-fit pada data train tiap fold.")
    w("6. **Model.** " + "; ".join(f"`{n}`: `{d}`" for n, d in m["config"]["models"].items()) +
      ". Hyperparameter ringan dan tetap, tanpa tuning (data hanya 3 sesi per kelas).")
    w("7. **Metrik.** Accuracy, Precision, Recall, F1 (per kelas dan *macro average*), confusion matrix.\n")

    # ------------------------------------------------------------ 3 hasil
    w("## 3. Hasil\n")
    w("### 3.1 LOSO (evaluasi utama, mean ± std 3 fold)\n")
    w(table(["Model"] + [k[1] for k in M_KEYS],
            [[n] + [pm(r["mean"][k], r["std"][k]) for k, _ in M_KEYS] for n, r in loso.items()]) + "\n")
    w("Macro-F1 per fold (sesi yang diuji):\n")
    w(table(["Model", "Test S01", "Test S02", "Test S03"],
            [[n] + [f3(f["f1_macro"]) for f in r["folds"]] for n, r in loso.items()]) + "\n")
    w("Gambar: `metrics_comparison.png`.\n")
    w("### 3.2 Holdout tetap (train S01+S02, test S03)\n")
    w(table(["Model", "n test"] + [k[1] for k in M_KEYS],
            [[n, r["n_test"]] + [f3(r[k]) for k, _ in M_KEYS] for n, r in ho.items()]) + "\n")
    pc = ho[best]["per_class"]
    w(f"Per kelas, model terpilih **{best}** (holdout S03):\n")
    w(table(["Kelas", "Precision", "Recall", "F1", "Support"],
            [[c, f3(pc[c]["precision"]), f3(pc[c]["recall"]), f3(pc[c]["f1-score"]), int(pc[c]["support"])]
             for c in L + ["macro avg", "weighted avg"]]) + "\n")
    w(f"Confusion matrix {best}, holdout S03 (`confusion_matrix_{best}.png`):\n")
    w(cm_table(ho[best]["confusion_matrix"], L) + "\n")
    w(f"Confusion matrix {best}, gabungan 3 fold LOSO (lebih informatif karena memuat fold S01):\n")
    w(cm_table(loso[best]["pooled_confusion_matrix"], L) + "\n")
    w("### 3.3 Pembanding bocor (JANGAN dipakai sebagai angka utama)\n")
    w("Hasil split acak per baris (StratifiedKFold 5, window overlap tersebar di train dan test):\n")
    w(table(["Model", "Macro-F1 (bocor)"], [[n, pm(r["mean"]["f1_macro"], r["std"]["f1_macro"])]
                                           for n, r in leaky.items()]) + "\n")
    w("Pada split acak semua model mendekati sempurna. Fold LOSO S01 menunjukkan penurunan yang tidak terlihat di "
      "split acak. Ini alasan split harus per sesi.\n")
    w("### 3.4 Uji replay tanpa pemotongan 30 s (mirip kondisi live)\n")
    w("Model tiap fold LOSO diuji pada window sesi test **tanpa** membuang 30 s awal/akhir, termasuk saat orang baru "
      "keluar ruangan. Featurizer berjalan sejak sampel pertama, seperti di bridge live.\n")
    w(table(["Model", "Macro-F1 replay (mean ± std)", "Sesi dengan akurasi < 0.95"],
            [[n, pm(r["mean"]["f1_macro"], r["std"]["f1_macro"]), ", ".join(_fails(r["accuracy_per_session"])) or "-"]
             for n, r in rep.items()]) + "\n")

    # ------------------------------------------------------------ 4 fitur
    w("## 4. Feature selection\n")
    w("Pasangan fitur berkorelasi |r| ≥ 0.9 (`feature_correlation.png`): " +
      (", ".join(f"`{p['a']}`–`{p['b']}` (r = {p['r']:.3f})" for p in fs["correlation_pairs_abs_ge_0.9"]) or "tidak ada")
      + ".\n")
    w("Importance (`feature_importance_rf.png`, `feature_importance_dt.png`). Impurity dihitung pada model holdout "
      "(train S01+S02). Permutation = penurunan macro-F1 RF di test S03 saat fitur diacak (20 ulangan):\n")
    w(table(["Fitur", "RF impurity", "DT impurity", "RF permutation (S03)"],
            [[f, f3(imp["rf_impurity"][f]), f3(imp["dt_impurity"][f]),
              f"{imp['rf_permutation_holdout_mean'][f]:.3f} ± {imp['rf_permutation_holdout_std'][f]:.3f}"]
             for f in feats]) + "\n")
    auc = fs["single_feature_auc_ovr"]
    w("AUC satu fitur (one-vs-rest, arah dipilih ≥ 0.5). AUC = 1.000 berarti **satu ambang pada satu fitur saja** "
      "sudah memisahkan kelas itu dari kelas lain secara sempurna di seluruh data:\n")
    w(table(["Fitur"] + L, [[f] + [f3(auc[c][f]) for c in L] for f in feats]) + "\n")
    cfg = m["config"]["feature_config"]
    cap = m["config"]["since_motion_cap"]
    sel = m["secs_since_motion_selection"]
    fr = sel["results"]
    w(f"**Keputusan:** konfigurasi **{cfg}** ({sel['configs'][cfg]['desc']}), {len(feats)} fitur. Pemilihan "
      "`secs_since_motion` dibahas di §4.1. Fitur lain dipertahankan karena:\n"
      "(1) Hasil ablation (§5.2) menunjukkan membuang kelompok fitur mana pun menurunkan macro-F1 LOSO.\n"
      "(2) Fitur yang berkorelasi tinggi tetap membawa informasi berbeda di kondisi live: `heat_index` juga memuat "
      "RH, dan `secs_since_motion` membawa memori di luar window 15 s.\n"
      "(3) Fitur ber-importance ~0 (`t_slope`, `h_slope`, `pir_edges`, `ir_edges`) murah dihitung dan tidak merusak "
      "skor. Fitur ini dibiarkan agar sesuai kontrak SPEC §4.2.\n")

    # ------------------------------------------------------------ 4.1 secs_since_motion
    w("### 4.1 Feature selection `secs_since_motion` (respons demo)\n")
    w("**Masalah.** Pada baseline (cap 600 s), window kelas kosong selalu bernilai tepat 600 (lihat §5.4). Setelah "
      "orang keluar dari ruang terang, nilai ini baru mendekati 600 sekitar 10 menit kemudian. Akibatnya label "
      "NYAMAN/GERAH bisa bertahan lama sebelum menjadi BOROS. Target demo: NYAMAN→BOROS dalam ≤ 20–30 s. Tiga "
      "konfigurasi dibandingkan, masing-masing dengan 4 model:\n")
    w(table(["Konfigurasi", "Deskripsi", "Jumlah fitur"],
            [[c, v["desc"], len(v["features"])] for c, v in sel["configs"].items()]) + "\n")
    w("Metrik per konfigurasi × model:\n"
      "- **LOSO F1**: macro-F1 LOSO pada window ber-trim.\n"
      "- **Replay F1**: macro-F1 pada window tanpa trim (mirip live), dengan model fold yang tidak melihat sesi itu.\n"
      "- **Replay terburuk**: akurasi label ter-smoothing pada sesi replay terburuk. Smoother asli: 2 prediksi sama "
      "berturut-turut dan confidence ≥ 0.60.\n"
      "- **Confidence**: median max-proba dan % window dengan confidence ≥ 0.60, dihitung pada data held-out. "
      "*% proba 0/1* = persen window dengan max-proba ≥ 0.999, makin tinggi makin tidak berguna untuk ambang "
      "confidence.\n"
      "- **Orang diam**: window berpenghuni dengan `pir_ratio` = 0 (held-out) yang diprediksi benar.\n"
      f"- **Transisi ≤ 30 s**: jumlah dari {fr[cfg][best]['latency_n_total']} transisi sambungan sesi yang mencapai "
      "label baru dalam 30 s.\n")
    rows = []
    for c, cres in fr.items():
        for n, r in cres.items():
            rows.append([c, n, f3(r["loso_f1_mean"]), f3(r["replay_f1_mean"]),
                         f"{r['replay_min_session_smoothed_acc']:.2f}",
                         f"{r['conf_median']:.3f}", f"{r['conf_pct_ge_060']:.1f}%", f"{r['conf_pct_degenerate']:.1f}%",
                         f"{r['still_windows']['correct']}/{r['still_windows']['n']}",
                         f"{r['latency_n_within_target']}/{r['latency_n_total']}",
                         f"{r['latency_n_reached']}/{r['latency_n_total']}",
                         "-" if r["latency_median_s"] is None else f"{r['latency_median_s']:.0f}",
                         "-" if r["latency_max_s"] is None else f"{r['latency_max_s']:.0f}"])
    w(table(["Konf.", "Model", "LOSO F1", "Replay F1", "Replay terburuk", "Conf median", "Conf ≥ 0.60",
             "Proba 0/1", "Orang diam benar", "Transisi ≤ 30 s", "Tercapai", "Latensi median (s)",
             "Latensi maks (s)"], rows) + "\n")
    w("Gambar: `feature_selection.png`.\n")
    w("**Uji latensi transisi: SAMBUNGAN SESI REAL (splice), hanya untuk evaluasi, tidak pernah dipakai "
      "training.** Untuk tiap nomor sesi, ekor 120 s sesi lama disambung dengan kepala 180 s sesi baru. Kedua "
      "sesi berasal dari nomor sesi yang sama, dan sumbu waktu dilanjutkan 1 s setelah sampel terakhir. Datanya "
      "dialirkan lewat `WindowFeaturizer` → `Predictor` → `Smoother` (kode `app/` yang sama dengan bridge). Model yang "
      "dipakai adalah model fold LOSO yang tidak dilatih pada nomor sesi tersebut. Latensi = detik dari titik "
      "sambung sampai label ter-smoothing sama dengan label baru. Kolom *dari gerak terakhir* mengukur dari PIR = 1 "
      "terakhir setelah titik sambung. Contohnya, di kepala BOROS S01 orang masih terdeteksi bergerak di "
      "detik 0–11.\n")
    w(f"Latensi per transisi, model terpilih **{best}**, ketiga konfigurasi (`transition_latency.png`):\n")
    trs = {c: fr[c][best]["transitions"] for c in fr}
    rows = []
    for i, r0 in enumerate(trs[next(iter(trs))]):
        row = [f"S0{r0['session_num']}", f"{r0['from']}→{r0['to']}"]
        for c in trs:
            r = trs[c][i]
            if r["latency_s"] is None:
                row.append("tidak tercapai")
            else:
                lm = r["latency_from_last_motion_s"]
                row.append(f"{r['latency_s']:.0f}" + ("" if lm is None or lm == r["latency_s"] else f" ({lm:.0f})"))
        rows.append(row)
    w(table(["Sesi", "Transisi"] + [f"Konf. {c}: latensi s (dari gerak terakhir)" for c in trs], rows) + "\n")
    w("Catatan splice: sambungan antar-sesi bisa membuat lompatan T/RH yang tidak realistis di titik sambung "
      "(mis. S02 NYAMAN 28.9 °C/49% → S02 BOROS 31.5 °C/69%). Karena itu latensi transisi yang bergantung pada "
      "T/RH (NYAMAN→GERAH) hanya indikatif. Transisi NYAMAN→BOROS, GERAH→BOROS, dan BOROS→KOSONG ditentukan "
      "terutama oleh PIR/LDR, sehingga lebih bermakna.\n")
    w(f"**Pilihan: konfigurasi {cfg} + {best}.** Urutan kriteria: (1) jumlah transisi ≤ 30 s, (2) ketahanan replay "
      "(sesi terburuk, lalu F1 replay), (3) confidence tidak didominasi 0/1, (4) macro-F1 LOSO. "
      f"{sel['reason']}.\n")
    a_best, c_best = fr["A"][best], fr["C"][best]
    b = fr[cfg][best]
    w("Penjelasan jujur:\n"
      f"- Dengan cap 600 (A), {best} tidak pernah mencapai BOROS pada sebagian transisi ke BOROS "
      f"({a_best['latency_n_reached']}/{a_best['latency_n_total']} transisi tercapai). Sesi replay terburuk A hanya "
      f"{a_best['replay_min_session_smoothed_acc']:.2f}, yaitu BOROS S01.\n"
      f"- Cap 30 membuat nilai kelas kosong (30) tercapai 30 s setelah gerak terakhir. Dengan {best}, "
      f"{b['latency_n_within_target']}/{b['latency_n_total']} transisi ≤ 30 s, median {b['latency_median_s']:.0f} s, "
      f"maksimum {b['latency_max_s']:.0f} s. Transisi yang lewat 30 s adalah ke BOROS S01: kepala sesi BOROS S01 "
      "masih memuat gerak orang keluar, jadi bila diukur dari gerak terakhir latensinya kurang dari 30 s (lihat "
      "tabel). Pada transisi lain latensinya ±19 s, kira-kira panjang window 15 s ditambah 2 hop smoothing. "
      "Cap lebih kecil (15–20 s) belum diuji.\n"
      f"- Membuang fitur (C) juga cepat, tetapi replay lebih buruk (F1 {f3(c_best['replay_f1_mean'])}, sesi terburuk "
      f"{c_best['replay_min_session_smoothed_acc']:.2f}). DecisionTree hampir selalu memberi proba 0/1 "
      f"(≥ {min(fr[c]['DecisionTree']['conf_pct_degenerate'] for c in fr):.0f}% window di semua konfigurasi), "
      "sehingga ambang confidence Smoother tidak bermakna. KNN (k = 7) juga hampir selalu 0/1.\n"
      f"- **Harga yang dibayar:** pada window *orang diam* (berpenghuni, `pir_ratio` = 0), {best} konfigurasi {cfg} "
      f"benar {b['still_windows']['correct']}/{b['still_windows']['n']}, dibanding "
      f"{a_best['still_windows']['correct']}/{a_best['still_windows']['n']} pada A. Dengan cap 30 s, orang yang duduk "
      "diam > ±30 s akan terbaca seperti ruang kosong (BOROS → lampu dimatikan). Ini berlawanan dengan argumen SPEC "
      "§1 butir 1. Data orang diam hanya 14 window, jadi angka ini sangat kasar. Ini trade-off sadar demi respons "
      "demo, bukan solusi akhir.\n"
      f"- Macro-F1 LOSO {best} turun dari {f3(a_best['loso_f1_mean'])} (A) menjadi {f3(b['loso_f1_mean'])} ({cfg}). "
      f"Replay F1 naik dari {f3(a_best['replay_f1_mean'])} menjadi {f3(b['replay_f1_mean'])}.\n"
      f"- Serving: `app/features.py` `SINCE_MOTION_CAP = {cap:.0f}`. Bridge dan dashboard memakai "
      "`WindowFeaturizer()` tanpa argumen, jadi nilai ini otomatis terpakai. `meta.json` mencatat "
      f"`since_motion_cap = {cap:.0f}`, dan `ml/train.py` menolak export bila konstanta berbeda dari cap "
      "konfigurasi.\n")

    # ------------------------------------------------------------ 5 kejujuran
    w("## 5. Analisis kejujuran: kenapa skornya hampir 100%?\n")
    w("Skor holdout dan LOSO yang mendekati 1.0 **tidak** berarti masalahnya sulit lalu terpecahkan. Leakage antar "
      "split sudah dicegah (split per sesi, scaler di dalam Pipeline). Skor tinggi terutama datang dari kelas-kelas "
      "dataset ini yang sangat mudah dipisahkan, ditambah confound waktu/ruang perekaman. Buktinya sebagai "
      "berikut.\n")
    w("### 5.1 Tiga ambang sudah cukup\n")
    for key, ttl in [("A_cap600_11fitur", "baseline A (cap 600, 11 fitur)"), ("terpilih", f"konfigurasi {cfg}")]:
        shx = sh[key]
        w(f"Decision tree kedalaman 2 (maksimal 3 ambang, setara 3 if-else), {ttl}: macro-F1 LOSO "
          f"**{pm(shx['loso_mean']['f1_macro'], shx['loso_std']['f1_macro'])}** (accuracy "
          f"{f3(shx['loso_mean']['accuracy'])}). Aturan dari seluruh data:\n")
        w("```\n" + shx["rules_all_data"].rstrip() + "\n```\n")
    tra = sh.get("three_rule_accuracy_terpilih")
    if tra is not None and sh["terpilih"]["rules_all_data"].startswith("|--- ldr_dark_ratio"):
        w(f"Pada konfigurasi {cfg}, pohon kedalaman 2 hasil greedy memilih `ldr_dark_ratio` sebagai akar, sehingga "
          "tidak tersisa cabang untuk `h_mean` dan NYAMAN tidak pernah diprediksi. Skor rendahnya adalah artefak "
          "pemilihan greedy, bukan bukti bahwa data menjadi sulit. Aturan 3 ambang yang sama dengan baseline "
          f"(gerak dalam {cap:.0f} s terakhir → `h_mean` ≤ 54.8 ? NYAMAN : GERAH; selain itu `ldr_dark_ratio` > 0.5 "
          f"? KOSONG : BOROS) mencapai akurasi **{f3(tra)}** pada seluruh window konfigurasi {cfg} (in-sample, "
          "ilustrasi separabilitas).\n")
    w("Artinya, pada data ini, ada/tidaknya gerak, gelap/terang (`ldr_dark_ratio`), dan kelembapan (`h_mean`) "
      "hampir menentukan label. Argumen *ML lebih baik dari if-else* (SPEC §1) **belum terbukti oleh dataset "
      "ini**. Pembuktiannya butuh data yang lebih sulit (lihat §7). Catatan: aturan di atas hanya dipakai untuk "
      "analisis. Aktuator tetap digerakkan oleh label model.\n")
    w(f"### 5.2 Ablation subset fitur, konfigurasi {cfg} (macro-F1 LOSO, mean ± std; `ablation.png`)\n")
    names = list(next(iter(abl.values()))["models"])
    w(table(["Subset fitur"] + names,
            [[k.replace("_", " ")] + [pm(v["models"][n]["loso_f1_mean"], v["models"][n]["loso_f1_std"]) for n in names]
             for k, v in abl.items()]) + "\n")
    w("Recall per kelas (LOSO gabungan) untuk tiap subset, model " + best + ":\n")
    w(table(["Subset fitur"] + L, [[k.replace("_", " ")] + [f3(v["models"][best]["loso_recall_per_class"][c]) for c in L]
                                   for k, v in abl.items()]) + "\n")
    w("Pemicu tiap kelas, disimpulkan dari ablation, AUC satu fitur, dan pohon kedalaman 2:\n"
      "- **KOSONG**: `ldr_dark_ratio` (gelap) bersama tidak adanya gerak.\n"
      f"- **BOROS**: terang dan tidak ada gerak (`ldr_dark_ratio` rendah, `pir_ratio` = 0, `secs_since_motion` = cap "
      f"{cap:.0f}).\n"
      "- **NYAMAN vs GERAH**: hampir seluruhnya dari suhu/RH (`h_mean`, `t_mean`, `heat_index`). Tanpa fitur T/H "
      "kedua kelas saling tertukar. Pola PIR/IR kedua kelas mirip, sesuai desain (aktivitas yang sama).\n")
    w("### 5.3 Confound waktu dan kondisi ruang\n")
    rows = [[v["session_id"], v["label"], v["start_local"], f"{v['t_mean']:.2f}", f"{v['h_mean']:.2f}"] for v in
            sorted(ver, key=lambda v: (v["label"], v["session_num"]))]
    w(table(["Sesi", "Label", "Mulai", "T rata-rata", "RH rata-rata"], rows) + "\n")
    w("- Ketiga sesi **NYAMAN** direkam pagi/siang atau malam (11:37, 20:07, 20:32) dengan RH ±45–49%. Ketiga sesi "
      "**GERAH** direkam sore (16:08–17:53) dengan RH ±60–70%. Tidak ada sesi NYAMAN di sore hari dan tidak ada "
      "sesi GERAH di malam hari. Model tidak bisa membedakan *rasa gerah* dari *jam/kondisi ruang saat rekam*.\n"
      "- Sesi KOSONG/BOROS S02–S03 (sore) memiliki T/RH hampir sama dengan GERAH S01 (±31 °C, ±69–70%). Sesi "
      "BOROS S01 (13:01) memiliki T/RH seperti NYAMAN. Jadi T/RH mencerminkan kondisi ruang/jam rekam, bukan "
      "keberadaan orang.\n")
    tr = m["th_only_model_on_unoccupied_sessions"]
    w("- Bukti langsung: RF yang hanya memakai fitur T/H dilatih pada sesi NYAMAN+GERAH, lalu diterapkan ke sesi "
      "kosong. Hasilnya: " + "; ".join(f"{sid}: {v['NYAMAN']*100:.0f}% NYAMAN / {v['GERAH']*100:.0f}% GERAH"
                                        for sid, v in tr.items()) + ". Batas NYAMAN/GERAH dipelajari dari dua "
      "kelompok kondisi rekam yang terpisah jauh. **Tidak ada data di zona tengah (T ±29–31 °C, RH ±50–60%)**, "
      "sehingga posisi batas di zona itu hanya tebakan model.\n")
    lo_rf = loso["RandomForest"]["folds"][0]
    w(f"- Efek nyata pada evaluasi: di fold LOSO test S01, RandomForest mendapat macro-F1 {f3(lo_rf['f1_macro'])} "
      f"(recall BOROS {f3(lo_rf['recall_per_class']['BOROS'])}). BOROS S01 yang sejuk/kering diprediksi NYAMAN, "
      "karena di sesi latih (S02, S03) semua BOROS panas/lembap dan semua NYAMAN sejuk/kering. Penyebab pastinya "
      "tidak diuji terpisah.\n")
    w("### 5.4 Artefak `secs_since_motion`\n")
    st = stats.set_index(["label", "session_num"])
    ssm = [[lbl, k, f"{st.loc[(lbl, k), 'secs_since_motion_min']:.0f}",
            f"{st.loc[(lbl, k), 'secs_since_motion_max']:.0f}"] for lbl, k in st.index]
    w(f"Nilai `secs_since_motion` pada data training konfigurasi {cfg} (cap {cap:.0f} s):\n")
    w(table(["Kelas", "Sesi", "min", "max"], ssm) + "\n")
    w("Setelah pemotongan 30 s, sesi KOSONG/BOROS tidak memuat gerak sama sekali. Featurizer yang baru di-reset "
      "memberi nilai awal = cap, sehingga **semua** window kelas kosong bernilai tepat sama dengan cap. Pada baseline "
      "(cap 600), kelas berpenghuni hanya bernilai 0–48 s, jadi rentang 48–600 s tidak pernah dilihat model, padahal "
      "di kondisi live nilai ini naik bertahap setelah orang keluar. Cap 30 s mempersempit celah itu, tetapi "
      "fitur ini tetap berperilaku hampir biner (\"ada gerak dalam 30 s terakhir\").\n")
    w("### 5.5 Variasi fitur lintas sesi (min / max per kelas per sesi)\n")
    key = ["t_mean", "h_mean", "ldr_dark_ratio", "pir_ratio", "ir_ratio"]
    rows = [[lbl, f"S0{k}"] + [f"{st.loc[(lbl, k), f + '_min']:.2f}–{st.loc[(lbl, k), f + '_max']:.2f}" for f in key]
            for lbl, k in st.index]
    w(table(["Kelas", "Sesi"] + key, rows) + "\n")
    w("Tabel lengkap 11 fitur (min/mean/max): `ml/reports/feature_stats_by_session.csv`. Boxplot (baseline A): "
      "`feature_distribution.png`. `ir_ratio` NYAMAN S01 = 0 (IR tidak pernah mendeteksi objek), sedangkan NYAMAN "
      "S02/S03 ±0.75–0.8. Posisi/arah sensor IR tampaknya tidak konsisten antar sesi.\n")

    # ------------------------------------------------------------ 6 model terpilih
    w("## 6. Model terpilih dan export\n")
    w(f"Model deploy: **{best}**, konfigurasi **{cfg}** (LOSO macro-F1 "
      f"{pm(loso[best]['mean']['f1_macro'], loso[best]['std']['f1_macro'])}, holdout macro-F1 "
      f"{f3(ho[best]['f1_macro'])}, replay F1 {f3(b['replay_f1_mean'])}, transisi ≤ 30 s "
      f"{b['latency_n_within_target']}/{b['latency_n_total']}). Model dilatih ulang pada ke-12 sesi lalu disimpan ke "
      f"`{m['export']['model']}` dan `{m['export']['meta']}`. File meta berisi urutan fitur, label, window/hop, "
      "`since_motion_cap`, median train untuk imputasi NaN, versi sklearn, hash dataset, dan ringkasan metrik. "
      "Angka evaluasi berasal dari model yang **tidak** melihat sesi test. Model deploy sendiri tidak punya data "
      "test independen.\n")
    lb = m["loso_only_best"]
    w(f"Sebagai pembanding, bila hanya memakai macro-F1 LOSO, model terbaik pada konfigurasi {cfg} adalah "
      f"{lb['model']}.\n")
    san = m["sanity"]
    w("**Sanity check** (`Predictor.load('ml/models')`, jalur yang sama dengan bridge/dashboard): kelas model = "
      f"{san['classes']}. Prediksi 1 window tengah per kelas: " +
      "; ".join(f"{x['label']} → {x['pred']} ({x['confidence']:.3f})" for x in san["windows"]) + ".\n")
    w("Replay semua CSV raw (tanpa trim, seperti mode simulasi dashboard) dengan model deploy. Hasil ini "
      "*in-sample*, jadi hanya mengecek jalur kode, bukan generalisasi:\n")
    w(table(["Sesi", "Window", "Mayoritas", "Cocok dengan label sesi", "Confidence rata-rata"],
            [[sid, v["n_windows"], v["majority"], f"{v['agree_with_session_label']:.3f}", f"{v['mean_confidence']:.3f}"]
             for sid, v in san["replay_raw_all_sessions_in_sample"].items()]) + "\n")

    # ------------------------------------------------------------ 7 keterbatasan
    w("## 7. Keterbatasan\n")
    w("1. Hanya 3 sesi per kelas, semuanya pada satu hari (2026-12-04) dan diduga satu ruangan. LOSO hanya 3 fold, "
      "sehingga std-nya kasar.\n"
      "2. NYAMAN vs GERAH terkonfound dengan jam rekam (NYAMAN pagi/malam, GERAH sore). Tidak ada data di zona "
      "tengah T ±29–31 °C / RH ±50–60%.\n"
      "3. Pohon kedalaman 2 (3 ambang) hampir menyamai model ML. Nilai tambah ML dibanding if-else belum terlihat "
      "secara kuantitatif.\n"
      f"4. Cap `secs_since_motion` {cap:.0f} s dipilih demi respons demo. Orang yang duduk diam lebih dari ±{cap:.0f} s "
      "berisiko terbaca kosong. Data orang diam hampir tidak ada (14 window), jadi risiko ini belum terukur dengan "
      "baik.\n"
      "5. Latensi transisi diukur pada sambungan sesi real (splice), bukan rekaman transisi asli. Lompatan T/RH di "
      "titik sambung tidak realistis.\n"
      "6. Sensor IR tidak konsisten antar sesi (NYAMAN S01 tidak pernah mendeteksi objek).\n")
    w("## 8. Pengembangan lanjutan\n")
    w("1. **NYAMAN di sore hari dan GERAH di malam hari / hari lain**, atau NYAMAN dengan AC/kipas pada jam yang sama "
      "dengan GERAH, untuk memutus confound jam/RH. Rekam juga zona tengah T/RH.\n"
      "2. **Sesi orang diam**: duduk membaca tanpa bergerak ≥ 2–5 menit (PIR = 0), untuk mengukur harga cap 30 s "
      "dan menguji ulang cap 60/120 s.\n"
      "3. **Sesi transisi asli** (orang keluar dengan lampu ON/OFF, masuk ke ruang gelap) tanpa trim, untuk "
      "mengganti uji splice dan melatih nilai `secs_since_motion` antara.\n"
      "4. KOSONG/BOROS pada pagi/malam (T/RH rendah), agar kelas kosong tidak identik dengan \"sore lembap\".\n"
      "5. Uji cap lebih kecil (15–20 s) atau fitur gerak dengan beberapa skala waktu (mis. `pir_ratio` 60 s) bila "
      "latensi harus < 30 s. Semua perubahan fitur wajib lewat `app/features.py` dan retrain.\n"
      "6. Kalibrasi probabilitas (mis. `CalibratedClassifierCV` dengan GroupKFold) setelah data bertambah, agar "
      "ambang confidence 0.60 lebih bermakna.\n"
      "7. Kunci posisi IR/PIR dan foto setiap sesi. Minimal 5 sesi per kelas di ≥ 2 hari, kemudian ulangi "
      "`python -m ml.train`.\n")
    Path(path).write_text("\n".join(s), encoding="utf-8")


if __name__ == "__main__":
    root = ROOT / "ml" / "reports"
    metrics = json.loads((root / "metrics.json").read_text(encoding="utf-8"))
    st = pd.read_csv(root / "feature_stats_by_session.csv")
    write_evaluation_md(metrics, st, root / "evaluation.md")
    print("ditulis:", root / "evaluation.md")

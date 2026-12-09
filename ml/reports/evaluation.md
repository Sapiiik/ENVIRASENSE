# Evaluasi Model ENVIRASENSE AIoT

Dokumen ini dibuat otomatis oleh `ml/train.py` (tanggal 2026-12-04, scikit-learn 1.9.1, pandas 3.1.2, seed 42). Semua angka berasal dari `ml/reports/metrics.json`. Gambar ada di `ml/reports/`.

## 1. Dataset

Data mentah berasal dari ESP32 fisik (DHT11, LDR, PIR, IR) yang direkam oleh `app/collect.py` pada 1 Hz. Ada 12 sesi (S01 sampai S03 untuk masing-masing dari 4 label). Satu file = satu sesi = satu skenario yang diperagakan. Total 5043 baris mentah, 4323 baris setelah cleaning dan pemotongan transisi, lalu 1392 baris window fitur di `data/processed/features.csv`.

**Tabel verifikasi per sesi** (jam mulai = jam lokal PC; rata-rata dihitung setelah cleaning):

| Sesi | Label | Mulai | Baris raw | NaN | Duplikat | Gap seq | Jam PC mundur | Durasi (s) | Baris bersih | Window | T (°C) | RH (%) | LDR gelap | PIR | IR objek |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S01_BOROS_20261204-1301 | BOROS | 13:01 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 28.69 | 48.49 | 0.00 | 0.00 | 0.00 |
| S01_GERAH_20261204-1608 | GERAH | 16:08 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 31.33 | 69.78 | 0.01 | 0.93 | 0.38 |
| S01_KOSONG_20261204-1555 | KOSONG | 15:56 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 31.18 | 69.79 | 1.00 | 0.00 | 0.00 |
| S01_NYAMAN_20261204-1137 | NYAMAN | 11:37 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 28.33 | 45.23 | 0.00 | 0.87 | 0.00 |
| S02_BOROS_20261204-1636 | BOROS | 16:36 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 31.47 | 68.81 | 0.00 | 0.00 | 0.00 |
| S02_GERAH_20261204-1741 | GERAH | 17:41 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 34.43 | 60.66 | 0.00 | 0.98 | 0.34 |
| S02_KOSONG_20261204-1623 | KOSONG | 16:23 | 421 | 0 | 0 | 0 | 0 | 420.0 | 361 | 116 | 31.11 | 69.72 | 1.00 | 0.00 | 0.00 |
| S02_NYAMAN_20261204-2007 | NYAMAN | 20:08 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 28.85 | 48.57 | 0.00 | 0.97 | 0.79 |
| S03_BOROS_20261204-1710 | BOROS | 17:10 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 31.82 | 69.55 | 0.00 | 0.00 | 0.00 |
| S03_GERAH_20261204-1753 | GERAH | 17:53 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 34.65 | 61.10 | 0.01 | 0.99 | 0.24 |
| S03_KOSONG_20261204-1647 | KOSONG | 16:47 | 420 | 0 | 0 | 0 | 0 | 419.0 | 360 | 116 | 31.34 | 69.31 | 1.00 | 0.00 | 0.00 |
| S03_NYAMAN_20261204-2032 | NYAMAN | 20:32 | 422 | 0 | 0 | 0 | 1 | 421.0 | 362 | 116 | 28.17 | 48.34 | 0.00 | 0.99 | 0.76 |

**Distribusi kelas (window):**

| Kelas | Jumlah window | Persen |
|---|---|---|
| KOSONG | 348 | 25.00% |
| BOROS | 348 | 25.00% |
| NYAMAN | 348 | 25.00% |
| GERAH | 348 | 25.00% |

Semua kelas seimbang (tidak ada kelas di bawah 15%). Syarat rubrik terpenuhi: ≥150 baris, ≥3 kelas, CSV berlabel.

## 2. Metode

1. **Collect.** Logger serial menyimpan `ts_pc, session_id, label, seq, ms, t, h, ldr_raw, pir, ir_raw`.
2. **Clean.** Buang baris tanpa timestamp, label yang tidak cocok dengan nama sesi, duplikat `seq`/`ts_pc`, dan nilai digital tidak valid. Suhu di luar 0–60 °C atau RH di luar 5–100% dianggap error DHT dan dijadikan NaN. Data diurutkan menurut `seq`. Waktu analisis memakai jam perangkat (`ms`) karena jam PC bisa melompat mundur saat sinkronisasi NTP. Ini terjadi sekali di S03_NYAMAN (lihat kolom *Jam PC mundur*). Lalu 30 s awal dan 30 s akhir tiap sesi dibuang (transisi orang keluar/masuk, SPEC §4.1).
3. **Label.** Label = skenario sesi yang diperagakan (ground truth dari `session_id`), bukan dihitung dari nilai sensor. KOSONG: ruang gelap tanpa orang. BOROS: lampu menyala tanpa orang. NYAMAN/GERAH: orang beraktivitas di meja pada kondisi sejuk/panas.
4. **Fitur.** `app/features.py` (`featurize_samples`, kode yang sama dengan bridge live), window 15 s, hop 3 s, dihitung per sesi. Konfigurasi B (cap `secs_since_motion` 30 s), 11 fitur: `t_mean`, `h_mean`, `t_slope`, `h_slope`, `heat_index`, `ldr_dark_ratio`, `pir_ratio`, `pir_edges`, `secs_since_motion`, `ir_ratio`, `ir_edges`.
5. **Split anti-leakage.** Window bertumpuk 12 dari 15 detik, jadi split acak per baris akan bocor. Evaluasi utama memakai *leave-one-session-number-out* (LOSO, 3 fold). Fold k menguji S0k untuk keempat kelas dan melatih pada dua nomor sesi lainnya. Selain itu ada holdout tetap: train S01+S02, test S03 (dipakai untuk confusion matrix utama). Scaler ada di dalam `Pipeline`, sehingga hanya di-fit pada data train tiap fold.
6. **Model.** `DecisionTree`: `DecisionTreeClassifier(max_depth=5, min_samples_leaf=5, random_state=42)`; `RandomForest`: `RandomForestClassifier(min_samples_leaf=2, n_estimators=200, n_jobs=1,
                       random_state=42)`; `LogisticRegression`: `Pipeline(steps=[('scaler', StandardScaler()),
                ('clf', LogisticRegression(max_iter=5000, random_state=42))])`; `KNN`: `Pipeline(steps=[('scaler', StandardScaler()),
                ('clf', KNeighborsClassifier(n_neighbors=7))])`. Hyperparameter ringan dan tetap, tanpa tuning (data hanya 3 sesi per kelas).
7. **Metrik.** Accuracy, Precision, Recall, F1 (per kelas dan *macro average*), confusion matrix.

## 3. Hasil

### 3.1 LOSO (evaluasi utama, mean ± std 3 fold)

| Model | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) |
|---|---|---|---|---|
| DecisionTree | 0.904 ± 0.110 | 0.864 ± 0.169 | 0.904 ± 0.110 | 0.876 ± 0.149 |
| RandomForest | 0.903 ± 0.137 | 0.875 ± 0.177 | 0.903 ± 0.137 | 0.881 ± 0.168 |
| LogisticRegression | 0.990 ± 0.014 | 0.991 ± 0.013 | 0.990 ± 0.014 | 0.990 ± 0.014 |
| KNN | 0.984 ± 0.022 | 0.984 ± 0.022 | 0.984 ± 0.022 | 0.984 ± 0.022 |

Macro-F1 per fold (sesi yang diuji):

| Model | Test S01 | Test S02 | Test S03 |
|---|---|---|---|
| DecisionTree | 0.962 | 0.667 | 1.000 |
| RandomForest | 0.644 | 1.000 | 1.000 |
| LogisticRegression | 0.970 | 1.000 | 1.000 |
| KNN | 0.952 | 1.000 | 1.000 |

Gambar: `metrics_comparison.png`.

### 3.2 Holdout tetap (train S01+S02, test S03)

| Model | n test | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) |
|---|---|---|---|---|---|
| DecisionTree | 464 | 1.000 | 1.000 | 1.000 | 1.000 |
| RandomForest | 464 | 1.000 | 1.000 | 1.000 | 1.000 |
| LogisticRegression | 464 | 1.000 | 1.000 | 1.000 | 1.000 |
| KNN | 464 | 1.000 | 1.000 | 1.000 | 1.000 |

Per kelas, model terpilih **LogisticRegression** (holdout S03):

| Kelas | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| KOSONG | 1.000 | 1.000 | 1.000 | 116 |
| BOROS | 1.000 | 1.000 | 1.000 | 116 |
| NYAMAN | 1.000 | 1.000 | 1.000 | 116 |
| GERAH | 1.000 | 1.000 | 1.000 | 116 |
| macro avg | 1.000 | 1.000 | 1.000 | 464 |
| weighted avg | 1.000 | 1.000 | 1.000 | 464 |

Confusion matrix LogisticRegression, holdout S03 (`confusion_matrix_LogisticRegression.png`):

| Asli \ Prediksi | KOSONG | BOROS | NYAMAN | GERAH |
|---|---|---|---|---|
| **KOSONG** | 116 | 0 | 0 | 0 |
| **BOROS** | 0 | 116 | 0 | 0 |
| **NYAMAN** | 0 | 0 | 116 | 0 |
| **GERAH** | 0 | 0 | 0 | 116 |

Confusion matrix LogisticRegression, gabungan 3 fold LOSO (lebih informatif karena memuat fold S01):

| Asli \ Prediksi | KOSONG | BOROS | NYAMAN | GERAH |
|---|---|---|---|---|
| **KOSONG** | 348 | 0 | 0 | 0 |
| **BOROS** | 0 | 348 | 0 | 0 |
| **NYAMAN** | 0 | 7 | 341 | 0 |
| **GERAH** | 0 | 7 | 0 | 341 |

### 3.3 Pembanding bocor (JANGAN dipakai sebagai angka utama)

Hasil split acak per baris (StratifiedKFold 5, window overlap tersebar di train dan test):

| Model | Macro-F1 (bocor) |
|---|---|
| DecisionTree | 1.000 ± 0.000 |
| RandomForest | 1.000 ± 0.000 |
| LogisticRegression | 0.994 ± 0.004 |
| KNN | 0.996 ± 0.002 |

Pada split acak semua model mendekati sempurna. Fold LOSO S01 menunjukkan penurunan yang tidak terlihat di split acak. Ini alasan split harus per sesi.

### 3.4 Uji replay tanpa pemotongan 30 s (mirip kondisi live)

Model tiap fold LOSO diuji pada window sesi test **tanpa** membuang 30 s awal/akhir, termasuk saat orang baru keluar ruangan. Featurizer berjalan sejak sampel pertama, seperti di bridge live.

| Model | Macro-F1 replay (mean ± std) | Sesi dengan akurasi < 0.95 |
|---|---|---|
| DecisionTree | 0.875 ± 0.148 | S01_NYAMAN_20261204-1137 (0.90), S02_NYAMAN_20261204-2007 (0.00) |
| RandomForest | 0.882 ± 0.167 | S01_BOROS_20261204-1301 (0.00), S01_GERAH_20261204-1608 (0.85) |
| LogisticRegression | 0.988 ± 0.017 | S01_GERAH_20261204-1608 (0.95), S01_NYAMAN_20261204-1137 (0.95) |
| KNN | 0.980 ± 0.027 | S01_BOROS_20261204-1301 (0.86), S01_GERAH_20261204-1608 (0.95) |

## 4. Feature selection

Pasangan fitur berkorelasi |r| ≥ 0.9 (`feature_correlation.png`): `t_mean`–`heat_index` (r = 0.977), `pir_ratio`–`secs_since_motion` (r = -0.991).

Importance (`feature_importance_rf.png`, `feature_importance_dt.png`). Impurity dihitung pada model holdout (train S01+S02). Permutation = penurunan macro-F1 RF di test S03 saat fitur diacak (20 ulangan):

| Fitur | RF impurity | DT impurity | RF permutation (S03) |
|---|---|---|---|
| t_mean | 0.155 | 0.000 | 0.000 ± 0.000 |
| h_mean | 0.182 | 0.000 | 0.058 ± 0.009 |
| t_slope | 0.003 | 0.000 | 0.012 ± 0.005 |
| h_slope | 0.003 | 0.000 | 0.002 ± 0.001 |
| heat_index | 0.145 | 0.346 | 0.000 ± 0.000 |
| ldr_dark_ratio | 0.172 | 0.333 | 0.268 ± 0.013 |
| pir_ratio | 0.135 | 0.000 | 0.093 ± 0.009 |
| pir_edges | 0.000 | 0.000 | 0.000 ± 0.000 |
| secs_since_motion | 0.173 | 0.321 | 0.139 ± 0.011 |
| ir_ratio | 0.025 | 0.000 | 0.000 ± 0.000 |
| ir_edges | 0.007 | 0.000 | 0.000 ± 0.000 |

AUC satu fitur (one-vs-rest, arah dipilih ≥ 0.5). AUC = 1.000 berarti **satu ambang pada satu fitur saja** sudah memisahkan kelas itu dari kelas lain secara sempurna di seluruh data:

| Fitur | KOSONG | BOROS | NYAMAN | GERAH |
|---|---|---|---|---|
| t_mean | 0.526 | 0.580 | 0.965 | 0.911 |
| h_mean | 0.875 | 0.504 | 0.967 | 0.588 |
| t_slope | 0.528 | 0.503 | 0.564 | 0.533 |
| h_slope | 0.614 | 0.578 | 0.513 | 0.550 |
| heat_index | 0.531 | 0.569 | 0.965 | 0.928 |
| ldr_dark_ratio | 1.000 | 0.677 | 0.670 | 0.654 |
| pir_ratio | 0.827 | 0.827 | 0.817 | 0.836 |
| pir_edges | 0.516 | 0.516 | 0.520 | 0.512 |
| secs_since_motion | 0.830 | 0.830 | 0.824 | 0.837 |
| ir_ratio | 0.724 | 0.724 | 0.756 | 0.692 |
| ir_edges | 0.689 | 0.689 | 0.710 | 0.668 |

**Keputusan:** konfigurasi **B** (secs_since_motion cap 30 s), 11 fitur. Pemilihan `secs_since_motion` dibahas di §4.1. Fitur lain dipertahankan karena:
(1) Hasil ablation (§5.2) menunjukkan membuang kelompok fitur mana pun menurunkan macro-F1 LOSO.
(2) Fitur yang berkorelasi tinggi tetap membawa informasi berbeda di kondisi live: `heat_index` juga memuat RH, dan `secs_since_motion` membawa memori di luar window 15 s.
(3) Fitur ber-importance ~0 (`t_slope`, `h_slope`, `pir_edges`, `ir_edges`) murah dihitung dan tidak merusak skor. Fitur ini dibiarkan agar sesuai kontrak SPEC §4.2.

### 4.1 Feature selection `secs_since_motion` (respons demo)

**Masalah.** Pada baseline (cap 600 s), window kelas kosong selalu bernilai tepat 600 (lihat §5.4). Setelah orang keluar dari ruang terang, nilai ini baru mendekati 600 sekitar 10 menit kemudian. Akibatnya label NYAMAN/GERAH bisa bertahan lama sebelum menjadi BOROS. Target demo: NYAMAN→BOROS dalam ≤ 20–30 s. Tiga konfigurasi dibandingkan, masing-masing dengan 4 model:

| Konfigurasi | Deskripsi | Jumlah fitur |
|---|---|---|
| A | secs_since_motion cap 600 s (baseline) | 11 |
| B | secs_since_motion cap 30 s | 11 |
| C | secs_since_motion dibuang (10 fitur) | 10 |

Metrik per konfigurasi × model:
- **LOSO F1**: macro-F1 LOSO pada window ber-trim.
- **Replay F1**: macro-F1 pada window tanpa trim (mirip live), dengan model fold yang tidak melihat sesi itu.
- **Replay terburuk**: akurasi label ter-smoothing pada sesi replay terburuk. Smoother asli: 2 prediksi sama berturut-turut dan confidence ≥ 0.60.
- **Confidence**: median max-proba dan % window dengan confidence ≥ 0.60, dihitung pada data held-out. *% proba 0/1* = persen window dengan max-proba ≥ 0.999, makin tinggi makin tidak berguna untuk ambang confidence.
- **Orang diam**: window berpenghuni dengan `pir_ratio` = 0 (held-out) yang diprediksi benar.
- **Transisi ≤ 30 s**: jumlah dari 15 transisi sambungan sesi yang mencapai label baru dalam 30 s.

| Konf. | Model | LOSO F1 | Replay F1 | Replay terburuk | Conf median | Conf ≥ 0.60 | Proba 0/1 | Orang diam benar | Transisi ≤ 30 s | Tercapai | Latensi median (s) | Latensi maks (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | DecisionTree | 0.987 | 0.986 | 0.89 | 1.000 | 100.0% | 100.0% | 0/14 | 11/15 | 11/15 | 13 | 25 |
| A | RandomForest | 0.881 | 0.882 | 0.00 | 0.873 | 68.8% | 17.2% | 11/14 | 7/15 | 7/15 | 10 | 13 |
| A | LogisticRegression | 0.997 | 0.897 | 0.00 | 0.994 | 99.7% | 12.1% | 11/14 | 10/15 | 12/15 | 16 | 160 |
| A | KNN | 0.991 | 0.889 | 0.00 | 1.000 | 98.8% | 97.3% | 14/14 | 13/15 | 13/15 | 19 | 19 |
| B | DecisionTree | 0.876 | 0.875 | 0.00 | 1.000 | 100.0% | 100.0% | 0/14 | 10/15 | 14/15 | 14 | 34 |
| B | RandomForest | 0.881 | 0.882 | 0.00 | 0.873 | 65.4% | 17.6% | 11/14 | 7/15 | 11/15 | 10 | 67 |
| B | LogisticRegression | 0.990 | 0.988 | 0.94 | 0.995 | 99.2% | 14.7% | 4/14 | 13/15 | 15/15 | 19 | 40 |
| B | KNN | 0.984 | 0.980 | 0.93 | 1.000 | 98.7% | 96.9% | 5/14 | 13/15 | 15/15 | 19 | 34 |
| C | DecisionTree | 0.768 | 0.768 | 0.00 | 1.000 | 100.0% | 91.7% | 0/14 | 13/15 | 13/15 | 13 | 25 |
| C | RandomForest | 0.641 | 0.642 | 0.00 | 0.827 | 66.7% | 20.6% | 11/14 | 7/15 | 7/15 | 10 | 13 |
| C | LogisticRegression | 0.956 | 0.952 | 0.50 | 0.994 | 90.4% | 14.7% | 11/14 | 12/15 | 14/15 | 19 | 40 |
| C | KNN | 0.873 | 0.869 | 0.00 | 1.000 | 99.1% | 96.0% | 11/14 | 12/15 | 13/15 | 19 | 157 |

Gambar: `feature_selection.png`.

**Uji latensi transisi: SAMBUNGAN SESI REAL (splice), hanya untuk evaluasi, tidak pernah dipakai training.** Untuk tiap nomor sesi, ekor 120 s sesi lama disambung dengan kepala 180 s sesi baru. Kedua sesi berasal dari nomor sesi yang sama, dan sumbu waktu dilanjutkan 1 s setelah sampel terakhir. Datanya dialirkan lewat `WindowFeaturizer` → `Predictor` → `Smoother` (kode `app/` yang sama dengan bridge). Model yang dipakai adalah model fold LOSO yang tidak dilatih pada nomor sesi tersebut. Latensi = detik dari titik sambung sampai label ter-smoothing sama dengan label baru. Kolom *dari gerak terakhir* mengukur dari PIR = 1 terakhir setelah titik sambung. Contohnya, di kepala BOROS S01 orang masih terdeteksi bergerak di detik 0–11.

Latensi per transisi, model terpilih **LogisticRegression**, ketiga konfigurasi (`transition_latency.png`):

| Sesi | Transisi | Konf. A: latensi s (dari gerak terakhir) | Konf. B: latensi s (dari gerak terakhir) | Konf. C: latensi s (dari gerak terakhir) |
|---|---|---|---|---|
| S01 | NYAMAN→BOROS | tidak tercapai | 40 (29) | 40 (29) |
| S01 | BOROS→KOSONG | 4 | 4 | 4 |
| S01 | KOSONG→NYAMAN | 16 (0) | 13 (0) | 13 (0) |
| S01 | NYAMAN→GERAH | 19 (0) | 19 (0) | tidak tercapai |
| S01 | GERAH→BOROS | 7 (0) | 40 (29) | 40 (29) |
| S02 | NYAMAN→BOROS | 160 | 19 | 19 |
| S02 | BOROS→KOSONG | 7 | 7 | 7 |
| S02 | KOSONG→NYAMAN | 19 (0) | 19 (0) | 19 (0) |
| S02 | NYAMAN→GERAH | 16 (0) | 19 (0) | 19 (0) |
| S02 | GERAH→BOROS | 160 | 19 | 19 |
| S03 | NYAMAN→BOROS | tidak tercapai | 19 | 19 |
| S03 | BOROS→KOSONG | 10 | 10 | 10 |
| S03 | KOSONG→NYAMAN | 19 (0) | 19 (0) | 19 (0) |
| S03 | NYAMAN→GERAH | 16 (0) | 19 (0) | 19 (0) |
| S03 | GERAH→BOROS | tidak tercapai | 19 | 19 |

Catatan splice: sambungan antar-sesi bisa membuat lompatan T/RH yang tidak realistis di titik sambung (mis. S02 NYAMAN 28.9 °C/49% → S02 BOROS 31.5 °C/69%). Karena itu latensi transisi yang bergantung pada T/RH (NYAMAN→GERAH) hanya indikatif. Transisi NYAMAN→BOROS, GERAH→BOROS, dan BOROS→KOSONG ditentukan terutama oleh PIR/LDR, sehingga lebih bermakna.

**Pilihan: konfigurasi B + LogisticRegression.** Urutan kriteria: (1) jumlah transisi ≤ 30 s, (2) ketahanan replay (sesi terburuk, lalu F1 replay), (3) confidence tidak didominasi 0/1, (4) macro-F1 LOSO. Kunci seleksi (latensi<=30s, replay sesi terburuk, replay F1, confidence tidak 0/1, LOSO F1) terbaik = (13, 0.95, 0.99, True, 0.9901) untuk konfigurasi B + LogisticRegression. Peringkat 5 teratas: B/LogisticRegression (13, 0.95, 0.99, True, 0.9901); B/KNN (13, 0.95, 0.98, False, 0.9841); A/KNN (13, 0.0, 0.89, False, 0.9905); C/DecisionTree (13, 0.0, 0.77, False, 0.7677); C/LogisticRegression (12, 0.5, 0.95, True, 0.956).

Penjelasan jujur:
- Dengan cap 600 (A), LogisticRegression tidak pernah mencapai BOROS pada sebagian transisi ke BOROS (12/15 transisi tercapai). Sesi replay terburuk A hanya 0.00, yaitu BOROS S01.
- Cap 30 membuat nilai kelas kosong (30) tercapai 30 s setelah gerak terakhir. Dengan LogisticRegression, 13/15 transisi ≤ 30 s, median 19 s, maksimum 40 s. Transisi yang lewat 30 s adalah ke BOROS S01: kepala sesi BOROS S01 masih memuat gerak orang keluar, jadi bila diukur dari gerak terakhir latensinya kurang dari 30 s (lihat tabel). Pada transisi lain latensinya ±19 s, kira-kira panjang window 15 s ditambah 2 hop smoothing. Cap lebih kecil (15–20 s) belum diuji.
- Membuang fitur (C) juga cepat, tetapi replay lebih buruk (F1 0.952, sesi terburuk 0.50). DecisionTree hampir selalu memberi proba 0/1 (≥ 92% window di semua konfigurasi), sehingga ambang confidence Smoother tidak bermakna. KNN (k = 7) juga hampir selalu 0/1.
- **Harga yang dibayar:** pada window *orang diam* (berpenghuni, `pir_ratio` = 0), LogisticRegression konfigurasi B benar 4/14, dibanding 11/14 pada A. Dengan cap 30 s, orang yang duduk diam > ±30 s akan terbaca seperti ruang kosong (BOROS → lampu dimatikan). Ini berlawanan dengan argumen SPEC §1 butir 1. Data orang diam hanya 14 window, jadi angka ini sangat kasar. Ini trade-off sadar demi respons demo, bukan solusi akhir.
- Macro-F1 LOSO LogisticRegression turun dari 0.997 (A) menjadi 0.990 (B). Replay F1 naik dari 0.897 menjadi 0.988.
- Serving: `app/features.py` `SINCE_MOTION_CAP = 30`. Bridge dan dashboard memakai `WindowFeaturizer()` tanpa argumen, jadi nilai ini otomatis terpakai. `meta.json` mencatat `since_motion_cap = 30`, dan `ml/train.py` menolak export bila konstanta berbeda dari cap konfigurasi.

## 5. Analisis kejujuran: kenapa skornya hampir 100%?

Skor holdout dan LOSO yang mendekati 1.0 **tidak** berarti masalahnya sulit lalu terpecahkan. Leakage antar split sudah dicegah (split per sesi, scaler di dalam Pipeline). Skor tinggi terutama datang dari kelas-kelas dataset ini yang sangat mudah dipisahkan, ditambah confound waktu/ruang perekaman. Buktinya sebagai berikut.

### 5.1 Tiga ambang sudah cukup

Decision tree kedalaman 2 (maksimal 3 ambang, setara 3 if-else), baseline A (cap 600, 11 fitur): macro-F1 LOSO **0.987 ± 0.018** (accuracy 0.987). Aturan dari seluruh data:

```
|--- secs_since_motion <= 323.500
|   |--- h_mean <= 54.787
|   |   |--- class: NYAMAN
|   |--- h_mean >  54.787
|   |   |--- class: GERAH
|--- secs_since_motion >  323.500
|   |--- ldr_dark_ratio <= 0.500
|   |   |--- class: BOROS
|   |--- ldr_dark_ratio >  0.500
|   |   |--- class: KOSONG
```

Decision tree kedalaman 2 (maksimal 3 ambang, setara 3 if-else), konfigurasi B: macro-F1 LOSO **0.668 ± 0.239** (accuracy 0.737). Aturan dari seluruh data:

```
|--- ldr_dark_ratio <= 0.667
|   |--- secs_since_motion <= 29.500
|   |   |--- class: GERAH
|   |--- secs_since_motion >  29.500
|   |   |--- class: BOROS
|--- ldr_dark_ratio >  0.667
|   |--- class: KOSONG
```

Pada konfigurasi B, pohon kedalaman 2 hasil greedy memilih `ldr_dark_ratio` sebagai akar, sehingga tidak tersisa cabang untuk `h_mean` dan NYAMAN tidak pernah diprediksi. Skor rendahnya adalah artefak pemilihan greedy, bukan bukti bahwa data menjadi sulit. Aturan 3 ambang yang sama dengan baseline (gerak dalam 30 s terakhir → `h_mean` ≤ 54.8 ? NYAMAN : GERAH; selain itu `ldr_dark_ratio` > 0.5 ? KOSONG : BOROS) mencapai akurasi **0.996** pada seluruh window konfigurasi B (in-sample, ilustrasi separabilitas).

Artinya, pada data ini, ada/tidaknya gerak, gelap/terang (`ldr_dark_ratio`), dan kelembapan (`h_mean`) hampir menentukan label. Argumen *ML lebih baik dari if-else* (SPEC §1) **belum terbukti oleh dataset ini**. Pembuktiannya butuh data yang lebih sulit (lihat §7). Catatan: aturan di atas hanya dipakai untuk analisis. Aktuator tetap digerakkan oleh label model.

### 5.2 Ablation subset fitur, konfigurasi B (macro-F1 LOSO, mean ± std; `ablation.png`)

| Subset fitur | DecisionTree | RandomForest | LogisticRegression | KNN |
|---|---|---|---|---|
| semua 11 | 0.876 ± 0.149 | 0.881 ± 0.168 | 0.990 ± 0.014 | 0.984 ± 0.022 |
| tanpa suhu lembap | 0.759 ± 0.103 | 0.767 ± 0.109 | 0.691 ± 0.055 | 0.818 ± 0.118 |
| hanya suhu lembap | 0.298 ± 0.109 | 0.409 ± 0.054 | 0.457 ± 0.101 | 0.546 ± 0.167 |
| hanya ldr pir | 0.668 ± 0.013 | 0.667 ± 0.018 | 0.689 ± 0.012 | 0.677 ± 0.007 |

Recall per kelas (LOSO gabungan) untuk tiap subset, model LogisticRegression:

| Subset fitur | KOSONG | BOROS | NYAMAN | GERAH |
|---|---|---|---|---|
| semua 11 | 1.000 | 1.000 | 0.980 | 0.980 |
| tanpa suhu lembap | 1.000 | 1.000 | 0.445 | 0.408 |
| hanya suhu lembap | 0.897 | 0.029 | 0.601 | 0.667 |
| hanya ldr pir | 1.000 | 1.000 | 0.069 | 0.931 |

Pemicu tiap kelas, disimpulkan dari ablation, AUC satu fitur, dan pohon kedalaman 2:
- **KOSONG**: `ldr_dark_ratio` (gelap) bersama tidak adanya gerak.
- **BOROS**: terang dan tidak ada gerak (`ldr_dark_ratio` rendah, `pir_ratio` = 0, `secs_since_motion` = cap 30).
- **NYAMAN vs GERAH**: hampir seluruhnya dari suhu/RH (`h_mean`, `t_mean`, `heat_index`). Tanpa fitur T/H kedua kelas saling tertukar. Pola PIR/IR kedua kelas mirip, sesuai desain (aktivitas yang sama).

### 5.3 Confound waktu dan kondisi ruang

| Sesi | Label | Mulai | T rata-rata | RH rata-rata |
|---|---|---|---|---|
| S01_BOROS_20261204-1301 | BOROS | 13:01 | 28.69 | 48.49 |
| S02_BOROS_20261204-1636 | BOROS | 16:36 | 31.47 | 68.81 |
| S03_BOROS_20261204-1710 | BOROS | 17:10 | 31.82 | 69.55 |
| S01_GERAH_20261204-1608 | GERAH | 16:08 | 31.33 | 69.78 |
| S02_GERAH_20261204-1741 | GERAH | 17:41 | 34.43 | 60.66 |
| S03_GERAH_20261204-1753 | GERAH | 17:53 | 34.65 | 61.10 |
| S01_KOSONG_20261204-1555 | KOSONG | 15:56 | 31.18 | 69.79 |
| S02_KOSONG_20261204-1623 | KOSONG | 16:23 | 31.11 | 69.72 |
| S03_KOSONG_20261204-1647 | KOSONG | 16:47 | 31.34 | 69.31 |
| S01_NYAMAN_20261204-1137 | NYAMAN | 11:37 | 28.33 | 45.23 |
| S02_NYAMAN_20261204-2007 | NYAMAN | 20:08 | 28.85 | 48.57 |
| S03_NYAMAN_20261204-2032 | NYAMAN | 20:32 | 28.17 | 48.34 |

- Ketiga sesi **NYAMAN** direkam pagi/siang atau malam (11:37, 20:07, 20:32) dengan RH ±45–49%. Ketiga sesi **GERAH** direkam sore (16:08–17:53) dengan RH ±60–70%. Tidak ada sesi NYAMAN di sore hari dan tidak ada sesi GERAH di malam hari. Model tidak bisa membedakan *rasa gerah* dari *jam/kondisi ruang saat rekam*.
- Sesi KOSONG/BOROS S02–S03 (sore) memiliki T/RH hampir sama dengan GERAH S01 (±31 °C, ±69–70%). Sesi BOROS S01 (13:01) memiliki T/RH seperti NYAMAN. Jadi T/RH mencerminkan kondisi ruang/jam rekam, bukan keberadaan orang.

- Bukti langsung: RF yang hanya memakai fitur T/H dilatih pada sesi NYAMAN+GERAH, lalu diterapkan ke sesi kosong. Hasilnya: S01_BOROS_20261204-1301: 100% NYAMAN / 0% GERAH; S01_KOSONG_20261204-1555: 0% NYAMAN / 100% GERAH; S02_BOROS_20261204-1636: 0% NYAMAN / 100% GERAH; S02_KOSONG_20261204-1623: 0% NYAMAN / 100% GERAH; S03_BOROS_20261204-1710: 0% NYAMAN / 100% GERAH; S03_KOSONG_20261204-1647: 0% NYAMAN / 100% GERAH. Batas NYAMAN/GERAH dipelajari dari dua kelompok kondisi rekam yang terpisah jauh. **Tidak ada data di zona tengah (T ±29–31 °C, RH ±50–60%)**, sehingga posisi batas di zona itu hanya tebakan model.

- Efek nyata pada evaluasi: di fold LOSO test S01, RandomForest mendapat macro-F1 0.644 (recall BOROS 0.000). BOROS S01 yang sejuk/kering diprediksi NYAMAN, karena di sesi latih (S02, S03) semua BOROS panas/lembap dan semua NYAMAN sejuk/kering. Penyebab pastinya tidak diuji terpisah.

### 5.4 Artefak `secs_since_motion`

Nilai `secs_since_motion` pada data training konfigurasi B (cap 30 s):

| Kelas | Sesi | min | max |
|---|---|---|---|
| KOSONG | 1 | 30 | 30 |
| KOSONG | 2 | 30 | 30 |
| KOSONG | 3 | 30 | 30 |
| BOROS | 1 | 30 | 30 |
| BOROS | 2 | 30 | 30 |
| BOROS | 3 | 30 | 30 |
| NYAMAN | 1 | 0 | 30 |
| NYAMAN | 2 | 0 | 6 |
| NYAMAN | 3 | 0 | 3 |
| GERAH | 1 | 0 | 22 |
| GERAH | 2 | 0 | 6 |
| GERAH | 3 | 0 | 4 |

Setelah pemotongan 30 s, sesi KOSONG/BOROS tidak memuat gerak sama sekali. Featurizer yang baru di-reset memberi nilai awal = cap, sehingga **semua** window kelas kosong bernilai tepat sama dengan cap. Pada baseline (cap 600), kelas berpenghuni hanya bernilai 0–48 s, jadi rentang 48–600 s tidak pernah dilihat model, padahal di kondisi live nilai ini naik bertahap setelah orang keluar. Cap 30 s mempersempit celah itu, tetapi fitur ini tetap berperilaku hampir biner ("ada gerak dalam 30 s terakhir").

### 5.5 Variasi fitur lintas sesi (min / max per kelas per sesi)

| Kelas | Sesi | t_mean | h_mean | ldr_dark_ratio | pir_ratio | ir_ratio |
|---|---|---|---|---|---|---|
| KOSONG | S01 | 31.10–31.21 | 69.49–70.00 | 1.00–1.00 | 0.00–0.00 | 0.00–0.00 |
| KOSONG | S02 | 31.10–31.20 | 69.60–69.80 | 1.00–1.00 | 0.00–0.00 | 0.00–0.00 |
| KOSONG | S03 | 31.29–31.40 | 68.99–69.61 | 1.00–1.00 | 0.00–0.00 | 0.00–0.00 |
| BOROS | S01 | 28.60–28.79 | 47.91–48.98 | 0.00–0.00 | 0.00–0.00 | 0.00–0.00 |
| BOROS | S02 | 31.20–31.60 | 68.47–69.30 | 0.00–0.00 | 0.00–0.00 | 0.00–0.00 |
| BOROS | S03 | 31.60–32.00 | 69.30–69.80 | 0.00–0.00 | 0.00–0.00 | 0.00–0.00 |
| NYAMAN | S01 | 28.23–28.40 | 45.10–45.58 | 0.00–0.00 | 0.00–1.00 | 0.00–0.00 |
| NYAMAN | S02 | 28.70–28.90 | 48.30–48.88 | 0.00–0.00 | 0.60–1.00 | 0.33–1.00 |
| NYAMAN | S03 | 28.00–28.31 | 47.71–49.15 | 0.00–0.07 | 0.73–1.00 | 0.13–1.00 |
| GERAH | S01 | 31.15–31.50 | 69.41–70.10 | 0.00–0.07 | 0.00–1.00 | 0.00–1.00 |
| GERAH | S02 | 34.30–34.51 | 60.43–61.05 | 0.00–0.00 | 0.53–1.00 | 0.00–1.00 |
| GERAH | S03 | 34.50–34.71 | 60.81–61.38 | 0.00–0.33 | 0.67–1.00 | 0.00–0.93 |

Tabel lengkap 11 fitur (min/mean/max): `ml/reports/feature_stats_by_session.csv`. Boxplot (baseline A): `feature_distribution.png`. `ir_ratio` NYAMAN S01 = 0 (IR tidak pernah mendeteksi objek), sedangkan NYAMAN S02/S03 ±0.75–0.8. Posisi/arah sensor IR tampaknya tidak konsisten antar sesi.

## 6. Model terpilih dan export

Model deploy: **LogisticRegression**, konfigurasi **B** (LOSO macro-F1 0.990 ± 0.014, holdout macro-F1 1.000, replay F1 0.988, transisi ≤ 30 s 13/15). Model dilatih ulang pada ke-12 sesi lalu disimpan ke `ml/models/model.joblib` dan `ml/models/meta.json`. File meta berisi urutan fitur, label, window/hop, `since_motion_cap`, median train untuk imputasi NaN, versi sklearn, hash dataset, dan ringkasan metrik. Angka evaluasi berasal dari model yang **tidak** melihat sesi test. Model deploy sendiri tidak punya data test independen.

Sebagai pembanding, bila hanya memakai macro-F1 LOSO, model terbaik pada konfigurasi B adalah LogisticRegression.

**Sanity check** (`Predictor.load('ml/models')`, jalur yang sama dengan bridge/dashboard): kelas model = ['BOROS', 'GERAH', 'KOSONG', 'NYAMAN']. Prediksi 1 window tengah per kelas: KOSONG → KOSONG (0.996); BOROS → BOROS (0.994); NYAMAN → NYAMAN (0.999); GERAH → GERAH (0.999).

Replay semua CSV raw (tanpa trim, seperti mode simulasi dashboard) dengan model deploy. Hasil ini *in-sample*, jadi hanya mengecek jalur kode, bukan generalisasi:

| Sesi | Window | Mayoritas | Cocok dengan label sesi | Confidence rata-rata |
|---|---|---|---|---|
| S01_BOROS_20261204-1301 | 136 | BOROS | 0.956 | 0.930 |
| S01_GERAH_20261204-1608 | 136 | GERAH | 1.000 | 0.990 |
| S01_KOSONG_20261204-1555 | 136 | KOSONG | 1.000 | 0.996 |
| S01_NYAMAN_20261204-1137 | 136 | NYAMAN | 0.941 | 0.979 |
| S02_BOROS_20261204-1636 | 136 | BOROS | 1.000 | 0.995 |
| S02_GERAH_20261204-1741 | 136 | GERAH | 1.000 | 0.999 |
| S02_KOSONG_20261204-1623 | 136 | KOSONG | 1.000 | 0.996 |
| S02_NYAMAN_20261204-2007 | 136 | NYAMAN | 1.000 | 0.998 |
| S03_BOROS_20261204-1710 | 136 | BOROS | 1.000 | 0.993 |
| S03_GERAH_20261204-1753 | 136 | GERAH | 1.000 | 0.999 |
| S03_KOSONG_20261204-1647 | 136 | KOSONG | 1.000 | 0.997 |
| S03_NYAMAN_20261204-2032 | 136 | NYAMAN | 1.000 | 0.999 |

## 7. Keterbatasan

1. Hanya 3 sesi per kelas, semuanya pada satu hari (2026-12-04) dan diduga satu ruangan. LOSO hanya 3 fold, sehingga std-nya kasar.
2. NYAMAN vs GERAH terkonfound dengan jam rekam (NYAMAN pagi/malam, GERAH sore). Tidak ada data di zona tengah T ±29–31 °C / RH ±50–60%.
3. Pohon kedalaman 2 (3 ambang) hampir menyamai model ML. Nilai tambah ML dibanding if-else belum terlihat secara kuantitatif.
4. Cap `secs_since_motion` 30 s dipilih demi respons demo. Orang yang duduk diam lebih dari ±30 s berisiko terbaca kosong. Data orang diam hampir tidak ada (14 window), jadi risiko ini belum terukur dengan baik.
5. Latensi transisi diukur pada sambungan sesi real (splice), bukan rekaman transisi asli. Lompatan T/RH di titik sambung tidak realistis.
6. Sensor IR tidak konsisten antar sesi (NYAMAN S01 tidak pernah mendeteksi objek).

## 8. Pengembangan lanjutan

1. **NYAMAN di sore hari dan GERAH di malam hari / hari lain**, atau NYAMAN dengan AC/kipas pada jam yang sama dengan GERAH, untuk memutus confound jam/RH. Rekam juga zona tengah T/RH.
2. **Sesi orang diam**: duduk membaca tanpa bergerak ≥ 2–5 menit (PIR = 0), untuk mengukur harga cap 30 s dan menguji ulang cap 60/120 s.
3. **Sesi transisi asli** (orang keluar dengan lampu ON/OFF, masuk ke ruang gelap) tanpa trim, untuk mengganti uji splice dan melatih nilai `secs_since_motion` antara.
4. KOSONG/BOROS pada pagi/malam (T/RH rendah), agar kelas kosong tidak identik dengan "sore lembap".
5. Uji cap lebih kecil (15–20 s) atau fitur gerak dengan beberapa skala waktu (mis. `pir_ratio` 60 s) bila latensi harus < 30 s. Semua perubahan fitur wajib lewat `app/features.py` dan retrain.
6. Kalibrasi probabilitas (mis. `CalibratedClassifierCV` dengan GroupKFold) setelah data bertambah, agar ambang confidence 0.60 lebih bermakna.
7. Kunci posisi IR/PIR dan foto setiap sesi. Minimal 5 sesi per kelas di ≥ 2 hari, kemudian ulangi `python -m ml.train`.

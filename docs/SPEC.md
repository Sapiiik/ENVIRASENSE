# SPEC — ENVIRASENSE AIoT

> Kontrak teknis tunggal untuk semua anggota tim dan agent. Ubah di sini dulu sebelum mengubah kode.
> Status: **v0.3 (2026-12-03), disetujui tim.** Pinout §3 = rakitan fisik (dikonfirmasi tim + `diagram.json` Wokwi), sumber kode: `firmware/envirasense/pins.h`.
> Checklist kepatuhan: skill `sic-rubric-check`.

---

## 1. Tema & Masalah

- **Kategori:** Smart Environment + Smart Energy (klasifikasi kondisi ruang belajar/kamar).
- **Judul kerja:** ENVIRASENSE AIoT — Klasifikasi Kondisi Ruangan Multi-Sensor untuk Kenyamanan dan Hemat Energi.
- **Masalah:** Lampu dan kipas di kamar kos atau ruang belajar sering dibiarkan menyala saat ruangan kosong. Sebaliknya, penghuni yang kegerahan baru menyalakan kipas setelah tidak nyaman. Saklar otomatis berbasis satu sensor (mis. PIR saja) gagal saat penghuni duduk diam, karena PIR tidak lagi mendeteksi gerak.
- **Solusi:** Model ML membaca pola gabungan dari 4 sensor (DHT11, LDR, PIR, IR) dalam jendela waktu. Model mengklasifikasikan kondisi ruangan, lalu ESP32 mengatur lampu (relay CH1), kipas (relay CH2), LED peringatan, dan OLED dari label prediksi.

### Kenapa ML, bukan if-else (argumen untuk rubrik)

1. **Penghuni yang diam tidak terdeteksi PIR.** PIR HC-SR501 hanya menangkap perubahan panas yang bergerak. Orang yang membaca diam bisa membuat PIR = 0 selama puluhan detik. Membedakan "kosong" dan "ada orang diam" butuh pola temporal: kapan terakhir ada gerak, frekuensi gerak, aktivitas IR di meja. Ambang tunggal tidak cukup.
2. **Kenyamanan termal adalah kombinasi suhu dan kelembapan.** 29 °C dengan RH 50% terasa berbeda dari 29 °C dengan RH 85%. Model belajar batas non-linear dari data yang dilabeli langsung oleh penghuni, bukan ambang yang ditebak.
3. **Sensor biner dan noisy.** LDR dan IR hanya 0/1, DHT11 akurasinya ±2 °C / ±5% RH. Agregasi window dan model lebih tahan noise daripada aturan per sampel.
4. **Label adalah ground truth skenario.** Label berasal dari kondisi yang benar-benar diperagakan saat rekam, bukan rumus dari nilai sensor. Model belajar sendiri batasnya, dan confusion matrix menunjukkan di mana sensor kurang informatif (insight untuk laporan).

---

## 2. Label (4 kelas)

| Kode | Nama | Kondisi nyata (ground truth sesi) | Cara memperagakan saat collect data |
|---|---|---|---|
| `KOSONG` | Kosong & Hemat | Tidak ada orang, lampu ruang mati | Ruangan gelap, semua orang keluar, pintu ditutup |
| `BOROS` | Boros Energi | Tidak ada orang, lampu ruang menyala | Lampu ruang ON, semua orang keluar |
| `NYAMAN` | Aktif Nyaman | Ada orang beraktivitas, udara sejuk | Duduk belajar/mengetik di meja (diam dan sesekali bergerak), ruang ber-AC atau sejuk, lampu ON |
| `GERAH` | Aktif Gerah | Ada orang beraktivitas, udara panas/lembap | Aktivitas sama dengan `NYAMAN`, di ruang tanpa AC siang hari / jendela tertutup, lampu ON |

Catatan desain:
- `NYAMAN` dan `GERAH` sengaja memuat periode **orang diam** (PIR = 0), supaya model tidak menyamakan "PIR = 0" dengan "kosong".
- `GERAH` bergantung pada kondisi suhu nyata. **Jangan** pakai hair dryer, solder, atau sumber panas dekat breadboard. Kalau suhu ruang tim tidak cukup berbeda (selisih < 3 °C antar sesi), turunkan ke 3 kelas atau ganti kelas ke-4 dengan cadangan berikut.
- **Kelas cadangan:** `WASPADA` = ruang gelap, ada gerakan/halangan (malam hari, ada orang tak dikenal). Pemicu aksi: LED merah ON.

---

## 3. Hardware & Pin

| Komponen | Sinyal | Pin ESP32 | Catatan |
|---|---|---|---|
| DHT11 (3-pin) | DATA | GPIO33 | Baca ≤ 1 Hz. Gagal baca → `nan` |
| LDR modul (3-pin) | DO → `analogRead` | GPIO34 (ADC1, input-only) | Biner: `0` = terang, `4095` = gelap. Dinormalisasi jadi `ldr_dark ∈ {0,1}`. Sensitivitas diatur trimpot modul, **kunci posisinya** setelah kalibrasi |
| PIR HC-SR501 | OUT | GPIO32 | `1` = gerak. Set mode retrigger (H) dan delay minimum, **kunci trimpot** selama collect + demo |
| IR obstacle | OUT | GPIO35 (input-only) | Active-LOW (`0` = ada halangan). Dinormalisasi jadi `ir_obj ∈ {0,1}` (1 = ada objek) |
| OLED SSD1306 | SDA / SCL | GPIO21 / GPIO22 | 128x64, alamat 0x3C (fallback 0x3D) |
| Relay CH1 (Lampu) | IN1 | GPIO26 | Modul 5V, active-LOW (`RELAY_ON = LOW`). VCC ke VIN 5V, GND bersama |
| Relay CH2 (Kipas) | IN2 | GPIO27 | Sama dengan CH1 |
| LED merah + 220 Ω | anode | GPIO25 | Peringatan |

**Mode Wokwi** (`MODE_WOKWI 1` di `pins.h`): DHT22, relay active-HIGH, IR slide-switch active-HIGH (env Python `ENVIRA_IR_ACTIVE_LOW=0`). Hanya untuk uji protokol & OLED. **Dataset hanya dari alat fisik.**

**Keamanan beban:** demo memakai beban **DC/USB 5V** (lampu LED USB, kipas USB). Hindari 220 VAC di breadboard.

**Posisi sensor:** LDR mengukur cahaya ruang, jangan diletakkan tepat di bawah lampu relay CH1 (hindari umpan balik terlalu kuat). PIR menghadap area duduk. IR menghadap kursi/area meja.

---

## 4. Dataset & Feature Engineering

### 4.1 Raw (dari logger, 1 Hz)
`data/raw/<session_id>.csv`, kolom:
`ts_pc, session_id, label, seq, ms, t, h, ldr_raw, pir, ir_raw`

- `ts_pc` = epoch detik (3 desimal, jam PC). `session_id` = `S<nn>_<LABEL>_<YYYYMMDD-HHMM>`. Satu sesi = satu label = satu skenario.
- Durasi sesi 6–8 menit, buang 30 detik pertama dan terakhir (transisi orang keluar/masuk).
- **Target:** ≥3 sesi per label, di waktu/hari berbeda → ±12 sesi, ±85 menit rekaman.

### 4.2 Fitur window (dihitung `features.py`, dipakai training DAN live)
Window **W = 15 s**, hop **3 s** (live: prediksi tiap 3 detik). Konstanta `WINDOW_S`, `HOP_S` di `app/features.py`; ubah hanya bersama retrain.

Alasan 15 s (bukan 30 s): `secs_since_motion` membawa state lintas window, sehingga pola "orang diam" tetap tertangkap walau window pendek. Latensi perubahan label ±10–14 s (setengah window + 2× hop smoothing), cukup responsif untuk video. Kalau confusion `KOSONG`↔`NYAMAN` tinggi, uji ulang W = 30 s sebagai ablation, lalu laporkan perbandingannya.

| Fitur | Definisi | Menangkap |
|---|---|---|
| `t_mean`, `h_mean` | rata-rata T, H | kondisi termal |
| `t_slope`, `h_slope` | kemiringan regresi linear dalam window (/menit) | ruangan memanas/mendingin |
| `heat_index` | indeks panas dari `t_mean`, `h_mean` (rumus NOAA/Rothfusz; di bawah 26.7 °C pakai pendekatan Steadman sederhana) | rasa gerah gabungan T+H |
| `ldr_dark_ratio` | proporsi sampel gelap | lampu ON/OFF, stabil terhadap kedip |
| `pir_ratio` | proporsi sampel PIR = 1 | intensitas gerak |
| `pir_edges` | jumlah transisi 0→1 | frekuensi gerak |
| `secs_since_motion` | detik sejak PIR = 1 terakhir (state lintas window, cap 30 s; awal sesi = 30) | baru ada gerak vs ruang kosong. Cap 30 dipilih di feature selection (`ml/reports/evaluation.md` §4.1) agar transisi ≤ ~30 s; konsekuensi: orang duduk diam > 30 s bisa terbaca BOROS |
| `ir_ratio` | proporsi sampel ada objek | ada orang di kursi/meja |
| `ir_edges` | jumlah transisi IR | aktivitas tangan/tubuh di meja |

Detail implementasi (`app/features.py`): sampel masuk window jika `ts > t_end - W + 0.5` (toleransi jitter 0.5 s); window dengan < 50% sampel nominal (`MIN_FILL`) tidak menghasilkan fitur; `ts` mundur = sesi baru, featurizer reset. `pir_edges` = transisi 0→1, `ir_edges` = transisi dua arah. Slope satu titik = 0.

Feature selection: bandingkan importance (RF) dan permutation importance, lalu laporkan fitur yang dibuang beserta alasannya.

### 4.3 Tabel training
`data/processed/features.csv` = satu baris per window (fitur sesuai `meta.json`) + `session_id` + `session_num` + `label` + `ts_end`. Dibuat oleh `python -m ml.train`.
Estimasi: ±12 sesi × ±115 window ≈ **1.400 baris** (rubrik min. 150, target tim ≥300).
Raw 1 Hz (±5.000 baris) juga disimpan sebagai bukti data real.

### 4.4 Split & evaluasi
- **Split per sesi** (`GroupShuffleSplit` / hold-out 1 sesi per label untuk test). Window yang overlap tidak boleh tersebar di train dan test.
- CV pada train: `GroupKFold`.
- Model dibandingkan: **Decision Tree, Random Forest** (wajib), ditambah baseline Logistic Regression / KNN.
- Metrik: Accuracy, Precision, Recall, F1 (per kelas + macro), Confusion Matrix → `ml/reports/`.
- Export: `ml/models/model.joblib` + `meta.json` (urutan fitur, W, hop, label, versi sklearn, metrik, hash dataset). Opsional: `impute` (`{fitur: nilai}`, mis. median train untuk T/H saat DHT gagal) atau `allow_nan: true`; tanpa keduanya, window dengan fitur NaN tidak diprediksi.
- `featurize_samples` dipanggil **per sesi**. Pemotongan 30 s awal/akhir dilakukan pipeline training sebelum featurize; replay simulasi tidak memotong.

---

## 5. Protokol Serial 2 Arah

- USB CDC, **115200 8N1**, ASCII, satu pesan per baris diakhiri `\n`, field dipisah koma.
- Huruf pertama = tipe pesan. Baris tak dikenal diabaikan dan dicatat (tidak crash).

### 5.1 ESP32 → PC

| Tipe | Format | Contoh | Frekuensi |
|---|---|---|---|
| Hello | `H,ENVIRA,<proto_ver>,<fw_ver>` | `H,ENVIRA,1,0.3.0` | saat boot / balasan `P` |
| Data | `D,<seq>,<ms>,<t>,<h>,<ldr_raw>,<pir>,<ir_raw>` | `D,1024,1024337,28.0,71.0,4095,0,1` | 1 Hz |
| Ack | `A,<seq_cmd>,<label>,<mode>` | `A,57,GERAH,AI` | tiap perintah `L` / `M` |
| Status | `S,<kode>,<teks>` | `S,WDT,NO_AI` | event: `WDT,NO_AI`; `ERR,BAD_CMD\|BAD_MODE\|BAD_LABEL\|LINE_TOO_LONG\|DHT_READ\|OLED_INIT` |

- `t`, `h` = `nan` bila DHT11 gagal baca. `ldr_raw` dikirim mentah, normalisasi di Python.
- Ack sebelum ada label memakai `-` (mis. `A,3,-,AI`). `R` tidak di-Ack. Buka port me-reset ESP32: bridge/collect mengirim ulang `M`(+`R`) setiap menerima `H`.

### 5.2 PC → ESP32

| Tipe | Format | Contoh | Fungsi |
|---|---|---|---|
| Label | `L,<seq>,<LABEL>,<conf_pct>` | `L,57,GERAH,87` | aksi aktuator (mode AI) |
| Mode | `M,<seq>,<LOG\|AI>` | `M,1,LOG` | ganti mode |
| Rekam | `R,<seq>,<LABEL>` | `R,2,BOROS` | tampilkan label sesi rekam di OLED (mode LOG, tanpa aksi) |
| Ping | `P,<seq>` | `P,3` | ESP32 balas `H,...` |

### 5.3 Perilaku ESP32
- **Mode LOG** (default saat boot): relay OFF, LED OFF, OLED menampilkan `T H LDR P IR` + `REC:<label>`.
- **Mode AI:** aktuator dari tabel §6 saja.
- **Watchdog:** tidak ada `L` valid selama **15 s** di mode AI → state `NO_AI`, kirim `S,WDT,NO_AI`.
- Label tidak dikenal → abaikan, kirim `S,ERR,BAD_LABEL`.
- **Tidak ada** logika threshold sensor yang menggerakkan output, termasuk sebagai fallback.

### 5.4 Smoothing (di Python, pada output model)
- Label dikirim ke ESP32 hanya jika sama pada **2 prediksi berturut-turut** (±6 s) **dan** `confidence ≥ 0.60`. Label yang sama dikirim ulang tiap hop sebagai heartbeat watchdog. Kalau tidak, label sebelumnya dipertahankan.
- Ini hysteresis pada output model, bukan if-else pada sensor, sehingga sesuai rubrik B4.

---

## 6. Mapping Label → Aksi

| Label | Relay CH1 (Lampu) | Relay CH2 (Kipas) | LED Merah | OLED baris status |
|---|---|---|---|---|
| `KOSONG` | OFF | OFF | OFF | `KOSONG - hemat` |
| `BOROS` | **OFF** (matikan lampu) | OFF | **KEDIP 2 Hz** | `BOROS! lampu OFF` |
| `NYAMAN` | ON | OFF | OFF | `NYAMAN` |
| `GERAH` | ON | **ON** | OFF | `GERAH - kipas ON` |
| `NO_AI` *(state, bukan label)* | OFF | OFF | kedip lambat 0.5 Hz | `AI OFFLINE` |
| *(cadangan)* `WASPADA` | OFF | OFF | **ON** | `WASPADA!` |

Semua baris OLED juga menampilkan `<LABEL> <conf>%` dan reading terkini.

> **Efek loop tertutup:** pada `BOROS`, relay mematikan lampu, LDR menjadi gelap, dan prediksi berikutnya menjadi `KOSONG`. Ini perilaku yang diharapkan dan bagus untuk demo. Saat collect data, aktuator OFF (mode LOG) dan lampu ruang diatur manual.

---

## 7. Arsitektur Integrasi

```
┌──────────────┐  USB Serial 115200   ┌────────────────────────────────────────┐
│ ESP32        │  D,... (1 Hz)  ───►  │ app/bridge.py  (SATU-SATUNYA pemilik COM)│
│ DHT11 LDR    │                      │  serial_proto.py  parse/format          │
│ PIR  IR      │  ◄─── L/M/R/P        │  features.py      window 15s/hop 3s     │
│ OLED Relay×2 │                      │  predictor.py     model.joblib + meta   │
│ LED          │                      │  smoothing      2× sama & conf≥0.60   │
└──────────────┘                      └──────────────┬─────────────────────────┘
                                                     │ tulis (SQLite WAL)
                                                     ▼
                                     data/live/envirasense.db
                                     tabel readings, predictions, events
                                                     │ baca saja
                    ┌────────────────────────────────┴───────────────┐
                    ▼                                                ▼
     dashboard/main.py (Streamlit)                         llm/context_builder.py
     • LIVE: baca DB                                      • JSON dari DB (null jika kosong)
     • SIMULATION: replay data/raw/*.csv                  • llm/assistant.py: Gemini | Ollama | none
       → features.py → predictor (tanpa ESP32)            • guard angka, timeout, status offline
     • reading, label+conf, grafik histori, status        • panel chat di dashboard

app/collect.py = bridge mode LOG: kirim M,LOG + R,<label>, simpan data/raw/<session_id>.csv
```

Prinsip:
1. **Satu pemilik port COM.** Windows tidak mengizinkan dua proses membuka port yang sama. Streamlit tidak pernah membuka serial.
2. **Sistem inti** (ESP32 + bridge + model) tetap jalan walau dashboard ditutup dan LLM offline. Dashboard tetap jalan walau ESP32 tidak terhubung (simulation).
3. **Satu kode fitur** (`features.py`) untuk training dan live.
4. LLM hanya membaca DB, tidak pernah memengaruhi aktuator.

### 7.1 Kontrak modul Python (kepemilikan file)

| File | Pemilik | API publik |
|---|---|---|
| `app/serial_proto.py` | firmware-iot | `parse_line(str) -> Msg \| None` (dataclass per tipe H/D/A/S); `fmt_label(seq,label,conf_pct)`, `fmt_mode(seq,mode)`, `fmt_rec(seq,label)`, `fmt_ping(seq)` → `str` diakhiri `
` |
| `app/store.py` | firmware-iot | `Store(path)`: `insert_reading`, `insert_prediction`, `insert_event`, `latest_reading()`, `recent_readings(minutes)`, `recent_predictions(minutes)`, `recent_events(minutes)`, `latest_prediction()`; `recent_*` menerima `now=` opsional; return `dict`; NaN disimpan NULL → `None`; SQLite WAL, `check_same_thread=False` |
| `app/bridge.py`, `app/collect.py` | firmware-iot | CLI (`--port`, `--baud`, `--db` / `--label`, `--session-num`, `--minutes`) |
| `app/features.py` | dashboard-llm | `WINDOW_S=15`, `HOP_S=3`, `FEATURE_NAMES`, `ldr_dark(raw)`, `ir_obj(raw)`, `class WindowFeaturizer.push(sample)->dict\|None`, `featurize_samples(list[dict])->list[dict]` (numpy + stdlib saja) |
| `app/predictor.py` | dashboard-llm | `Predictor.load(model_dir)->Predictor\|None` (None jika model belum ada), `.predict(feat)->Prediction(label, confidence, proba)`, `Smoother(n=2, min_conf=0.60).update(pred)->str\|None` |
| `dashboard/main.py`, `app/simulation.py` | dashboard-llm | Streamlit; `SimulationSource` replay `data/raw/*.csv` |
| `app/llm.py` | dashboard-llm | `build_context(readings, predictions, mode, model_status=None, now=None, minutes=15)->dict` (LIVE dan SIMULATION memakai fungsi yang sama); `ask(question, context, provider=None, api_key=None, model=None, timeout_s=20)->LLMResult(text, provider_used, ok, warnings, offline)` (tidak pernah raise); `guard_answer(text, context)->list[str]`; `offline_answer(context)->str`. Tanpa import streamlit |

Sampel (`sample`) = `dict(ts, seq, t, h, ldr_raw, pir, ir_raw)`; `t`/`h` boleh `float('nan')`.

Skema SQLite:
```
readings(id INTEGER PK, ts REAL, seq INT, t REAL, h REAL, ldr_raw INT, pir INT, ir_raw INT, source TEXT)
predictions(id INTEGER PK, ts REAL, label TEXT, confidence REAL, proba_json TEXT, sent_label TEXT, features_json TEXT)
events(id INTEGER PK, ts REAL, kind TEXT, detail TEXT)
```
`source` = `live` | `simulation`. `ts` = epoch detik (waktu PC).

### Struktur folder kode (rencana)
```
firmware/envirasense/envirasense.ino
app/        serial_proto.py  features.py  predictor.py  bridge.py  collect.py  store.py
ml/         train.ipynb (atau train.py)  models/  reports/
dashboard/  app.py
llm/        context_builder.py  assistant.py  guard.py
tests/      test_serial_proto.py  test_features.py  test_guard.py
```

---

## 8. LLM Assistant (opsional)

- Provider: `LLM_PROVIDER=gemini|ollama|none` (env / `st.secrets`). Key: `GEMINI_API_KEY`, tidak pernah ada di kode atau laporan.
- Konteks JSON: reading terakhir + umur data, label + confidence, ringkasan 15 menit (hitungan per label, min/max/mean T/H/heat index, waktu gerak terakhir), mode (LIVE/SIMULATION).
- Aturan prompt: jawab hanya dari konteks; field `null` → "data tidak tersedia"; dilarang mengarang angka; rekomendasi = saran, bukan sistem keselamatan.
- Guard: angka di jawaban yang tidak ada di konteks → peringatan di UI.
- Implementasi: `app/llm.py` (menggantikan rencana folder `llm/`), panel chat di `dashboard/main.py`.
- Konteks memuat `actuator_by_label` = mapping §6 dari `sent_label` (penjelasan, bukan status hardware terukur). Field tak tersedia = `null`.
- Asisten **read-only**: tidak menulis DB, tidak mengirim perintah serial; LLM tidak pernah dipanggil dari bridge.
- Tanpa data (tidak ada reading/prediksi) → jawab "data tidak tersedia" **tanpa** memanggil API.
- Fallback offline: `LLM_PROVIDER=none`, key/model kosong, timeout (default 20 s, 1 percobaan), atau exception apa pun → jawaban template deterministik dari konteks + catatan "mode offline".
- Guard: angka di jawaban dicocokkan ke angka konteks (toleransi pembulatan, konversi pecahan↔persen, detik→menit); label kelas yang tidak ada di konteks juga diberi peringatan. Disclaimer "bukan pengganti sistem keselamatan" ditambahkan bila LLM lupa.
- Model Gemini: `GEMINI_MODEL` (kosong → `gemini-flash-latest`). Ollama: `OLLAMA_HOST`, `OLLAMA_MODEL`.
- Contoh: *"Kenapa sistem bilang GERAH dan kipas nyala?"* → dijawab dari `t_mean`, `h_mean`, `heat_index`, `confidence`, dan riwayat label.

---

## 9. Keputusan Terbuka (butuh jawaban tim)

1. File `.ino` saat ini: pinout, polaritas IR, relay active-LOW/HIGH, library OLED/DHT yang dipakai.
2. Apakah ada ruang ber-AC dan tanpa AC (atau waktu berbeda) dengan selisih suhu ≥ 3 °C untuk `NYAMAN` vs `GERAH`? Kalau tidak ada, pakai cadangan `WASPADA`.
3. Beban relay yang dipakai saat demo (lampu/kipas USB?).
4. LLM: Gemini (butuh internet + key) atau Ollama (lokal, butuh RAM ≥8 GB)?

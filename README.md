# ENVIRASENSE AIoT
**Smart Indoor Environmental Monitoring & Adaptive Control System**

Proyek Study Case Selection Phase 3 (*AI: Crafting Thoughts for Machines*) — **Samsung Innovation Campus Batch 8** oleh **Tim Larping Legends** (Telkom University Jakarta).

## Ringkasan Sistem
ENVIRASENSE AIoT adalah sistem pemantau kondisi ruangan dan pengendali perangkat otomatis berbasis **Machine Learning multi-sensor** (tanpa aturan `if-else` manual pada sensor). ESP32 membaca 4 sensor secara real-time (1 Hz) dan mengirimkannya melalui **Serial USB dua arah (115200 baud)** ke `app/bridge.py`. Model **Logistic Regression** (window 15 detik, hop 3 detik, 11 fitur) mengklasifikasikan kondisi ruangan ke dalam 4 kelas, lalu mengirim balik label prediksi ke ESP32 untuk mengendalikan aktuator sekaligus menyimpan data ke SQLite untuk dashboard **Streamlit** dan **AI Assistant (Google Gemini API)**.

### Kelas Prediksi & Mapping Aktuator
| Label | Kondisi Ruangan | Relay CH1 (Lampu) | Relay CH2 (Kipas) | LED Merah | Tampilan OLED |
|---|---|---|---|---|---|
| `KOSONG` | Tidak ada orang, gelap | OFF | OFF | OFF | `KOSONG - hemat` |
| `BOROS` | Tidak ada orang, lampu menyala | OFF | OFF | Kedip 2 Hz | `BOROS! lampu OFF` |
| `NYAMAN` | Ada orang, sejuk & terang | ON | OFF | OFF | `NYAMAN` |
| `GERAH` | Ada orang, panas/lembap & terang | ON | ON | OFF | `GERAH - kipas ON` |
| `NO_AI` *(watchdog)* | Tidak ada label AI selama 15 detik | OFF | OFF | Kedip 0.5 Hz | `AI OFFLINE` |

## Hardware & Pinout (ESP32 DevKit V1)
- **DHT11 (Suhu & Kelembapan):** `GPIO33` (3V3)
- **LDR Modul 3-Pin (Cahaya):** `GPIO34` (3V3)
- **PIR HC-SR501 (Gerak):** `GPIO32` (VIN 5V)
- **IR Obstacle (Objek/Meja):** `GPIO35` (3V3, active-LOW)
- **OLED SSD1306 128×64 (I2C):** `SDA = GPIO21`, `SCL = GPIO22` (3V3, alamat `0x3C`)
- **LED Merah + Resistor 220 Ω:** `GPIO25`
- **Modul Relay 2-Channel (5V, active-LOW):** `CH1 = GPIO26`, `CH2 = GPIO27`

## Dataset & Evaluasi Model
- **Dataset Real:** 12 sesi (3 sesi × 4 kelas, masing-masing ±7 menit), total **5.043 baris mentah** (0 `NaN`) → **1.392 window** seimbang (348 window/kelas).
- **Validasi Anti-Leakage:** *Leave-One-Session-Out* (LOSO) 3-fold.
- **Model Terpilih:** `LogisticRegression` (dengan `StandardScaler` & batas `secs_since_motion` 30 detik) — **Macro-F1 LOSO `0.990 ± 0.014`**, replay F1 **`0.988`**, median latensi transisi **19 detik**, dan seluruh **83 unit test** lulus.

## Cara Menjalankan

### 1. Instalasi Lingkungan Python
```bash
git clone [https://github.com/Sapiiik/ENVIRASENSE.git](https://github.com/Sapiiik/ENVIRASENSE.git)
cd ENVIRASENSE
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

### 2. Konfigurasi `.env` (Opsional untuk AI Assistant)
Buat file `.env` di root folder proyek (jangan di-commit ke GitHub):
```env
SERIAL_PORT=COM5
LLM_PROVIDER=gemini
GEMINI_API_KEY=<isi_api_key_gemini_anda>
GEMINI_MODEL=gemini-3.8-flash
```
*(Untuk menjalankan tanpa API key / mode offline, ubah `LLM_PROVIDER=none`.)*

### 3. Menjalankan Mode LIVE (ESP32 Terhubung)
Pastikan Serial Monitor Arduino IDE tertutup, lalu jalankan di 2 terminal terpisah (ganti `COM5` sesuai port ESP32):
```bash
# Terminal 1 — Bridge Serial & Inference
.venv\Scripts\python -m app.bridge --port COM5 -v

# Terminal 2 — Dashboard Streamlit
.venv\Scripts\streamlit run dashboard/main.py
```
Buka `http://localhost:8501` dan pilih mode **LIVE** (atau pilih **SIMULATION** untuk memutar ulang dataset real tanpa ESP32).

### 4. Perintah Lainnya
```bash
# Rekam sesi dataset baru
.venv\Scripts\python -m app.collect --port COM5 --label NYAMAN --minutes 7 --session-num 1

# Latih ulang model & generate grafik evaluasi
.venv\Scripts\python -m ml.train

# Jalankan seluruh unit test
.venv\Scripts\python -m unittest discover -s tests
```

## Struktur Direktori
- `firmware/envirasense/` — Firmware ESP32 (`envirasense.ino`, `pins.h`, `README.md`)
- `app/` — Protokol Serial, logger (`collect.py`), bridge inference (`bridge.py`), fitur (`features.py`), penyimpanan SQLite (`store.py`), dan modul LLM (`llm.py`)
- `dashboard/` — Aplikasi dashboard real-time & simulasi Streamlit (`main.py`)
- `ml/` — Script training, model terlatih (`models/`), dan grafik evaluasi (`reports/`)
- `data/` — Dataset sensor real CSV (`raw/`)
- `docs/` — Spesifikasi teknis (`SPEC.md`), panduan wiring (`wiring.md`), dan laporan QA (`qa-report.md`)
- `report/` — Laporan akhir (`.docx`) dan naskah video demo
- `tests/` — 83 unit test

## Tim Larping Legends — Telkom University Jakarta
- **Zaim Kholirohim Ramadhan** (Ketua) — Koordinasi tim, integrasi sistem, pengujian end-to-end
- **Abdullah Syafiq** — Perekaman dataset, pipeline Machine Learning, evaluasi model, integrasi AI Assistant
- **Muhammad Rizky Nur Fajri** — Perakitan hardware, wiring ESP32, simulasi Wokwi, firmware
- **Vyra Syabina** — Dashboard Streamlit, dokumentasi laporan akhir, skrip & produksi video demo

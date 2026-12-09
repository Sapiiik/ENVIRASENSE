# QA Report — ENVIRASENSE AIoT (SIC 8 Stage 3)

Tanggal: 2026-12-07 · Auditor: qa-eval · Acuan: `.claude/skills/sic-rubric-check/SKILL.md` + guideline PDF.
Commit: `14e8a5c` + perubahan belum di-commit (`app/llm.py`, `.env.example`: penyesuaian token/thinking Gemini).

## Ringkasan

PASS 22 · WARN 6 · FAIL 0 (implementasi) · BELUM 4 (deliverable: laporan, video, foto bukti, bukti live)

| ID | Item | Status | Bukti | Perbaikan |
|---|---|---|---|---|
| C1 | Dataset real dari sensor | PASS | 12 CSV `data/raw/S0{1,2,3}_{KOSONG,BOROS,NYAMAN,GERAH}_20261204-HHMM.csv`, kolom `ts_pc,session_id,label,seq,ms,t,h,ldr_raw,pir,ir_raw`; logger `app/collect.py` | Lampirkan foto sesi rekam |
| C2 | ≥150 baris | PASS | Raw 5043 baris (420–422/sesi); `data/processed/features.csv` 1392 window | – |
| C3 | ≥3 kelas, seimbang | PASS | 4 kelas; raw 3×420 per kelas; window 348/kelas (25%), 116/sesi | – |
| C4 | Format CSV berlabel | PASS | `features.csv` kolom `label`,`session_id` | – |
| C5 | NaN | PASS | 0 NaN di raw dan processed; imputasi median train di `meta.json.impute` | – |
| C6 | Duplikat | WARN | 358 baris fitur identik (300 duplikat), mayoritas KOSONG/BOROS (window konstan: PIR=0, T/H stabil). 1 grup lintas nomor sesi, 0 konflik label | Sebut di laporan: duplikat = window statis sah, bukan salin data |
| C7 | Label dari sesi yang diperagakan | PASS | Label = nama sesi logger; evaluation.md §Clean membuang label tak cocok sesi | – |
| C8 | Split per sesi, anti overlap | PASS | LOSO per nomor sesi (3 fold) + holdout S03; `evaluation.md:43` | – |
| C9 | Scaler di dalam pipeline/fold | PASS | `meta.json.params.steps` = `Pipeline(StandardScaler, LogisticRegression)` | – |
| C10 | Split acak bukan headline | PASS | Key `leaky_random_split_DO_NOT_REPORT_AS_HEADLINE` di `metrics.json`; `evaluation.md:112-121` | – |
| D1 | ≥3 metrik + CM | PASS | Accuracy, precision/recall/F1 macro, CM PNG 4 model di `ml/reports/` | – |
| D2 | Angka re-run cocok | PASS | Re-run: holdout S03 acc 1.0 / F1 1.0, CM diagonal 116; LOSO F1 [0.970, 1.0, 1.0] mean 0.99007 = `meta.json` 0.9900722 dan `evaluation.md:58,67` | – |
| D3 | Diskusi jujur ~100% | PASS | Confound jam rekam `evaluation.md:321-326`; tree depth-2 0.987 (A) / 0.668 (B) `:250,265`; latensi splice `:210`; kelemahan orang diam 4/14 `:240,398` | Bawa ke laporan Bab 9 |
| D4 | Model deploy tanpa test independen | WARN | `meta.json.note`: model deploy dilatih 12 sesi; angka dari LOSO/holdout | Nyatakan eksplisit di laporan |
| D5 | Generalisasi | WARN | 3 sesi/kelas, 1 hari, 1 ruang; NYAMAN/GERAH terkonfound jam | Rekam sesi tambahan (evaluation.md:404-405) bila waktu cukup |
| B4 | Aktuator hanya dari label | PASS | Firmware lookup `ACTIONS[]` `envirasense.ino:55,138-139`; grep `if (...t/h/ldr/pir... [<>])` di firmware/app/dashboard: 0 hasil pada jalur aktuator | – |
| B4b | Watchdog NO_AI | PASS | `envirasense.ino:226-238` (`LABEL_TIMEOUT_MS` → `ACTION_NO_AI`, `WDT,NO_AI`); masuk mode AI → NO_AI sampai L valid | – |
| B4c | Smoother hanya output model | PASS | `app/bridge.py:4` Predictor → Smoother → `L,...` | – |
| B4d | Threshold sensor di dashboard | PASS (tampilan) | `dashboard/main.py:142` `pir >= 0.5` hanya teks "Gerak/Diam", tidak mengendalikan aktuator | – |
| E2 | Model live = dievaluasi | PASS | `meta.json` berisi fitur, label, `dataset_sha256`, versi sklearn | – |
| E3 | Train/serve konsisten | PASS | `app/features.py:21` `SINCE_MOTION_CAP = 30.0` = `meta.json.since_motion_cap 30.0`; `ml/train.py:794` menolak export bila beda | – |
| E1 | Live end-to-end COM5 | BELUM | Dilaporkan tim (Gemini `gemini-3.8-flash`), tidak bisa direproduksi di audit | Lampirkan foto/video serial + relay/OLED + dashboard LIVE |
| F1-F3 | Dashboard real-time, prediksi, grafik | PASS | `dashboard/main.py:173,190,208` (proba, T/H, label historis) | – |
| F4 | Jalan tanpa ESP32 | PASS | `streamlit run` HTTP 200; `AppTest` tanpa exception; mode SIMULATION replay raw real | – |
| H2 | LLM offline fallback | PASS | `app/llm.py:12,534` (provider none/key kosong/timeout → offline); tes `tests/test_llm.py` lulus | – |
| H4/H5 | Grounded, "data tidak tersedia", number guard | PASS | `app/llm.py:33,63,353 guard_answer` | Dokumentasikan 3 uji (data absen, histori kosong, di luar konteks) dengan screenshot |
| H6 | Disclaimer | PASS | `app/llm.py:34,510,71` | – |
| H-ro | LLM read-only | PASS | Konteks read-only `dashboard/main.py:215`; tidak ada tulis serial di `app/llm.py` | – |
| H-uc | Perubahan llm.py belum commit | WARN | `git diff` app/llm.py (+23 baris, max tokens/thinking LOW) | Commit setelah review; tes sudah lulus dengan versi ini |
| S1 | Secrets di repo + history | PASS | `git grep` dan `git log -p --all` untuk `AIza…`, `sk-…`, `token=`, `password =`: 0 kunci (hanya teks checklist) | – |
| S2 | .env & settings.local diabaikan | PASS | `git check-ignore`: `.gitignore:2 .env`, `.gitignore:9 .claude/settings.local.json`; `.env` ada lokal, tidak terlacak | Jangan tampilkan `.env` di video/screenshot |
| T1 | Unit test | PASS | `python -m unittest discover -s tests`: `Ran 83 tests in 4.220s OK` | – |
| B5 | Foto wiring | BELUM | `docs/images/` tidak ada; `report/assets/` kosong | Lihat daftar foto |
| I | Laporan .docx | BELUM | Tidak ada `report/*.docx` | Lihat checklist |
| J | Video .mp4 | BELUM | Belum ada | Lihat checklist |
| W1 | Cap 30 s / orang diam | WARN | Orang diam benar 4/14 (B) vs 11/14 (A) `evaluation.md:240` | Sebut di Kendala & Pengembangan; hindari duduk diam lama saat demo |

## Temuan per bobot rubrik

### Implementasi (50%) — tidak ada FAIL
- WARN D4/D5: model deploy tidak punya test independen; data 1 hari, confound jam NYAMAN/GERAH. Sudah jujur di evaluation.md, wajib dibawa ke laporan.
- WARN W1: kelemahan orang diam (cap 30 s).
- WARN C6: 300 duplikat fitur (window statis), tidak menimbulkan konflik label.
- BELUM E1: bukti live COM5 hanya klaim tim.

### Dokumentasi (40%) — BELUM
- Laporan .docx, video, foto bukti belum ada. Ini risiko nilai terbesar (8%+7%+5%+20%).

### Struktur (10%)
- Tidak ada temuan; ide/komponen ada di `docs/01-ideation.md`, `docs/bom.csv`.

## Action items

1. Ambil foto: rangkaian keseluruhan, close-up wiring (DHT22, LDR, PIR, IR, relay 2ch, LED, OLED), OLED untuk tiap label + NO_AI, relay ON/OFF, serial monitor `D,`/`L,`/`WDT`, dashboard LIVE dan SIMULATION, panel LLM (3 uji anti-halusinasi + mode offline). Simpan di `report/assets/`. Pastikan tidak ada API key di layar.
2. Laporan .docx 14 bagian urut: Cover; Latar Belakang; Tujuan; Komponen; Dataset & Labeling (12 sesi, 5043 baris raw, 1392 window, 4 kelas seimbang); Skema Rangkaian; Alur Sistem; Logika Program (narasi, bukan paste kode); Hasil Training (LOSO F1 0.990 ± 0.014, holdout 1.000, CM, insight confound + tree depth-2); Hasil Pengujian (tabel 4 skenario G1–G4 + foto); Integrasi IoT + AI (Serial `D,`/`L,`, watchdog NO_AI); Pembagian Peran; Kendala & Solusi; Pengembangan Lanjutan (LLM Gemini: alur konteks, guard, contoh tanya-jawab, batasan; edge deployment). Angka harus identik dengan `ml/reports/metrics.json`.
3. Video 3–7 menit, urutan: (1) perkenalan tim & judul, (2) use-case, (3) wiring & sensor, (4) alur data, (5) inference live, (6) relay/LED/OLED merespons label, termasuk cabut bridge → NO_AI, (7) penutup. LLM hanya tambahan singkat.
4. Commit perubahan `app/llm.py` dan `.env.example` setelah review.
5. Opsional: sesi tambahan NYAMAN sore / GERAH malam dan sesi orang diam.

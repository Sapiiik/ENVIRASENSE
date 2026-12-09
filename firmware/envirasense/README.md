# Firmware ENVIRASENSE (ESP32 DevKit V1)

Kontrak: `docs/SPEC.md` §3 (pin), §5 (protokol Serial), §6 (mapping label ke aksi). Wiring: `docs/wiring.md`.

Ringkas:
- Kirim sampel mentah 1 Hz: `D,<seq>,<ms>,<t>,<h>,<ldr_raw>,<pir>,<ir_raw>`. Fitur window dihitung di Python.
- Terima perintah `L` / `M` / `R` / `P` lewat parser baris non-blocking (buffer 64 byte, baris terlalu panjang dibuang).
- Mode `LOG` (default saat boot): relay OFF, LED OFF, OLED menampilkan reading + `REC:<label>`.
- Mode `AI`: aktuator hanya dari tabel `ACTIONS` (lookup label). Tidak ada threshold pada nilai sensor.
- Watchdog: di mode AI, jika 15 s tanpa `L` valid, ESP32 masuk state `NO_AI` (relay OFF, LED kedip 0.5 Hz, OLED `AI OFFLINE`) dan mengirim `S,WDT,NO_AI`.
- Tanpa WiFi/MQTT. Loop berbasis `millis()`, tanpa `delay()`.

## 1. Persiapan Arduino IDE

1. Board: File > Preferences > Additional Boards Manager URLs, tambahkan
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`.
   Lalu Tools > Board > Boards Manager, install **esp32 by Espressif Systems**.
2. Library (Sketch > Include Library > Manage Libraries):
   - **DHT sensor library** (Adafruit). Saat diminta, install juga **Adafruit Unified Sensor**.
   - **Adafruit SSD1306**. Saat diminta, install juga **Adafruit GFX Library** (dan Adafruit BusIO).
3. Board: **ESP32 Dev Module** (atau "DOIT ESP32 DEVKIT V1"). Upload Speed 921600 (turunkan ke 115200 jika gagal).

## 2. Sebelum upload

- Cocokkan `pins.h` dengan rakitan nyata. Semua baris bertanda `// VERIFIKASI dengan rakitan`.
- `RELAY_ACTIVE_LOW`: 1 jika relay menyala saat IN = LOW (umum di modul relay 5V). Cek: setelah boot, relay harus **diam/OFF**. Kalau langsung ON, ubah ke 0.
- `IR_ACTIVE_LOW` hanya dokumentasi; normalisasi polaritas IR ada di `app/features.py` (`IR_ACTIVE_LOW`). Jika polaritas modul berbeda, ubah di **kedua** file dan kabari tim ML.
- Alamat OLED `0x3C` (sebagian modul `0x3D`).

## 3. Upload

1. Buka `firmware/envirasense/envirasense.ino` (folder dan nama file harus sama).
2. Colok ESP32 via USB, pilih Tools > Port (mis. `COM3`).
3. Klik Upload. Jika macet di `Connecting....`, tahan tombol **BOOT** sampai upload mulai.
4. **Tutup Serial Monitor** sebelum menjalankan `app/bridge.py` atau `app/collect.py` (satu port hanya boleh dibuka satu proses).

## 4. Output Serial yang diharapkan (Serial Monitor 115200, line ending "Newline")

Saat boot (mode LOG):
```
H,ENVIRA,1,0.3.0
D,1,1003,28.0,71.0,4095,0,1
D,2,2003,28.0,71.0,4095,0,1
D,3,3003,28.0,71.0,0,1,0
```
- `t`/`h` = `nan` jika DHT11 gagal baca. Saat pertama gagal, muncul sekali `S,ERR,DHT_READ`.
- `ldr_raw` 0 (terang) atau 4095 (gelap). `pir` 1 = gerak. `ir_raw` mentah (umumnya 0 = ada halangan).
- Jika OLED tidak terdeteksi: `S,ERR,OLED_INIT` (firmware tetap jalan tanpa layar).

## 5. Uji manual tiap perintah (ketik di Serial Monitor, line ending "Newline" atau "Both NL & CR")

| No | Ketik | Balasan yang diharapkan | Perilaku fisik yang diharapkan |
|---|---|---|---|
| 1 | `P,1` | `H,ENVIRA,1,0.3.0` | - |
| 2 | `R,2,BOROS` | (tidak ada balasan) | OLED: `REC:BOROS`, aktuator tetap OFF |
| 3 | `M,3,AI` | `A,3,-,AI` | OLED `[AI]` + `AI OFFLINE`, relay OFF, LED kedip lambat (1 s nyala / 1 s mati) |
| 4 | `L,4,GERAH,90` | `A,4,GERAH,AI` | Relay CH1 ON, CH2 ON, LED OFF, OLED `GERAH 90%` + `GERAH - kipas ON` |
| 5 | `L,5,NYAMAN,80` | `A,5,NYAMAN,AI` | CH1 ON, CH2 OFF, LED OFF |
| 6 | `L,6,BOROS,75` | `A,6,BOROS,AI` | CH1 OFF, CH2 OFF, LED kedip cepat 2 Hz, OLED `BOROS! lampu OFF` |
| 7 | `L,7,KOSONG,88` | `A,7,KOSONG,AI` | semua OFF, OLED `KOSONG - hemat` |
| 8 | `L,8,WASPADA,70` | `A,8,WASPADA,AI` | relay OFF, LED menyala tetap, OLED `WASPADA!` |
| 9 | (diam 15 detik) | `S,WDT,NO_AI` | relay OFF, LED kedip lambat, OLED `AI OFFLINE` |
| 10 | `L,9,PANAS,50` | `S,ERR,BAD_LABEL` | tidak ada perubahan |
| 11 | `X,1` atau `halo` | `S,ERR,BAD_CMD` | tidak ada perubahan |
| 12 | `M,10,FOO` | `S,ERR,BAD_MODE` | tidak ada perubahan |
| 13 | `M,11,LOG` | `A,11,-,LOG` | semua aktuator OFF, OLED `[LOG]` + `REC:<label>` |
| 14 | `L,12,GERAH,90` (di mode LOG) | `A,12,GERAH,LOG` | aktuator **tetap OFF** (label hanya dicatat) |
| 15 | ketik > 63 karakter lalu Enter | `S,ERR,LINE_TOO_LONG` | tidak ada perubahan |

Catatan uji:
- Baris `D,...` tetap mengalir 1 Hz selama semua uji (bukti loop tidak memblok).
- Untuk uji 4–8, kirim perintah berikutnya dalam < 15 detik. Kalau lebih, watchdog memicu `NO_AI` (itu benar).
- Setelah watchdog, kirim `L` lagi: aktuator langsung mengikuti label baru.
- Ubah kondisi sensor (tutup LDR, gerak di depan PIR, tangan di depan IR) di mode AI **tanpa** mengirim `L`: relay/LED **tidak boleh** berubah. Ini bukti tidak ada threshold sensor (rubrik B4).

## 6. Pemakaian bersama Python

- Rekam dataset: `python -m app.collect --port COM3 --label NYAMAN --minutes 7 --session-num 1`
- Live: `python -m app.bridge --port COM3` (kirim `P` dan `M,AI` saat start, lalu `L` tiap 3 detik setelah window pertama penuh).
- Membuka port dari PC biasanya me-reset ESP32. Bridge dan collect mengirim ulang mode saat menerima `H`.

## Mode Wokwi

Untuk menguji protokol Serial dan OLED di Wokwi sebelum upload ke alat fisik, ubah `#define MODE_WOKWI 0` menjadi `1` di `pins.h`:

- Sensor suhu memakai DHT22.
- Relay menjadi active-HIGH.
- IR slide-switch menjadi active-HIGH.
- Pesan hello menjadi `H,ENVIRA,1,0.4.0-wokwi`.

Kembalikan ke `0` sebelum upload ke alat fisik. **Dataset hanya direkam dari alat fisik.**


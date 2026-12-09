# Wiring ENVIRASENSE AIoT

Sumber pin: `firmware/envirasense/pins.h` (usulan default SPEC §3). **Semua pin wajib diverifikasi dengan rakitan nyata.** Kalau rakitan berbeda, ubah `pins.h`, tabel ini, dan SPEC §3 bersamaan.

## 1. Tabel pin

| Komponen | Pin modul | ESP32 | Konstanta `pins.h` | Suplai | Catatan |
|---|---|---|---|---|---|
| DHT11 (3-pin) | DATA | GPIO33 | `PIN_DHT` | 3V3 | Modul 3-pin biasanya sudah ada pull-up. Dibaca 1 Hz |
| LDR modul (3-pin) | DO | GPIO34 | `PIN_LDR` | 3V3 | Dibaca `analogRead`: 0 = terang, 4095 = gelap. GPIO34 input-only (ADC1) |
| PIR HC-SR501 | OUT | GPIO32 | `PIN_PIR` | **VIN 5V** | Output 3.3V, aman ke ESP32. 1 = gerak |
| IR obstacle | OUT | GPIO35 | `PIN_IR` | 3V3 | Active-LOW (`IR_ACTIVE_LOW=1`). GPIO35 input-only |
| OLED SSD1306 | SDA | GPIO21 | `PIN_I2C_SDA` | 3V3 | Alamat 0x3C, fallback 0x3D, 128x64 |
| OLED SSD1306 | SCL | GPIO22 | `PIN_I2C_SCL` | 3V3 | |
| Relay CH1 (lampu) | IN1 | GPIO26 | `PIN_RELAY_LAMP` | **VIN 5V** | Active-LOW (`RELAY_ACTIVE_LOW=1`) |
| Relay CH2 (kipas) | IN2 | GPIO27 | `PIN_RELAY_FAN` | **VIN 5V** | Active-LOW |
| LED merah | anode (kaki panjang) | GPIO25 via resistor 220 Ω | `PIN_LED` | - | Katode ke GND |

Semua GND (DHT11, LDR, PIR, IR, OLED, relay, LED) ke **GND ESP32** (GND bersama).

## 2. Catatan daya: VIN 5V vs 3V3

- **VIN** pada DevKit V1 = 5V dari USB (lewat dioda, sekitar 4.7–5V). Pakai untuk **relay** dan **PIR**.
- **3V3** = keluaran regulator ESP32. Pakai untuk DHT11, LDR, IR, OLED. Dengan begitu sinyal output sensor 3.3V dan aman untuk GPIO ESP32.
- **Jangan** suplai LDR/IR/DHT11 dari 5V: output sensor menjadi 5V dan bisa merusak GPIO (ESP32 tidak toleran 5V).
- GPIO34 (LDR) dan GPIO35 (IR) tidak punya pull-up/pull-down internal. Itu aman karena output modul punya driver sendiri.

## 3. Relay active-LOW

- Modul relay 5V ber-optocoupler umumnya **aktif saat IN = LOW**. Firmware memakai `RELAY_ACTIVE_LOW 1`: perintah ON menulis LOW, OFF menulis HIGH.
- Saat boot firmware langsung menulis OFF. **Cek:** setelah reset, kedua relay harus diam (LED indikator relay mati).
- Jika relay langsung ON saat boot, modul kemungkinan active-HIGH: ubah `RELAY_ACTIVE_LOW` ke 0.
- Catatan level 3.3V: ESP32 HIGH = 3.3V, sedangkan VCC relay 5V. Pada sebagian modul, 3.3V belum cukup untuk mematikan optocoupler penuh, sehingga relay "nyangkut" ON atau LED indikator redup. Kalau terjadi: (a) pakai modul yang punya jumper **JD-VCC** (JD-VCC ke 5V, VCC ke 3V3), atau (b) laporkan ke tim firmware untuk opsi OFF = pin di-set INPUT (high-Z).

## 4. Keamanan beban

- Demo memakai beban **DC/USB 5V** saja (lampu LED USB, kipas USB). Potong kabel +5V USB beban, lewatkan di COM–NO relay.
- **Hindari 220 VAC** di breadboard (rubrik B2).
- Pakai kontak **NO** (normally open), supaya beban mati saat ESP32 mati / NO_AI.
- Jangan ambil daya beban dari pin 5V/VIN ESP32 kalau arusnya besar (kipas > 300 mA): pakai power bank/adaptor USB terpisah untuk beban. Sirkuit beban terisolasi lewat kontak relay, jadi GND-nya tidak perlu disambung ke GND ESP32.

## 5. Posisi sensor (SPEC §3)

- **LDR**: mengukur cahaya ruang. Jangan tepat di bawah lampu relay CH1 (umpan balik terlalu kuat). Kunci trimpot setelah kalibrasi.
- **PIR**: menghadap area duduk. Set mode retrigger (jumper **H**), trimpot delay minimum (putar penuh berlawanan jarum jam), kunci trimpot selama collect + demo. Tunggu ±60 detik setelah dinyalakan (warm-up).
- **IR obstacle**: menghadap kursi/area meja. Atur trimpot sensitivitas sampai LED modul menyala saat tangan ±10 cm.
- **DHT11**: jauh dari regulator ESP32, relay, dan beban panas. Jangan pakai hair dryer/solder sebagai sumber panas.
- **OLED**: terlihat kamera saat video demo.

## 6. Checklist verifikasi wiring (isi saat rakit)

- [ ] Pin di rakitan = `pins.h` (cek tiap baris `// VERIFIKASI dengan rakitan`).
- [ ] Semua GND terhubung ke GND ESP32.
- [ ] Relay + PIR dari VIN 5V. DHT11, LDR, IR, OLED dari 3V3.
- [ ] Tidak ada output sensor yang bertegangan 5V ke GPIO (ukur dengan multimeter: maks 3.3V).
- [ ] Serial Monitor 115200: muncul `H,ENVIRA,1,0.3.0` lalu `D,...` tiap 1 detik.
- [ ] DHT11: `t`, `h` bukan `nan` (sesekali `nan` boleh).
- [ ] LDR: tutup sensor -> `ldr_raw` = 4095; senter/lampu -> 0.
- [ ] PIR: lambaikan tangan -> `pir` = 1, diam ±5 detik -> 0.
- [ ] IR: tangan di depan sensor -> `ir_raw` berubah (catat polaritas: 0 atau 1 saat ada objek). Samakan `IR_ACTIVE_LOW` di `pins.h` dan `app/features.py`.
- [ ] OLED menyala dan menampilkan `[LOG]` + reading.
- [ ] Setelah boot, relay OFF. `M,1,AI` lalu `L,2,GERAH,90` -> CH1 + CH2 ON. `L,3,KOSONG,90` -> semua OFF.
- [ ] Polaritas `RELAY_ACTIVE_LOW` benar (lihat §3).
- [ ] LED: `L,4,WASPADA,90` -> menyala; `L,5,BOROS,90` -> kedip cepat.
- [ ] Watchdog: setelah `L`, diam 15 detik -> `S,WDT,NO_AI`, relay OFF.
- [ ] Beban DC terpasang di COM–NO, tidak ada kabel AC.
- [ ] Foto wiring disimpan di `report/assets/` (rubrik B5).

## Mode Wokwi

`pins.h`: `#define MODE_WOKWI 1` → DHT22, `RELAY_ACTIVE_LOW 0` (RELAY_ON = HIGH), IR slide-switch `IR_ACTIVE_LOW 0`. Pin sama dengan fisik. Hello berisi `0.4.0-wokwi`.
Jika bridge dipakai dengan Wokwi, set env `ENVIRA_IR_ACTIVE_LOW=0`. **Dataset CSV hanya dari alat fisik (`MODE_WOKWI 0`).**

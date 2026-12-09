> **Catatan 2026-12-03:** dokumen ini arsip ideasi. Tim mengunci tema **ENVIRASENSE AIoT** (hardware sudah dirakit). Lihat `docs/SPEC.md`.

# 01 — Ideasi Tema SIC 8 Stage 3 (AI/ML + IoT ESP32)

> Status: **DRAFT usulan ideation-scout**. Tema belum dikunci. Setelah tim memilih, isi `docs/SPEC.md`.
> Tanggal riset harga: 2026-12-01 (snapshot hasil pencarian web; semua harga **perlu verifikasi** di halaman produk sebelum beli).
> Acuan: `.claude/skills/sic-rubric-check/SKILL.md` section A–D dan H. Guideline PDF menang bila ada konflik.

## 0. Asumsi (WAJIB dikonfirmasi tim)

| # | Asumsi | Dampak bila salah |
|---|---|---|
| AS1 | Kit standar berisi: ESP32 DevKit, DHT11, LDR, PIR HC-SR501, LED, buzzer, modul relay 1 channel, OLED 0.96" I2C SSD1306, breadboard, jumper, resistor. | Komponen yang tidak ada harus masuk BOM beli. |
| AS2 | Modul relay 1ch bisa di-drive dari GPIO 3.3V ESP32 (umumnya modul optocoupler, sering active-LOW). | Perlu transistor driver / modul lain. |
| AS3 | Tim punya laptop yang bisa menjalankan broker MQTT lokal / pakai broker publik + Python + Streamlit. | Inference Python via MQTT tidak bisa; pakai Serial atau Edge Impulse. |
| AS4 | Semua beban aktuator yang di-switch relay adalah **DC 5V** (kipas kecil, lampu LED USB). Tidak ada beban AC 220V. | Bila memakai AC wajib proteksi; tidak disarankan. |
| AS5 | Harga diambil dari snippet hasil pencarian marketplace (Tokopedia/Lazada), **belum termasuk ongkir**. | Total bisa naik Rp20–40 ribu per toko (estimasi, perlu verifikasi). |
| AS6 | Tim punya akses ke pintu/lemari yang boleh ditempeli sensor (untuk Ide 2), atau membuat pintu tiruan. | Data Ide 2 harus pakai mock door. |

Catatan rubrik umum yang berlaku untuk semua ide:
- **B4**: aktuator hanya dari `label → aksi` (lookup). Tidak boleh ada `if (sensor > x)` yang mengendalikan output.
- **C6**: split train/test **per sesi** (bukan acak per baris), karena data berbentuk window time-series. Window **tidak overlap** antara train dan test.
- **D6**: akurasi mendekati 100% harus dijelaskan. Ide di bawah sengaja punya minimal satu pasangan kelas yang mirip.
- Target data: **≥300 baris setelah cleaning** (rubrik minimum 150), tiap kelas idealnya ≥20% (rubrik flag bila <15%).

---

## Ide 1 — FanCare: Deteksi Dini Kerusakan Kipas dari Getaran + Arus

**Kategori:** Predictive Alert (predictive maintenance mini)

### 1.1 Masalah nyata
Kipas angin, exhaust fan kamar mandi, kipas pendingin PC/printer di lab kampus, dan blower di UMKM biasanya baru diperbaiki setelah rusak total (bunyi keras, macet, motor panas). Gejala awal seperti bilah tidak seimbang (berdebu/retak), gesekan benda asing, dan dudukan kendur sebenarnya terlihat dari pola getaran dan arus motor. Proyek ini mendemonstrasikan prinsip yang sama dengan predictive maintenance di industri, tetapi pada kipas DC 5V yang aman.

### 1.2 Sensor & fitur
| Sensor | Status | Sinyal mentah |
|---|---|---|
| MPU6050 (akselerometer + gyro 3 sumbu), ditempel di rumah kipas | beli | ax, ay, az, gx, gy, gz (sampling cepat di ESP32, mis. ~200–500 Hz; perlu uji kemampuan I2C) |
| INA219, seri di jalur 5V kipas | beli | arus (mA), tegangan bus (V) |
| DHT11 (opsional, suhu sekitar motor) | kit | suhu, kelembapan (lambat, hanya konteks) |
| MAX4466 mikrofon (opsional) | beli opsional | amplitudo suara |

Fitur per window **2 detik** (dihitung di ESP32, dikirim 1 baris per window):
- `acc_rms_x/y/z`, `acc_std_mag`, `acc_peak_mag`, `crest_factor` (= peak/RMS), `zero_cross_rate` sumbu dominan.
- `gyro_std_x/y/z`.
- `cur_mean`, `cur_std`, `cur_max`, `cur_slope` (selisih awal-akhir window).
- `pwr_mean` (V × I).
- (opsional) `snd_rms`, `snd_peak`.

### 1.3 Label & cara memicu (aman, reproducible)
| Label | Cara memicu | Catatan keamanan |
|---|---|---|
| `Normal` | Kipas bersih, terpasang rapat dengan double tape busa ke papan dasar. | — |
| `Tidak_Seimbang` | Tempel 1 klip kertas / koin kecil dengan selotip di **satu** bilah (variasikan 2–3 berat beban antar sesi). | Kipas dimatikan saat menempel. Pastikan beban terikat kuat. |
| `Gesekan` | Selipkan strip kertas HVS tipis lewat kisi sehingga ujungnya menyentuh bilah yang berputar. Variasikan kedalaman sentuhan. | Kipas 5V berbilah plastik dengan kisi; jari tidak masuk ke kisi; pakai pinset. |
| `Dudukan_Longgar` | Lepas double tape, letakkan kipas di atas spons/lap tanpa pengikat (atau 1 sekrup dikendurkan). | — |

Estimasi waktu collect (≥300 baris): window 2 s ⇒ 30 baris/menit. Per kelas: 5 sesi × 2 menit = 300 baris/kelas, total 1.200 baris. Waktu efektif ±40 menit rekam + ±40 menit setup ganti kondisi = **±1,5 jam** (bisa 1 kali pertemuan). Sesi diulang di hari lain untuk uji generalisasi.

### 1.4 Aksi aktuator per label (lookup)
| Label | LED | Buzzer | Relay (power kipas) | OLED |
|---|---|---|---|---|
| `Normal` | hijau | off | ON | "Kipas sehat" + confidence |
| `Tidak_Seimbang` | kuning | beep 1× tiap 10 s | ON | "Periksa bilah / bersihkan" |
| `Dudukan_Longgar` | kuning kedip | off | ON | "Kencangkan dudukan" |
| `Gesekan` | merah | alarm | **OFF** (proteksi) | "Benda asing! Kipas dihentikan" |

Untuk menghindari relay "berkedip", aksi `Gesekan → relay OFF` diambil dari label hasil voting N prediksi terakhir (mis. 3 dari 5). Voting dilakukan atas **label model**, bukan nilai sensor, jadi tetap patuh B4.

### 1.5 Kenapa ML > if-else
- Tidak ada satu nilai ambang tunggal: `Tidak_Seimbang` dan `Dudukan_Longgar` sama-sama menaikkan RMS getaran. Bedanya ada pada kombinasi sumbu (getaran radial periodik vs broadband), crest factor, dan gyro.
- `Gesekan` menaikkan arus **dan** noise getaran, tetapi kenaikan arus kecil dan tumpang tindih dengan variasi antar-unit kipas. Model memakai korelasi arus × getaran.
- Ambang bergantung pada tegangan suplai, jenis permukaan, dan unit kipas. Model dilatih pada beberapa sesi lebih tahan variasi dibanding angka yang di-tune manual.
- 10–15 fitur sekaligus. Decision tree/Random Forest menunjukkan fitur penting secara eksplisit (bahan insight D5).

### 1.6 Lokasi inference
**Disarankan: Python (scikit-learn) via MQTT.** ESP32 menghitung fitur per window (getaran berfrekuensi tinggi tidak dikirim mentah), mengirim JSON fitur ke `sic/<tim>/sensor`. Python memprediksi dan mengirim label ke `sic/<tim>/prediction`. ESP32 melakukan lookup aksi. Alasan: evaluasi lengkap (classification_report, confusion matrix) mudah, dashboard Streamlit langsung baca, dan feature importance bisa ditampilkan.
**Alternatif/bonus:** Edge Impulse (blok spectral analysis untuk akselerometer) on-device. Ini jadi cadangan bila WiFi demo tidak stabil.

### 1.7 Peluang LLM assistant
- Contoh pertanyaan: *"Kenapa kipas tadi dimatikan, dan apa yang harus saya cek?"*
- Konteks yang dikirim: label terbaru + confidence, 20 label terakhir dengan timestamp, ringkasan fitur window terakhir (`acc_rms`, `cur_mean`), dan tabel tetap "label → saran perawatan".
- Anti-halusinasi (H2/H3): prompt melarang menyebut angka di luar konteks. Bila histori kosong, jawab "data tidak tersedia". Disclaimer: bukan pengganti teknisi.

### 1.8 Risiko teknis & mitigasi
| Risiko | Mitigasi |
|---|---|
| Sampling MPU6050 via I2C tidak cukup cepat untuk frekuensi putar kipas (kipas kecil bisa ribuan RPM) | Pakai fitur statistik (RMS, std, crest) yang tetap informatif walau aliasing. I2C 400 kHz. Ukur sampling rate aktual dan dokumentasikan. Opsi Edge Impulse. |
| Arus kipas + relay + OLED membebani pin 5V ESP32 | Ukur arus kipas dengan INA219. Bila mepet, pakai suplai 5V USB terpisah dengan GND bersama. |
| Kelas terlalu mudah dipisah (akurasi ~100%) | Variasikan berat beban, kedalaman gesekan, dan permukaan antar sesi. Split per sesi. Jelaskan di laporan bila tetap tinggi. |
| Beban di bilah terlepas saat berputar | Selotip kuat, beban kecil (klip), kipas ada kisi, tutup dengan wadah plastik bening saat merekam. |
| Getaran meja/lingkungan ikut terekam | Rekam di meja yang sama; tambah sesi dengan gangguan ringan (ketukan meja) sebagai augmentasi real. |

### 1.9 BOM tambahan
| Komponen | Qty | Harga satuan (Rp) | Subtotal (Rp) | Sumber / status |
|---|---|---|---|---|
| MPU6050 GY-521 | 1 | 29.000 | 29.000 | Tokopedia khursiot (snapshot, perlu verifikasi) |
| INA219 26V 3.2A I2C | 1 | 22.900 | 22.900 | Tokopedia efst (snapshot, perlu verifikasi) |
| Kipas DC 5V 40×40×10 mm | 2 | 9.595 | 19.190 | Tokopedia DW-Store (snapshot; listing sepi, perlu verifikasi) |
| Jumper tambahan + double tape busa | 1 set | 15.000 | 15.000 | estimasi, perlu verifikasi |
| GY-MAX4466 (opsional) | 1 | 17.500 | (17.500) | Tokopedia ichibot, harga diskon (perlu verifikasi) |
| **Subtotal** | | | **86.090** (103.590 dengan opsional) | |

### 1.10 Skor
| Relevansi | Collect data | Separabilitas | Wow demo | Risiko HW (5=aman) | Biaya (5=murah) | **Total** |
|---|---|---|---|---|---|---|
| 4 | 5 | 4 | 5 | 4 | 5 | **27** |

---

## Ide 2 — PintuGuard: Klasifikasi Aktivitas Pintu Kamar Kos dari Getaran

**Kategori:** Smart Security

### 2.1 Masalah nyata
Pencurian di kos/kontrakan mahasiswa sering terjadi saat penghuni pergi atau tidur. Sensor pintu magnet biasa hanya tahu "terbuka/tertutup". Sensor ini tidak bisa membedakan tamu yang mengetuk, penghuni yang membuka normal, dan percobaan congkel/dobrak yang belum membuka pintu. Padahal kasus terakhir adalah yang paling penting dideteksi lebih awal.

### 2.2 Sensor & fitur
| Sensor | Status | Sinyal |
|---|---|---|
| MPU6050 di daun pintu dekat gagang | beli | akselerasi & gyro 3 sumbu |
| Reed switch MC-38 di kusen | beli | status pintu (0/1) |
| PIR HC-SR501 menghadap area depan pintu (sisi dalam) | kit | gerak (0/1) |
| LDR (opsional, konteks siang/malam) | kit | intensitas cahaya |

Fitur per window **2 detik**: `acc_peak_mag`, `acc_std_mag`, `n_peaks` (jumlah impuls), `inter_peak_mean` (ritme ketukan), `gyro_z_std` (rotasi engsel), `gyro_z_integral` (sudut buka), `reed_state`, `reed_changes`, `pir_count`, `ldr_mean`.

### 2.3 Label & cara memicu
| Label | Cara memicu | Keamanan |
|---|---|---|
| `Diam` | Pintu tertutup tanpa interaksi. Variasikan dengan langkah kaki di dekat pintu dan ketukan meja di ruangan. | — |
| `Buka_Normal` | Penghuni memutar gagang dan membuka/menutup pintu wajar. Variasi kecepatan, 3+ orang berbeda. | — |
| `Ketukan` | Mengetuk 2–5 kali dengan buku jari, ritme bervariasi, 3+ orang. | — |
| `Paksa` | **Simulasi aman**: menggoyang-goyang gagang dengan cepat saat terkunci, mendorong daun pintu berulang dengan telapak tangan, mencungkil celah dengan penggaris plastik. **Tidak** mendobrak sungguhan. | Tidak merusak pintu kos. Bila memakai pintu kos, minta izin pemilik. Lebih aman pakai pintu lemari atau mock door (papan triplek + engsel). |

Estimasi waktu collect: kejadian ±2–4 s + jeda reset ⇒ ±10–15 window/menit untuk kelas event. Target 90–100 window per kelas event (3 kelas) + 100 window `Diam` ⇒ **±400 baris dalam ±60–75 menit** rekam, dibagi 3–4 sesi/orang.

### 2.4 Aksi aktuator per label
| Label | Aksi |
|---|---|
| `Diam` | LED hijau redup, OLED "Aman" |
| `Buka_Normal` | LED hijau kedip 1×, OLED "Pintu dibuka" + jam |
| `Ketukan` | Buzzer chime pendek (2 nada), OLED "Ada tamu" |
| `Paksa` | Buzzer alarm kontinu, LED merah, relay ON lampu/sirene DC 5V, OLED "PERINGATAN" |

### 2.5 Kenapa ML > if-else
- `Ketukan` dan `Paksa` sama-sama menghasilkan puncak akselerasi tinggi tanpa reed berubah. Bedanya ada pada ritme (interval antar impuls), durasi, sumbu dominan, dan rotasi gyro. Ambang tunggal pada `acc_peak` akan salah.
- `Buka_Normal` yang dibanting bisa mirip `Paksa` pada amplitudo. Pembedanya kombinasi `reed_changes`, `gyro_z_integral`, dan pola sebelum pintu terbuka.
- Pola orang berbeda-beda. Model belajar dari beberapa orang dan beberapa sesi.

### 2.6 Lokasi inference
**Python via MQTT** (fitur dihitung di ESP32). Ini dipilih karena perlu dashboard log kejadian dan evaluasi scikit-learn. Edge Impulse cocok sebagai alternatif (motion classification adalah kasus klasik EI) dan keunggulannya alarm tetap jalan tanpa WiFi.

### 2.7 Peluang LLM assistant
- Contoh: *"Apa saja yang terjadi di pintu kamar saya selama saya kuliah tadi siang?"*
- Konteks: log kejadian (timestamp, label, confidence) rentang waktu yang ditanya, jumlah per label, status `reed` terakhir.
- Bila tidak ada log pada rentang itu → "data tidak tersedia". Disclaimer: bukan pengganti sistem keamanan/aparat.

### 2.8 Risiko & mitigasi
| Risiko | Mitigasi |
|---|---|
| Kabel I2C panjang dan bergerak di daun pintu menyebabkan I2C error | ESP32 + MPU6050 + baterai/powerbank ikut ditempel di daun pintu (kabel pendek). Reed di kusen dengan kabel ke ESP32 via cable tie. |
| Izin menempel di pintu kos | Mock door (triplek + engsel) atau pintu lemari. Untuk demo, sebutkan domain shift di laporan. |
| Kelas `Paksa` disimulasikan sehingga tidak 100% mewakili kejadian nyata | Jelaskan sebagai batasan. Variasikan 3 cara simulasi. |
| PIR HC-SR501 punya waktu tahan dan delay (diatur via trimpot) | Set waktu tahan minimum. PIR hanya fitur pendukung. |
| Kelas tidak seimbang (`Diam` mendominasi) | Rekam terstruktur per kelas. Target proporsi seimbang. |

### 2.9 BOM tambahan
| Komponen | Qty | Harga (Rp) | Subtotal (Rp) | Sumber / status |
|---|---|---|---|---|
| MPU6050 GY-521 | 1 | 29.000 | 29.000 | Tokopedia khursiot (sama dengan Ide 1; perlu verifikasi) |
| Reed switch MC-38 | 1 | 6.000 | 6.000 | Tokopedia cncstorejogja (listing tipe NC; listing lain Rp23.000; perlu verifikasi tipe NO/NC) |
| Jumper panjang + cable tie + double tape | 1 set | 15.000 | 15.000 | estimasi, perlu verifikasi |
| **Subtotal** | | | **50.000** | |

### 2.10 Skor
| Relevansi | Collect | Separabilitas | Wow | Risiko HW | Biaya | **Total** |
|---|---|---|---|---|---|---|
| 5 | 4 | 4 | 5 | 3 | 5 | **26** |

---

## Ide 3 — HematKos: Deteksi Pemborosan Listrik Kamar Kos

**Kategori:** Smart Energy

### 3.1 Masalah nyata
Banyak kos memakai listrik token/prabayar. Kipas, lampu, dan charger sering dibiarkan menyala saat kamar kosong. Kesulitan utama: sensor PIR **tidak** mendeteksi orang yang diam (belajar, tidur). Akibatnya otomasi berbasis PIR sering mematikan perangkat saat orang masih ada.

### 3.2 Sensor & fitur
| Sensor | Status | Sinyal |
|---|---|---|
| INA219 di jalur 5V beban USB (kipas USB + lampu LED USB sebagai proksi peralatan kamar) | beli | arus, tegangan |
| PIR HC-SR501 | kit | gerak |
| LDR | kit | cahaya |
| DHT11 | kit | suhu, kelembapan (napas/penghuni menaikkan sedikit; fitur lemah) |

Fitur per window **10 detik** + konteks 60 detik: `cur_mean`, `cur_std`, `pir_count_10s`, `pir_count_60s`, `sec_since_last_motion`, `ldr_mean`, `ldr_std`, `temp_slope_60s`, `hum_slope_60s`.

### 3.3 Label & cara memicu (ground truth = kondisi nyata, bukan ambang)
| Label | Cara memicu |
|---|---|
| `Kosong_Hemat` | Semua orang keluar, beban dimatikan manual. |
| `Aktif` | Orang beraktivitas (berjalan, merapikan), beban menyala. |
| `Diam_Ada_Orang` | Orang duduk membaca/mengetik/berbaring diam, beban menyala. |
| `Kosong_Boros` | Orang keluar, beban dibiarkan menyala. |

Estimasi collect: 6 baris/menit. Per kelas 4 sesi × 12 menit ≈ 290 baris; total ±1.150 baris, **±3,5–4 jam** rekam (bisa paralel sambil belajar). Tidak ada risiko bahaya. Catat ground truth manual (lembar log jam masuk/keluar).

### 3.4 Aksi aktuator
| Label | Aksi |
|---|---|
| `Kosong_Hemat` | LED hijau, OLED "Hemat" |
| `Aktif` | LED off, OLED "Dipakai" |
| `Diam_Ada_Orang` | LED biru/kuning redup, relay tetap ON, OLED "Ada orang (diam)" |
| `Kosong_Boros` | Buzzer beep, relay OFF beban (kipas/lampu USB), OLED "Beban dimatikan" |

### 3.5 Kenapa ML > if-else
Pasangan sulit adalah `Diam_Ada_Orang` vs `Kosong_Boros`. PIR keduanya hampir 0 dan beban keduanya menyala. Pembedanya: pola PIR jarang tapi tidak nol dalam 60 s, fluktuasi LDR (bayangan tubuh), dan tren suhu/lembap kecil. Aturan "PIR 0 selama X menit" mematikan beban saat orang tidur. Catatan jujur: `Kosong_Hemat` vs lainnya hampir trivial (arus ≈ 0). Laporkan sebagai batasan dan fokus insight pada pasangan sulit.

### 3.6 Lokasi inference
**Python via MQTT.** Fitur temporal 60 s mudah dihitung di Python, dashboard menampilkan estimasi energi terbuang (Wh dari INA219).

### 3.7 Peluang LLM
- Contoh: *"Berapa lama kipas saya menyala saat kamar kosong hari ini?"*
- Konteks: durasi per label hari ini, total Wh per label (dari INA219), label terbaru. Tanpa data tarif listrik di konteks → LLM tidak boleh menyebut rupiah.

### 3.8 Risiko & mitigasi
| Risiko | Mitigasi |
|---|---|
| Beban USB hanya proksi peralatan AC sungguhan → relevansi dipertanyakan | Jelaskan sebagai prototipe aman. AC disebut pengembangan lanjutan dengan modul ukur terisolasi. |
| Waktu collect lama, label manual rawan salah | Log manual + tombol/serial command untuk set label sesi. |
| Sinyal pembeda lemah sehingga akurasi rendah | Tambah fitur temporal. Terima F1 moderat dan jelaskan. |
| Charger fast-charge menaikkan tegangan USB | Tidak pakai HP sebagai beban; INA219 tetap dalam rating bila suplai 5V. |

### 3.9 BOM tambahan
| Komponen | Qty | Harga (Rp) | Subtotal (Rp) | Sumber / status |
|---|---|---|---|---|
| INA219 | 1 | 22.900 | 22.900 | Tokopedia efst (perlu verifikasi) |
| Kipas angin USB mini | 1 | 34.700 | 34.700 | Lazada (halaman trending; perlu verifikasi) |
| Lampu LED USB | 1 | 15.000 | 15.000 | estimasi, perlu verifikasi |
| Breakout/kabel USB untuk sisip INA219 | 1 | 10.000 | 10.000 | estimasi, perlu verifikasi |
| **Subtotal** | | | **82.600** | |

### 3.10 Skor
| Relevansi | Collect | Separabilitas | Wow | Risiko HW | Biaya | **Total** |
|---|---|---|---|---|---|---|
| 4 | 3 | 3 | 3 | 5 | 5 | **23** |

---

## Ide 4 — UdaraKos: Klasifikasi Kondisi Udara Kamar (bukan sekadar suhu)

**Kategori:** Smart Environment (twist dari ide klise suhu-kelembapan)

### 4.1 Masalah nyata
Kamar kos sempit sering berjendela kecil. Udara pengap saat pintu ditutup lama, uap masak/rice cooker, dan bau bahan kimia (pengharum, cairan pembersih, sanitizer) membuat tidak nyaman dan pusing. Label "Panas/Lembap" dari DHT11 saja trivial. Ide ini menggabungkan gas VOC (MQ-135) dan dinamika temporal.

### 4.2 Sensor & fitur
MQ-135 (beli), DHT11 (kit), LDR (kit, konteks jendela/tirai), PIR (kit, jumlah aktivitas).
Fitur per window **10 detik**: `gas_raw_mean`, `gas_delta_baseline` (selisih terhadap baseline awal sesi), `gas_slope_60s`, `gas_std`, `temp_mean`, `hum_mean`, `hum_slope_60s`, `ldr_mean`, `pir_count_60s`.

### 4.3 Label & cara memicu
| Label | Cara memicu | Keamanan |
|---|---|---|
| `Segar` | Jendela + pintu dibuka, kipas menyala. | — |
| `Pengap` | Pintu & jendela ditutup, 1–2 orang di dalam ≥30 menit. | Jangan lebih lama bila tidak nyaman. |
| `Uap_Masak` | Gelas air panas / rice cooker mengepul ±30–50 cm dari sensor. | Hati-hati air panas; tanpa api terbuka. |
| `Bau_Kimia` | Semprot sanitizer/pengharum ruangan sekali ke udara (bukan langsung ke sensor), atau buka tutup spidol permanen. | Ruangan berventilasi setelah sesi; tanpa asap/api. |

Estimasi collect: 6 baris/menit. `Pengap` butuh build-up ±30 menit per sesi dan sensor perlu kembali ke baseline antar sesi. **±5–6 jam tersebar di 2–3 hari** untuk ≥300 baris seimbang. MQ-135 butuh waktu pemanasan sebelum stabil (durasi persis: perlu verifikasi di datasheet).

### 4.4 Aksi aktuator
`Segar` → LED hijau · `Pengap` → LED kuning + OLED "Buka jendela" + relay ON kipas DC · `Uap_Masak` → relay ON kipas DC + OLED "Uap tinggi" · `Bau_Kimia` → buzzer beep + LED merah + OLED "Ventilasi segera".

### 4.5 Kenapa ML > if-else
Nilai MQ-135 mentah bergeser karena suhu/kelembapan dan drift harian. Ambang absolut tidak stabil. `Uap_Masak` dan `Bau_Kimia` sama-sama menaikkan gas. Pembedanya korelasi dengan kenaikan kelembapan dan bentuk kurva (lonjakan cepat-turun vs naik pelan). `Pengap` dikenali dari tren lambat, bukan nilai sesaat.

### 4.6 Lokasi inference
**Python via MQTT.** Butuh fitur baseline dan slope 60 s, serta kalibrasi per sesi.

### 4.7 Peluang LLM
*"Kenapa tadi sore buzzer bunyi, dan kapan udara kamar paling pengap minggu ini?"* Konteks: log label + timestamp, ringkasan gas/hum per jam. LLM tidak boleh mengklaim ppm (sensor tidak terkalibrasi).

### 4.8 Risiko & mitigasi
| Risiko | Mitigasi |
|---|---|
| Output AO modul MQ-135 bisa sampai 5V, sedangkan ADC ESP32 maksimal 3.3V | Pembagi tegangan resistor (kit). |
| Pemanas MQ-135 menarik arus cukup besar dari 5V | Ukur arus; suplai USB yang memadai. |
| Drift + kebocoran antar sesi (baseline berbeda tiap hari) | Fitur relatif terhadap baseline; split per hari/sesi. |
| Collect lambat | Paling berisiko terhadap jadwal. |

### 4.9 BOM tambahan
MQ-135 1 × Rp25.000 (Tokopedia digpart, perlu verifikasi) + resistor kit. **Subtotal Rp25.000.**

### 4.10 Skor
| Relevansi | Collect | Separabilitas | Wow | Risiko HW | Biaya | **Total** |
|---|---|---|---|---|---|---|
| 4 | 2 | 3 | 3 | 3 | 5 | **20** |

---

## Ide 5 — PosturMeja: Asisten Postur Belajar Mahasiswa

**Kategori:** Smart Assistance

### 5.1 Masalah nyata
Mahasiswa duduk berjam-jam di meja kos/perpustakaan dengan laptop. Postur membungkuk berkepanjangan sering memicu keluhan leher-punggung. Pengingat berbasis timer tidak tahu kondisi postur sebenarnya.

### 5.2 Sensor & fitur
2× HC-SR04 (beli) pada tiang di depan meja: satu setinggi kepala, satu setinggi dada. LDR (kit) untuk konteks cahaya meja. PIR (kit) untuk kehadiran.
Fitur per window **5 detik** (tanpa overlap): `d_head_mean/std`, `d_chest_mean/std`, `ratio_head_chest`, `diff_head_chest`, `d_head_min`, `pir_count`, `ldr_mean`.

### 5.3 Label & cara memicu
| Label | Cara memicu |
|---|---|
| `Tegak` | Duduk tegak mengetik/membaca normal. |
| `Membungkuk` | Kepala condong maju ke layar/buku (kepala lebih dekat dari dada). |
| `Bersandar` | Bersandar jauh ke kursi / setengah rebahan. |
| `Tidak_di_Meja` | Kursi kosong / berdiri meninggalkan meja. |

Minimal 3 orang dengan tinggi badan berbeda, 3 sesi × 3 menit per kelas per orang ⇒ ±36 baris/sesi, **±320 baris/kelas, ±2 jam** total. Aman.

### 5.4 Aksi aktuator
`Tegak` → LED hijau · `Membungkuk` → buzzer pendek + OLED "Tegakkan punggung" · `Bersandar` → LED kuning + OLED "Postur santai" · `Tidak_di_Meja` → relay OFF lampu meja LED USB (hemat) + OLED "Istirahat".

### 5.5 Kenapa ML > if-else
Jarak "membungkuk" berbeda per tinggi badan, posisi kursi, dan jarak meja. Model belajar dari rasio/selisih dua sensor dan variabilitasnya, bukan satu angka jarak. Pantulan ultrasonik dari rambut/kain bervariasi (std ikut jadi fitur). Catatan: separabilitas cenderung tinggi sehingga risiko akurasi ~100% (D6) perlu dijelaskan; tambahkan variasi orang/kursi.

### 5.6 Lokasi inference
Python via MQTT, atau Edge Impulse on-device karena fiturnya ringan. Python lebih mudah untuk evaluasi lintas-orang (leave-one-person-out).

### 5.7 Peluang LLM
*"Berapa persen waktu belajar saya hari ini dengan postur membungkuk?"* Konteks: durasi per label hari ini, jumlah peringatan, sesi terakhir.

### 5.8 Risiko & mitigasi
| Risiko | Mitigasi |
|---|---|
| Echo HC-SR04 5V ke GPIO 3.3V | Pembagi tegangan resistor. |
| Crosstalk 2 sensor ultrasonik | Trigger bergantian dengan jeda. |
| Pembacaan noise/nol di permukaan miring | Median filter per window; fitur std. |
| Terlalu mudah dipisah | Variasi orang, kursi, pakaian; evaluasi per orang. |

### 5.9 BOM tambahan
| Komponen | Qty | Harga (Rp) | Subtotal (Rp) | Sumber / status |
|---|---|---|---|---|
| HC-SR04 | 2 | 12.700 | 25.400 | snapshot Tokopedia (toko tidak teridentifikasi) — estimasi, perlu verifikasi |
| Lampu LED USB meja | 1 | 15.000 | 15.000 | estimasi, perlu verifikasi |
| **Subtotal** | | | **40.400** | |

### 5.10 Skor
| Relevansi | Collect | Separabilitas | Wow | Risiko HW | Biaya | **Total** |
|---|---|---|---|---|---|---|
| 4 | 4 | 3 | 4 | 4 | 5 | **24** |

---

## 6. Tabel Perbandingan

| # | Ide | Kategori | Sensor (beli*) | Label | Aktuator utama | Biaya tambahan (Rp) | Rel | Col | Sep | Wow | HW | Biaya | **Total** |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | FanCare | Predictive Alert | MPU6050*, INA219*, (DHT11, MAX4466* opsional) | Normal, Tidak_Seimbang, Gesekan, Dudukan_Longgar | Relay putus kipas, buzzer, LED, OLED | 86.090 (103.590 + opsional) | 4 | 5 | 4 | 5 | 4 | 5 | **27** |
| 2 | PintuGuard | Smart Security | MPU6050*, MC-38*, PIR, LDR | Diam, Buka_Normal, Ketukan, Paksa | Buzzer alarm/chime, LED, relay sirene/lampu DC, OLED | 50.000 | 5 | 4 | 4 | 5 | 3 | 5 | **26** |
| 3 | HematKos | Smart Energy | INA219*, PIR, LDR, DHT11 | Kosong_Hemat, Aktif, Diam_Ada_Orang, Kosong_Boros | Relay putus beban USB, buzzer, OLED | 82.600 | 4 | 3 | 3 | 3 | 5 | 5 | **23** |
| 4 | UdaraKos | Smart Environment | MQ-135*, DHT11, LDR, PIR | Segar, Pengap, Uap_Masak, Bau_Kimia | Relay kipas DC, buzzer, LED, OLED | 25.000 | 4 | 2 | 3 | 3 | 3 | 5 | **20** |
| 5 | PosturMeja | Smart Assistance | 2× HC-SR04*, LDR, PIR | Tegak, Membungkuk, Bersandar, Tidak_di_Meja | Buzzer, LED, relay lampu meja, OLED | 40.400 | 4 | 4 | 3 | 4 | 4 | 5 | **24** |

Skala 1–5. HW = risiko hardware (5 = paling aman). Biaya 5 = paling murah. Semua ide jauh di bawah batas Rp1.000.000.

Catatan ESP32-CAM: tidak diusulkan sebagai ide utama. Collect dataset gambar ≥3 kelas + pipeline vision menambah risiko jadwal, sedangkan rubrik tidak mewajibkannya.

## 7. Rekomendasi

### Utama: **Ide 1 — FanCare** (skor 27)
- **Implementasi 50%** (rangkaian 20% + kode & AI/ML 30%):
  - Data paling terkontrol dan reproducible. Tiap kelas bisa dipicu ulang di meja dalam hitungan detik, sehingga ≥300 baris seimbang tercapai dalam 1 pertemuan (C1–C3).
  - Ada pasangan kelas yang benar-benar mirip (`Tidak_Seimbang` vs `Dudukan_Longgar`), sehingga confusion matrix punya cerita (D5) dan argumen "ML > threshold" kuat (A4).
  - Aktuator bermakna: model **mematikan kipas via relay** saat `Gesekan`. Ini output fisik yang jelas untuk video (J2), semua lewat lookup label (B4). Semua beban DC 5V (B2 aman).
- **Dokumentasi 40%**: narasi predictive maintenance mudah dijelaskan di laporan dan video. Feature importance memberi bahan insight. LLM bisa menjawab "apa yang harus dicek" dengan konteks label.
- **Struktur 10%**: masalah, data, output prediksi, dan komponen I/O terdefinisi jelas (A2).

### Cadangan: **Ide 2 — PintuGuard** (skor 26)
- Relevansi paling tinggi untuk konteks kos dan wow-factor tinggi. Komponen inti (MPU6050) **sama** dengan Ide 1, jadi pembelian tidak terbuang bila tim pindah tema. Tambahan hanya MC-38 + kabel.
- Kelemahan dibanding Ide 1: butuh izin/mock door, kabel di daun pintu bergerak (risiko I2C), dan kelas `Paksa` hanya simulasi.

Total bila membeli komponen untuk utama + cadangan (MPU6050 dipakai bersama, tanpa MAX4466): **Rp107.090**, belum termasuk ongkir (lihat `docs/bom.csv`).

## 8. Langkah berikutnya
1. Tim konfirmasi asumsi AS1–AS6 dan pilih tema.
2. Verifikasi harga + stok di halaman produk, lalu pesan (MPU6050, INA219, kipas 5V; MC-38 bila ingin cadangan siap).
3. Isi `docs/SPEC.md` (label, pin, topik, payload, window).
4. Uji cepat sampling rate MPU6050 via I2C di ESP32 sebelum mengunci fitur.

## 9. Sumber harga (snapshot WebSearch 2026-12-01, perlu verifikasi)
- MPU6050 GY-521 Rp29.000 — https://tokopedia.com/khursiot/gy-521-mpu-6050-3-axis-accelerometer-gyroscope-arduino-raspberry-pi (kisaran listing lain Rp18.900–79.000)
- INA219 Rp22.900 — https://www.tokopedia.com/efst/ina219-current-sensor-arus-dc-26v-3a-i2c-12bit-adc
- Kipas DC 5V 40×40×10 Rp9.595 — https://www.tokopedia.com/dw-store/etalase/sold
- GY-MAX4466 Rp17.500 (diskon) — https://www.tokopedia.com/ichibot/gy-max4466-max4466-sound-sensor-suara-modul
- MC-38 Rp6.000 — https://www.tokopedia.com/cncstorejogja/sensor-pintu-jendela-door-window-magnet-magnetic-reedswitch-mc-38-mc38
- MQ-135 Rp25.000 — https://www.tokopedia.com/digpart/mq-135-mq135-modul-sensor-gas-dan-kualitas-udara
- Kipas USB mini Rp34.700 — https://www.lazada.co.id/trending/Desk-Fans-Top-AddToCart/791305487
- HC-SR04 kisaran Rp10.477–34.500 (dipakai Rp12.700; toko tidak teridentifikasi dari snippet) — hasil pencarian Tokopedia, mis. https://www.tokopedia.com/kivala/ultrasonic-sensor-hc-sr04-arduino-raspberry
- Item bertanda "estimasi, perlu verifikasi" (jumper/double tape, lampu LED USB, breakout USB) tidak dicari harganya; angka adalah perkiraan kasar.

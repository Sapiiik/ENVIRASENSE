# Naskah Video Demo — ENVIRASENSE AIoT (Larping Legends)

Target durasi: **±6 menit** (batas 3–7 menit). Format: .mp4, 1080p.
Urutan mengikuti 7 poin wajib guideline + demo AI Assistant singkat sebagai tambahan.
Angka yang disebut harus sama dengan laporan (`Laporan_Akhir_ENVIRASENSE_Larping_Legends.docx`).

Pembicara: **Zaim** (ketua, integrasi & uji end-to-end) · **Syafiq** (dataset, ML, AI Assistant) · **Rizky** (hardware, wiring, firmware) · **Vyra** (dashboard, dokumentasi, video).

## Shot list dan narasi

| No | Waktu | Visual / Shot | Narasi | Siapa |
|---|---|---|---|---|
| 1 | 0:00–0:25 | Keempat anggota di depan meja rangkaian. Teks judul + nama tim + Telkom University Jakarta | "Halo, kami tim Larping Legends dari Telkom University Jakarta. Proyek kami ENVIRASENSE AIoT, Smart Indoor Environmental Monitoring and Adaptive Control System. Saya Zaim, ketua tim, bersama Syafiq, Rizky, dan Vyra." | Zaim |
| 2 | 0:25–0:55 | B-roll kamar: lampu menyala tanpa orang; orang membaca diam; teks "PIR tidak melihat orang diam" | "Di kamar kos, lampu dan kipas sering dibiarkan menyala saat kosong. Saklar otomatis satu sensor juga sering salah, karena PIR tidak mendeteksi orang yang duduk diam. Kami memakai empat sensor dan model machine learning untuk mengenali empat kondisi: KOSONG, BOROS, NYAMAN, dan GERAH. Label itulah yang mengatur lampu dan kipas." | Zaim |
| 3 | 0:55–1:40 | Close-up rangkaian, kamera pindah per komponen: DHT11, LDR, PIR, IR, OLED, relay 2 channel (close-up LED indikator onboard), LED merah. Overlay tabel pin | "Otaknya ESP32 DevKit. DHT11 di GPIO33 membaca suhu dan kelembapan, LDR di GPIO34 membaca terang-gelap, PIR di GPIO32 membaca gerak, dan IR obstacle di GPIO35 mendeteksi orang di meja. Outputnya OLED lewat I2C, relay dua channel di GPIO26 untuk lampu dan GPIO27 untuk kipas, serta LED merah di GPIO25. Untuk demo ini kami belum memasang beban: status kanal lampu dan kipas terlihat dari LED indikator di modul relay dan terdengar dari bunyi kliknya." | Rizky |
| 4 | 1:40–2:20 | Animasi/diagram alur dari laporan (Sensor → Dataset → Fitur → Model → Prediksi → Aktuator). Sisipkan cuplikan sesi rekam (OLED `REC:<label>`) | "Data kami rekam sendiri: 12 sesi, tiga per label, total 5043 baris dari sensor asli. Data diolah menjadi 1392 window 15 detik, 348 per kelas. Kami bandingkan empat model dengan pengujian per sesi agar tidak bocor. Logistic Regression terpilih dengan macro-F1 0,990. Saat live, ESP32 mengirim data tiap detik lewat Serial USB, laptop menghitung fitur dan memprediksi tiap 3 detik, lalu mengirim label balik ke ESP32." | Syafiq |
| 5 | 2:20–2:45 | Layar laptop: terminal `bridge.py` berjalan (baris `D,...`, prediksi, `L,...`), lalu dashboard Streamlit mode **LIVE** | "Ini bridge yang sedang berjalan. Baris D adalah data sensor, dan baris L adalah label yang dikirim ke ESP32. Di dashboard terlihat reading terbaru, label, confidence, probabilitas tiap kelas, dan grafik riwayat." | Vyra |
| 6 | 2:45–3:20 | **Skenario NYAMAN**: Zaim duduk mengetik, lampu menyala. Split screen: OLED + relay + dashboard | "Saya sedang belajar di meja. Label NYAMAN: relay kanal lampu aktif, terlihat dari LED indikator CH1 dan bunyi klik, kanal kipas tetap mati, OLED menampilkan NYAMAN beserta confidence." | Zaim |
| 7 | 3:20–3:55 | **Skenario BOROS**: semua keluar frame, lampu ruang tetap ON. Tampilkan timer di layar (tunggu ±20–40 s) | "Sekarang semua keluar, lampu masih menyala. Dalam sekitar 20 sampai 40 detik, model mengenali BOROS: relay kanal lampu dilepas, LED indikator CH1 padam, LED merah berkedip, OLED menulis BOROS lampu OFF." | Rizky |
| 8 | 3:55–4:15 | **Skenario KOSONG**: matikan lampu ruangan secara manual (ruangan gelap), OLED + dashboard | "Lampu ruangan kami matikan dan tidak ada orang. Prediksi berikutnya berubah menjadi KOSONG, dan kedua relay tetap mati." | Rizky |
| 9 | 4:15–4:50 | **Skenario GERAH**: orang kembali beraktivitas di ruangan panas/lembap (tanpa hair dryer). Tunggu ±20–40 s. Close-up LED indikator CH1 + CH2 menyala | "Kondisi panas dan lembap dengan orang beraktivitas dikenali sebagai GERAH. Relay kanal lampu dan kanal kipas sama-sama aktif, terlihat dari dua LED indikator dan bunyi klik. Semua aksi ini hanya berasal dari label model, tanpa if-else pada nilai sensor." | Zaim |
| 10 | 4:50–5:05 | Hentikan `bridge.py` (Ctrl+C). Tunggu 15 s. OLED `AI OFFLINE`, LED kedip lambat, relay OFF | "Kalau AI berhenti, watchdog ESP32 melepas semua relay setelah 15 detik dan menampilkan AI OFFLINE." | Rizky |
| 11 | 5:05–5:40 | Dashboard panel **AI Assistant**: ketik "Kenapa sistem bilang NYAMAN dan kipas tidak menyala?". Lalu set provider ke offline (atau matikan internet) dan tanya lagi | "Tambahan, dashboard punya AI Assistant berbasis Gemini. Ia hanya menjawab dari data dashboard, angka yang tidak ada di data ditandai oleh guard, dan ia tidak bisa mengendalikan relay. Kalau internet atau API tidak tersedia, sistem memakai jawaban offline otomatis." | Syafiq |
| 12 | 5:40–6:05 | Seluruh tim di depan rangkaian, teks ringkasan angka | "Kesimpulannya, ENVIRASENSE berhasil berjalan end-to-end: sensor, model, prediksi, sampai aktuator. Keterbatasan kami, data baru satu hari dan orang yang duduk diam lebih dari 30 detik bisa terbaca kosong. Ke depan kami akan menambah data dan memindahkan model ke ESP32. Terima kasih, kami Larping Legends." | Vyra (penutup bersama) |

Total ±6:05. Bila melebihi 7 menit, persingkat shot 3 dan 4. Jangan memotong shot 6–10 (inference + aktuator).

## Yang harus terlihat di OLED / relay per label

| Label | OLED baris status | Relay CH1 (lampu) — LED indikator | Relay CH2 (kipas) — LED indikator | LED merah |
|---|---|---|---|---|
| NYAMAN | `NYAMAN` + `NYAMAN <conf>%` | ON | OFF | OFF |
| BOROS | `BOROS! lampu OFF` | OFF | OFF | Kedip cepat 2 Hz |
| KOSONG | `KOSONG - hemat` | OFF | OFF | OFF |
| GERAH | `GERAH - kipas ON` | ON | ON | OFF |
| NO_AI | `AI OFFLINE` | OFF | OFF | Kedip lambat 0.5 Hz |

## Urutan skenario live dan waktu tunggu

1. **NYAMAN**: orang di meja, sesekali bergerak (jangan diam > 30 s, karena bisa terbaca BOROS). Tunggu label stabil.
2. **BOROS**: semua keluar, lampu ruang tetap ON. Tunggu ±20–40 s.
3. **KOSONG**: matikan lampu ruangan secara manual (relay belum tersambung ke lampu, jadi ruangan tidak gelap sendiri). Tunggu ±20–30 s.
4. **GERAH**: orang masuk kembali di ruangan panas/lembap. Tunggu ±20–40 s. Rekam saat ruangan memang panas (sore), jangan memakai hair dryer atau solder.
5. **NO_AI**: hentikan bridge, tunggu 15 s.

Tampilkan timer atau potong (jump cut) saat menunggu, tapi beri teks "dipercepat" agar tetap jujur bahwa ini runtime nyata.

## Checklist teknis rekaman

- [ ] Resolusi 1080p, 30 fps; ekspor .mp4 (H.264), durasi 3–7 menit.
- [ ] Audio: mikrofon eksternal/HP dekat pembicara, ruangan tenang; dekatkan mikrofon ke modul relay saat close-up agar bunyi klik terdengar.
- [ ] Teks layar terbaca: zoom terminal (font ≥ 16 pt) dan browser (125–150%). OLED direkam close-up dan tidak silau.
- [ ] **Tidak ada API key di layar**: tutup `.env`, jangan buka pengaturan secrets, sembunyikan sidebar bila menampilkan kunci.
- [ ] Sembunyikan taskbar dan matikan notifikasi Windows (Focus/Do Not Disturb), tutup aplikasi chat dan email.
- [ ] Tutup Serial Monitor Arduino sebelum menjalankan `bridge.py` (satu port satu proses).
- [ ] PIR sudah warm-up ±60 detik sebelum rekam; trimpot PIR/LDR/IR tidak diubah.
- [ ] Demo inference dan aktuator direkam **live**, bukan mockup atau mode SIMULATION.
- [ ] Angka yang diucapkan cocok dengan laporan (12 sesi, 5043 baris, 1392 window, macro-F1 LOSO 0,990).
- [ ] Setiap anggota tampil dan berbicara sesuai perannya.

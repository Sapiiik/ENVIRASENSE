import os, sys
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = sys.argv[1]
OUT = os.path.join(ROOT, "report", "Laporan_Akhir_ENVIRASENSE_Larping_Legends.docx")
IMG = os.path.join(ROOT, "ml", "reports")

doc = Document()
sec = doc.sections[0]
sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
for m in ("left_margin", "right_margin"):
    setattr(sec, m, Cm(2.5))
sec.top_margin = sec.bottom_margin = Cm(2.5)

st = doc.styles["Normal"]
st.font.name = "Calibri"
st.font.size = Pt(11)
st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
st.paragraph_format.space_after = Pt(6)
st.paragraph_format.line_spacing = 1.15
for lvl, size in ((1, 15), (2, 12.5)):
    h = doc.styles[f"Heading {lvl}"]
    h.font.size = Pt(size)
    h.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    h.font.name = "Calibri"


def field(par, instr, placeholder=""):
    r = par.add_run()
    b = OxmlElement("w:fldChar"); b.set(qn("w:fldCharType"), "begin"); r._r.append(b)
    r2 = par.add_run()
    t = OxmlElement("w:instrText"); t.set(qn("xml:space"), "preserve"); t.text = f" {instr} "; r2._r.append(t)
    r3 = par.add_run()
    s = OxmlElement("w:fldChar"); s.set(qn("w:fldCharType"), "separate"); r3._r.append(s)
    par.add_run(placeholder)
    r4 = par.add_run()
    e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), "end"); r4._r.append(e)


def shade(cell, color):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), color)
    tcPr.append(sh)


def P(text="", bold=False, italic=False, align=None, size=None):
    p = doc.add_paragraph()
    _rich(p, text, bold, italic, size)
    if align: p.alignment = align
    return p


def _rich(p, text, bold=False, italic=False, size=None):
    # **bold** segments
    parts = text.split("**")
    for i, part in enumerate(parts):
        if not part: continue
        r = p.add_run(part)
        r.bold = bold or (i % 2 == 1)
        r.italic = italic
        if size: r.font.size = Pt(size)


def B(items, style="List Bullet"):
    if style == "List Number":  # penomoran manual: selalu mulai dari 1 per daftar
        for n, it in enumerate(items, 1):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.75)
            p.paragraph_format.first_line_indent = Cm(-0.75)
            p.add_run(f"{n}.	")
            p.paragraph_format.tab_stops.add_tab_stop(Cm(0.75))
            _rich(p, it)
        return
    for it in items:
        p = doc.add_paragraph(style=style)
        _rich(p, it)


def H1(t): doc.add_heading(t, level=1)
def H2(t): doc.add_heading(t, level=2)


def caption(kind, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(f"{kind} "); r.italic = True; r.font.size = Pt(9.5)
    field(p, f"SEQ {kind} \\* ARABIC", "#")
    r = p.add_run(f". {text}"); r.italic = True; r.font.size = Pt(9.5)
    return p


def T(header, rows, cap=None, widths=None, fs=9.5):
    if cap: caption("Tabel", cap).paragraph_format.keep_with_next = True
    t = doc.add_table(rows=1, cols=len(header))
    t.autofit = False
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]; c.text = ""
        r = c.paragraphs[0].add_run(str(h)); r.bold = True; r.font.size = Pt(fs)
        shade(c, "D9E2F3")
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            _rich(cells[i].paragraphs[0], str(v), size=fs)
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    keep_table(t)
    doc.add_paragraph()
    return t


def FIG(fname, cap, width=15):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(os.path.join(IMG, fname), width=Cm(width))
    caption("Gambar", cap)


PLACEHOLDERS = []
def PH(desc, cap):
    PLACEHOLDERS.append(desc)
    t = doc.add_table(rows=1, cols=1); t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = t.rows[0].cells[0]; shade(c, "FFF2CC"); c.width = Cm(15)
    c.text = ""
    p = c.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for _ in range(3): p.add_run().add_break()
    r = p.add_run(f"[SISIPKAN FOTO: {desc}]"); r.bold = True; r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    for _ in range(3): p.add_run().add_break()
    keep_table(t, keep_next_last=True)
    caption("Gambar", cap)


def FLOW(steps, cap):
    """Diagram alur sederhana: kotak bernomor dengan panah ke bawah."""
    caption_after = cap
    t = doc.add_table(rows=0, cols=1); t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, (title, desc) in enumerate(steps):
        c = t.add_row().cells[0]; c.width = Cm(13)
        tb = OxmlElement("w:tcBorders")
        for side in ("top", "left", "bottom", "right"):
            el = OxmlElement(f"w:{side}"); el.set(qn("w:val"), "single"); el.set(qn("w:sz"), "8"); el.set(qn("w:color"), "1F3A5F")
            tb.append(el)
        c._tc.get_or_add_tcPr().append(tb)
        shade(c, "E8EEF7")
        c.text = ""
        p = c.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(title); r.bold = True; r.font.size = Pt(10.5)
        p2 = c.add_paragraph(); p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p2.add_run(desc); r.font.size = Pt(9)
        if i < len(steps) - 1:
            a = t.add_row().cells[0]; a.text = ""
            pa = a.paragraphs[0]; pa.alignment = WD_ALIGN_PARAGRAPH.CENTER
            ra = pa.add_run("▼"); ra.font.size = Pt(12); ra.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    keep_table(t, keep_next_last=True)
    caption("Gambar", caption_after)


def keep_table(t, keep_next_last=False, max_rows=30):
    """Baris tabel tidak terbelah antar halaman; tabel pendek dijaga satu halaman."""
    n = len(t.rows)
    for i, row in enumerate(t.rows):
        trPr = row._tr.get_or_add_trPr()
        cs = OxmlElement("w:cantSplit"); trPr.append(cs)
        if n <= max_rows and (i < n - 1 or keep_next_last):
            for c in row.cells:
                for par in c.paragraphs:
                    par.paragraph_format.keep_with_next = True


def pagebreak():
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


# ------------------------------------------------------------ footer page number
fp = sec.footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
fp.add_run("Halaman ")
field(fp, "PAGE", "1")
sec.different_first_page_header_footer = True

# ============================================================ 1. COVER
for _ in range(2): doc.add_paragraph()
P("LAPORAN AKHIR PROYEK", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, size=14)
P("Samsung Innovation Campus Batch 8 – Stage 3", align=WD_ALIGN_PARAGRAPH.CENTER, size=12)
P("AI: Crafting Thoughts for Machines", italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, size=12)
doc.add_paragraph()
P("ENVIRASENSE AIoT", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, size=24)
P("Smart Indoor Environmental Monitoring & Adaptive Control System", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, size=14)
doc.add_paragraph()
P("Nama Tim: Larping Legends", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, size=13)
doc.add_paragraph()
P("Anggota Tim:", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, size=12)
for n in ["Zaim Kholirohim Ramadhan (Ketua)", "Abdullah Syafiq", "Muhammad Rizky Nur Fajri", "Vyra Syabina"]:
    P(n, align=WD_ALIGN_PARAGRAPH.CENTER, size=12)
doc.add_paragraph()
P("Asal Universitas: Telkom University Jakarta", bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, size=12)
P("Desember 2026", align=WD_ALIGN_PARAGRAPH.CENTER, size=12)
pagebreak()

# ------------------------------------------------------------ TOC
P("Daftar Isi", bold=True, size=15)
tp = doc.add_paragraph()
field(tp, 'TOC \\o "1-2" \\h \\z \\u', "Klik kanan di sini lalu pilih Update Field untuk menampilkan daftar isi.")
pagebreak()

# ============================================================ 2. LATAR BELAKANG
H1("Latar Belakang Masalah")
P("Di kamar kos dan ruang belajar, lampu dan kipas sering dibiarkan menyala saat ruangan sudah kosong. "
  "Sebaliknya, penghuni yang kegerahan biasanya baru menyalakan kipas setelah merasa tidak nyaman. "
  "Dua hal ini menyebabkan pemborosan energi dan menurunkan kenyamanan belajar.")
P("Saklar otomatis yang umum dijual hanya memakai satu sensor, misalnya PIR. PIR HC-SR501 hanya menangkap "
  "perubahan panas yang bergerak, sehingga orang yang membaca atau mengetik dengan diam bisa terbaca sebagai "
  "ruangan kosong. Kenyamanan termal juga tidak cukup dinilai dari suhu saja: ASHRAE Standard 55 menetapkan kenyamanan termal dari "
  "gabungan suhu udara, kelembapan, kecepatan udara, aktivitas, dan pakaian penghuni [1], dan indeks panas (heat index) "
  "yang dipakai NOAA menggabungkan suhu dan kelembapan relatif untuk menyatakan suhu yang dirasakan [2][3]. "
  "Dengan kata lain, kelembapan ikut menentukan "
  "rasa gerah.")
P("Karena itu tim memilih use-case **klasifikasi kondisi ruangan multi-sensor**. ESP32 membaca empat sensor "
  "(DHT11, LDR, PIR, IR obstacle). Model machine learning membaca pola gabungan keempat sensor dalam jendela "
  "waktu 15 detik, lalu menetapkan satu dari empat kondisi ruangan. Label hasil prediksi itulah yang mengatur "
  "lampu, kipas, LED peringatan, dan layar OLED. Use-case ini dipilih karena:")
B(["Masalahnya dekat dengan keseharian anggota tim (kamar kos, ruang belajar) sehingga data bisa direkam sendiri.",
   "Kondisi ruangan adalah gabungan beberapa sinyal (cahaya, gerak, keberadaan objek, suhu, kelembapan) yang cocok untuk pendekatan klasifikasi.",
   "Seluruh komponen tersedia di kit standar. Pada demo, aksi relay CH1 (lampu) dan CH2 (kipas) ditunjukkan lewat LED indikator onboard dan bunyi klik modul relay, tanpa beban terpasang, sehingga aman tanpa listrik 220 VAC."])
P("Referensi:", bold=True, size=10)
for ref in [
    "[1] ASHRAE. (2023). ANSI/ASHRAE Standard 55-2023: Thermal Environmental Conditions for Human Occupancy. Atlanta, GA: ASHRAE.",
    "[2] Steadman, R. G. (1979). The assessment of sultriness. Part I: A temperature-humidity index based on human physiology and clothing science. Journal of Applied Meteorology, 18(7), 861-873.",
    "[3] Rothfusz, L. P. (1990). The Heat Index “Equation” (or, More Than You Ever Wanted to Know About Heat Index). NWS Southern Region Technical Attachment SR 90-23. Fort Worth, TX: National Weather Service.",
]:
    P(ref, size=9.5)

# ============================================================ 3. TUJUAN
H1("Tujuan Proyek")
P("Proyek ini bertujuan membangun sistem AIoT end-to-end yang mengenali kondisi ruangan dari data sensor nyata "
  "dan langsung mengatur perangkat listrik sesuai hasil prediksi model.")
P("**Target output sistem:**", )
B(["Prediksi label kondisi ruangan (KOSONG, BOROS, NYAMAN, GERAH) setiap 3 detik beserta tingkat keyakinan (confidence).",
   "Aksi fisik dari label: relay lampu, relay kipas, LED peringatan, dan status di OLED.",
   "Dashboard Streamlit yang menampilkan reading sensor, label, confidence, dan grafik riwayat, dalam mode LIVE maupun SIMULATION.",
   "AI Assistant (opsional) yang menjelaskan kondisi ruangan dalam bahasa alami berdasarkan data dashboard."])
T(["Indikator keberhasilan", "Target", "Capaian"], [
    ["Dataset real dari sensor", "≥150 baris, ≥3 kelas, CSV", "5043 baris raw, 1392 window, 4 kelas seimbang (348/kelas)"],
    ["Kinerja model (split per sesi, LOSO)", "Macro-F1 ≥ 0.80", "LogisticRegression 0.990 ± 0.014"],
    ["Waktu respons perubahan label", "≤ 30 s pada sebagian besar transisi", "13 dari 15 transisi ≤ 30 s (median 19 s, maks 40 s)"],
    ["Aktuator hanya dari label model", "Tidak ada if-else threshold sensor", "Terpenuhi (lookup tabel label → aksi di firmware)"],
    ["Keamanan saat AI mati", "Aktuator OFF bila tidak ada label 15 s", "Watchdog NO_AI di firmware"],
    ["Pengujian perangkat lunak", "Unit test lulus", "83 test lulus (python -m unittest)"],
], cap="Indikator keberhasilan proyek", widths=[5, 4.5, 6.5])

# ============================================================ 4. KOMPONEN
H1("Komponen yang Digunakan")
H2("Hardware")
T(["No", "Komponen", "Jml", "Fungsi", "Pin ESP32 / Suplai"], [
    [1, "ESP32 DevKit V1", 1, "Mikrokontroler, membaca sensor dan menggerakkan aktuator", "USB ke laptop (Serial 115200)"],
    [2, "DHT11 (modul 3-pin)", 1, "Suhu dan kelembapan", "GPIO33 / 3V3"],
    [3, "Modul LDR (3-pin)", 1, "Terang/gelap ruangan (biner)", "GPIO34 (ADC1) / 3V3"],
    [4, "PIR HC-SR501", 1, "Deteksi gerak", "GPIO32 / VIN 5V"],
    [5, "IR obstacle", 1, "Deteksi objek/orang di area meja", "GPIO35 / 3V3"],
    [6, "OLED SSD1306 128x64 (I2C)", 1, "Tampilan label, confidence, reading", "SDA GPIO21, SCL GPIO22 / 3V3"],
    [7, "Modul relay 2 channel 5V (active-LOW)", 1, "CH1 = kanal lampu, CH2 = kanal kipas; saat demo dibuktikan lewat LED indikator onboard + bunyi klik (belum ada beban)", "IN1 GPIO26, IN2 GPIO27 / VIN 5V"],
    [8, "LED merah + resistor 220 Ω", 1, "Indikator peringatan", "GPIO25"],
    [9, "Breadboard, kabel jumper", "1 set", "Perakitan", "GND bersama"],
], cap="Daftar hardware", widths=[1, 4.2, 1.2, 5.3, 4.3])
H2("Software")
T(["Software / Library", "Kegunaan"], [
    ["Arduino IDE + core esp32 (Espressif)", "Kompilasi dan upload firmware"],
    ["Adafruit SSD1306, Adafruit GFX, DHT sensor library", "Driver OLED dan DHT11"],
    ["Wokwi", "Simulasi rangkaian untuk uji protokol dan OLED (bukan sumber dataset)"],
    ["Python 3 + pyserial", "Logger data (collect.py) dan bridge inference (bridge.py)"],
    ["numpy, pandas, scikit-learn 1.9.1, joblib", "Feature engineering, training, evaluasi, dan penyimpanan model"],
    ["matplotlib", "Grafik evaluasi (confusion matrix, perbandingan metrik)"],
    ["SQLite", "Penyimpanan reading dan prediksi live untuk dashboard"],
    ["Streamlit + Plotly", "Dashboard real-time"],
    ["google-genai (Gemini API), python-dotenv", "AI Assistant (opsional); kunci API dibaca dari .env"],
], cap="Daftar software", widths=[6.5, 9.5])

# ============================================================ 5. DATASET
H1("Dataset & Labeling")
H2("Metode pengumpulan data")
P("Data direkam langsung dari rangkaian ESP32 fisik (bukan simulasi) menggunakan logger Python collect.py pada "
  "frekuensi 1 Hz. Saat merekam, ESP32 berada di mode LOG: semua aktuator mati, dan OLED menampilkan label sesi "
  "yang sedang direkam. Setiap sesi berdurasi sekitar 7 menit dan mewakili satu skenario yang benar-benar "
  "diperagakan di ruangan. Label diambil dari skenario sesi, bukan dihitung dari nilai sensor.")
T(["Label", "Arti", "Cara memperagakan"], [
    ["KOSONG", "Kosong & hemat", "Ruangan gelap, semua orang keluar, pintu ditutup"],
    ["BOROS", "Boros energi", "Lampu ruangan menyala, semua orang keluar"],
    ["NYAMAN", "Aktif nyaman", "Orang belajar/mengetik di meja (diam dan sesekali bergerak), udara sejuk, lampu menyala"],
    ["GERAH", "Aktif gerah", "Aktivitas sama dengan NYAMAN, ruangan panas/lembap, lampu menyala"],
], cap="Daftar label dan skenario perekaman", widths=[2.5, 3, 10.5])
PH("sesi perekaman data (rangkaian + laptop menjalankan collect.py, OLED menampilkan REC:<label>)", "Sesi perekaman dataset")
H2("Jumlah dan distribusi data")
P("Tim merekam **12 sesi** (3 sesi untuk tiap label), semuanya pada 4 Desember 2026. Totalnya **5043 baris raw**. "
  "Setelah pembersihan dan pemotongan 30 detik awal dan akhir tiap sesi (masa orang keluar/masuk ruangan) tersisa "
  "4323 baris. Baris ini diubah menjadi **1392 window fitur** (window 15 detik, geser 3 detik).")
T(["Kelas", "Sesi", "Baris raw", "Window", "Persentase"], [
    ["KOSONG", 3, "1261", 348, "25.0%"],
    ["BOROS", 3, "1260", 348, "25.0%"],
    ["NYAMAN", 3, "1262", 348, "25.0%"],
    ["GERAH", 3, "1260", 348, "25.0%"],
    ["**Total**", "**12**", "**5043**", "**1392**", "**100%**"],
], cap="Distribusi data per kelas")
P("Pembersihan data tidak menemukan NaN, duplikat, atau lompatan nomor urut pada data raw. Jam PC sempat mundur "
  "satu kali (sinkronisasi NTP pada S03_NYAMAN), sehingga sumbu waktu memakai jam internal ESP32. Ada 300 baris "
  "fitur yang identik, kebanyakan dari kelas KOSONG/BOROS. Ini window statis yang sah (PIR selalu 0, suhu stabil), "
  "bukan salinan data, dan tidak ada label yang bertentangan.")
H2("Contoh dataset")
P("Contoh data raw (format pesan dari ESP32 yang disimpan logger). Kolom: ts_pc, session_id, label, seq, ms, t, h, "
  "ldr_raw, pir, ir_raw. Ringkasan rata-rata per sesi setelah pembersihan:")
T(["Sesi", "Label", "Mulai", "T (°C)", "RH (%)", "LDR gelap", "PIR", "IR objek"], [
    ["S01", "KOSONG", "15:56", "31.18", "69.79", "1.00", "0.00", "0.00"],
    ["S01", "BOROS", "13:01", "28.69", "48.49", "0.00", "0.00", "0.00"],
    ["S01", "NYAMAN", "11:37", "28.33", "45.23", "0.00", "0.87", "0.00"],
    ["S01", "GERAH", "16:08", "31.33", "69.78", "0.01", "0.93", "0.38"],
    ["S02", "KOSONG", "16:23", "31.11", "69.72", "1.00", "0.00", "0.00"],
    ["S02", "BOROS", "16:36", "31.47", "68.81", "0.00", "0.00", "0.00"],
    ["S02", "NYAMAN", "20:08", "28.85", "48.57", "0.00", "0.97", "0.79"],
    ["S02", "GERAH", "17:41", "34.43", "60.66", "0.00", "0.98", "0.34"],
    ["S03", "KOSONG", "16:47", "31.34", "69.31", "1.00", "0.00", "0.00"],
    ["S03", "BOROS", "17:10", "31.82", "69.55", "0.00", "0.00", "0.00"],
    ["S03", "NYAMAN", "20:32", "28.17", "48.34", "0.00", "0.99", "0.76"],
    ["S03", "GERAH", "17:53", "34.65", "61.10", "0.01", "0.99", "0.24"],
], cap="Ringkasan 12 sesi rekaman (rata-rata setelah cleaning)")
H2("Fitur window")
T(["Fitur", "Arti", "Yang ditangkap"], [
    ["t_mean, h_mean", "Rata-rata suhu dan kelembapan", "Kondisi termal"],
    ["t_slope, h_slope", "Kemiringan suhu/kelembapan per menit", "Ruangan memanas atau mendingin"],
    ["heat_index", "Indeks panas dari suhu dan kelembapan", "Rasa gerah gabungan"],
    ["ldr_dark_ratio", "Proporsi sampel gelap", "Lampu menyala/mati"],
    ["pir_ratio, pir_edges", "Proporsi sampel bergerak, jumlah awal gerak", "Intensitas dan frekuensi gerak"],
    ["secs_since_motion", "Detik sejak gerak terakhir (maks 30 s)", "Baru ada orang atau sudah kosong"],
    ["ir_ratio, ir_edges", "Proporsi ada objek, jumlah perubahan", "Orang di kursi, aktivitas di meja"],
], cap="Sebelas fitur yang dipakai model", widths=[4, 6, 6])
FIG("feature_distribution.png", "Distribusi fitur per kelas (boxplot)")

# ============================================================ 6. SKEMA RANGKAIAN
H1("Skema Rangkaian")
P("Semua sensor dan aktuator terhubung ke satu ESP32 DevKit V1 dengan GND bersama. Relay dan PIR disuplai dari "
  "VIN 5V. DHT11, LDR, IR, dan OLED disuplai dari 3V3 agar sinyal keluarannya aman untuk GPIO ESP32 yang tidak "
  "toleran 5V. Pada tahap demo, kontak COM–NO kedua relay belum disambungkan ke beban: "
  "status CH1 (lampu) dan CH2 (kipas) dibuktikan lewat LED indikator onboard modul relay dan bunyi klik relay. "
  "Bila nanti beban dipasang (mis. lampu/kipas USB 5V), beban dilewatkan pada kontak COM–NO sehingga otomatis mati "
  "ketika ESP32 mati atau sistem masuk keadaan NO_AI.")
T(["Komponen", "Pin modul", "Pin ESP32", "Suplai", "Catatan"], [
    ["DHT11", "DATA", "GPIO33", "3V3", "Dibaca 1 Hz"],
    ["LDR modul", "DO", "GPIO34", "3V3", "0 = terang, 4095 = gelap"],
    ["PIR HC-SR501", "OUT", "GPIO32", "VIN 5V", "Mode retrigger, trimpot dikunci"],
    ["IR obstacle", "OUT", "GPIO35", "3V3", "Active-LOW (0 = ada objek)"],
    ["OLED SSD1306", "SDA / SCL", "GPIO21 / GPIO22", "3V3", "Alamat 0x3C"],
    ["Relay CH1 (lampu)", "IN1", "GPIO26", "VIN 5V", "Active-LOW"],
    ["Relay CH2 (kipas)", "IN2", "GPIO27", "VIN 5V", "Active-LOW"],
    ["LED merah", "Anode", "GPIO25 via 220 Ω", "-", "Katode ke GND"],
], cap="Tabel pin rangkaian")
PH("foto rangkaian hardware keseluruhan (ESP32, sensor, modul relay 2 channel, OLED, LED merah)", "Rangkaian hardware ENVIRASENSE")
PH("foto close-up wiring (DHT11, LDR, PIR, IR, relay 2ch, LED, OLED ke pin ESP32)", "Close-up wiring ke pin ESP32")
PH("[opsional] screenshot sketsa rangkaian dari Wokwi (diagram.json)", "Sketsa rangkaian (simulasi Wokwi)")

# ============================================================ 7. ALUR SISTEM
H1("Alur Sistem")
P("Gambar berikut merangkum aliran data dari sensor sampai aksi aktuator. Bagian atas (1–4) adalah tahap "
  "offline untuk membangun model. Bagian bawah (5–8) adalah tahap online saat sistem berjalan.")
FLOW([
    ("1. Sensor (ESP32)", "DHT11, LDR, PIR, IR dibaca 1 Hz, dikirim lewat Serial USB: D,seq,ms,t,h,ldr,pir,ir"),
    ("2. Dataset", "collect.py menyimpan 12 sesi berlabel ke CSV (5043 baris raw)"),
    ("3. Fitur", "features.py: window 15 s, geser 3 s, 11 fitur (1392 window)"),
    ("4. Training Model", "4 model dibandingkan dengan split per sesi; LogisticRegression dipilih dan disimpan ke model.joblib"),
    ("5. Inference live", "bridge.py menghitung fitur yang sama tiap 3 s lalu memanggil model"),
    ("6. Prediksi", "Label + confidence; smoothing: kirim bila 2 prediksi berturut sama dan confidence ≥ 60%"),
    ("7. Output aktuator", "Perintah L,seq,LABEL,conf ke ESP32: relay lampu, relay kipas, LED, OLED"),
    ("8. Dashboard & AI Assistant", "SQLite → Streamlit (grafik, label) → Gemini menjelaskan kondisi (read-only)"),
], "Alur sistem: Sensor → Dataset → Model → Prediksi → Output")

# ============================================================ 8. LOGIKA PROGRAM
H1("Penjelasan Logika Program")
P("Program terdiri dari tiga bagian: firmware ESP32, program Python di laptop (bridge dan model), serta dashboard. "
  "Penjelasan di bawah berupa alur kerja, bukan salinan kode.")
H2("Firmware ESP32")
B(["**Saat boot**: ESP32 mematikan semua relay, menyalakan OLED, lalu mengirim pesan perkenalan H,ENVIRA ke laptop. Mode awal adalah LOG.",
   "**Setiap 1 detik**: membaca keempat sensor dan mengirim satu baris data D ke laptop. Bila DHT11 gagal baca, nilai suhu/kelembapan dikirim sebagai nan.",
   "**Menerima perintah**: parser membaca baris dari serial tanpa menghentikan loop. Perintah M mengganti mode (LOG/AI), R menampilkan label rekaman, P meminta balasan H, dan L membawa label prediksi.",
   "**Saat menerima label (mode AI)**: firmware mencari label di tabel aksi lalu menerapkan keadaan relay, LED, dan teks OLED milik label itu. Tidak ada perbandingan nilai sensor dengan ambang.",
   "**Watchdog**: bila 15 detik tidak ada label valid, firmware masuk keadaan NO_AI: relay mati, LED berkedip lambat, OLED menampilkan AI OFFLINE, dan mengirim S,WDT,NO_AI.",
   "Seluruh loop memakai penghitung waktu millis() tanpa delay(), sehingga pembacaan sensor, perintah, dan kedip LED berjalan bersamaan."])
H2("Bridge dan model (Python)")
P("bridge.py adalah satu-satunya program yang membuka port COM. Alurnya per baris data:")
B(["Terima baris D → simpan reading ke SQLite → masukkan sampel ke WindowFeaturizer.",
   "Setiap 3 detik, bila window 15 detik cukup terisi (minimal 50% sampel), hitung 11 fitur.",
   "Panggil model (LogisticRegression di dalam pipeline StandardScaler) → dapat label dan probabilitas tiap kelas.",
   "Smoother: label hanya dikirim bila sama pada 2 prediksi berturut-turut dan confidence ≥ 0.60; jika tidak, label lama dipertahankan. Label yang sama dikirim ulang tiap 3 detik sebagai detak watchdog.",
   "Kirim L,seq,LABEL,conf ke ESP32, simpan prediksi dan label terkirim ke SQLite.",
   "Bila ESP32 reset (menerima H lagi), bridge mengirim ulang perintah mode AI."], style="List Number")
P("Kode fitur yang sama (features.py) dipakai saat training dan saat live. Dengan begitu, fitur yang dilihat model "
  "saat demo dihitung dengan cara yang persis sama seperti saat model dilatih.")
H2("Pipeline training")
B(["Baca 12 CSV raw → bersihkan (buang baris rusak, ubah nilai suhu/RH di luar rentang menjadi NaN, potong 30 s awal dan akhir).",
   "Hitung fitur per sesi dengan features.py.",
   "Evaluasi 4 model dengan leave-one-session-out (LOSO) dan holdout S03.",
   "Pilih model berdasarkan latensi transisi, ketahanan replay, confidence, dan macro-F1.",
   "Latih ulang model terpilih pada 12 sesi → simpan model.joblib dan meta.json (urutan fitur, label, window, versi sklearn, hash dataset)."], style="List Number")
H2("Dashboard")
P("Dashboard Streamlit hanya membaca SQLite dan tidak pernah membuka port serial. Mode LIVE menampilkan reading "
  "terbaru, label, confidence, probabilitas tiap kelas, dan grafik riwayat. Mode SIMULATION memutar ulang CSV raw "
  "melalui featurizer dan model yang sama, sehingga dashboard tetap bisa didemokan tanpa ESP32. Panel AI Assistant "
  "berada di dashboard yang sama.")

# ============================================================ 9. HASIL TRAINING
H1("Hasil Training Model")
P("Window bertumpuk 12 dari 15 detik, sehingga split acak per baris akan membocorkan data uji ke data latih. Karena "
  "itu evaluasi utama memakai **leave-one-session-out (LOSO)**: fold k menguji sesi S0k untuk keempat kelas dan "
  "melatih pada dua nomor sesi lainnya. Sebagai pelengkap ada holdout tetap (latih S01+S02, uji S03). Scaler berada "
  "di dalam pipeline sehingga hanya di-fit pada data latih tiap fold.")
H2("Perbandingan model")
T(["Model", "Accuracy", "Precision (macro)", "Recall (macro)", "F1 (macro)"], [
    ["DecisionTree", "0.904 ± 0.110", "0.864 ± 0.169", "0.904 ± 0.110", "0.876 ± 0.149"],
    ["RandomForest", "0.903 ± 0.137", "0.875 ± 0.177", "0.903 ± 0.137", "0.881 ± 0.168"],
    ["**LogisticRegression**", "**0.990 ± 0.014**", "**0.991 ± 0.013**", "**0.990 ± 0.014**", "**0.990 ± 0.014**"],
    ["KNN (k=7)", "0.984 ± 0.022", "0.984 ± 0.022", "0.984 ± 0.022", "0.984 ± 0.022"],
], cap="Hasil LOSO (mean ± std, 3 fold)")
T(["Model", "Test S01", "Test S02", "Test S03"], [
    ["DecisionTree", "0.962", "0.667", "1.000"],
    ["RandomForest", "0.644", "1.000", "1.000"],
    ["LogisticRegression", "0.970", "1.000", "1.000"],
    ["KNN", "0.952", "1.000", "1.000"],
], cap="Macro-F1 per fold LOSO")
T(["Model", "n uji", "Accuracy", "Precision", "Recall", "F1"], [
    [m, 464, "1.000", "1.000", "1.000", "1.000"] for m in ["DecisionTree", "RandomForest", "LogisticRegression", "KNN"]
], cap="Hasil holdout tetap (latih S01+S02, uji S03)", widths=[4.4, 1.6, 2.5, 2.5, 2.5, 2.5], fs=9)
FIG("metrics_comparison.png", "Perbandingan metrik keempat model")
H2("Confusion matrix")
P("Pada holdout S03, LogisticRegression memprediksi seluruh 464 window dengan benar (116 per kelas, matriks "
  "diagonal). Confusion matrix gabungan 3 fold LOSO lebih informatif karena memuat fold S01:")
T(["Asli \\ Prediksi", "KOSONG", "BOROS", "NYAMAN", "GERAH"], [
    ["**KOSONG**", 348, 0, 0, 0],
    ["**BOROS**", 0, 348, 0, 0],
    ["**NYAMAN**", 0, 7, 341, 0],
    ["**GERAH**", 0, 7, 0, 341],
], cap="Confusion matrix LogisticRegression, gabungan LOSO")
FIG("confusion_matrix_LogisticRegression.png", "Confusion matrix LogisticRegression (holdout S03)", width=11)
H2("Pemilihan fitur dan model")
P("Fitur secs_since_motion diuji dengan tiga konfigurasi: A (batas 600 s), B (batas 30 s), dan C (fitur dibuang). "
  "Dengan batas 600 s, label NYAMAN bisa bertahan hingga sekitar 10 menit setelah orang keluar, sehingga lampu "
  "terlambat dimatikan. Konfigurasi **B + LogisticRegression** dipilih karena memberi transisi tercepat tanpa "
  "mengorbankan ketahanan replay.")
T(["Konfigurasi", "LOSO F1", "Replay F1", "Sesi replay terburuk", "Transisi ≤ 30 s", "Latensi median / maks", "Orang diam benar"], [
    ["A (cap 600 s)", "0.997", "0.897", "0.00", "10/15", "16 s / 160 s", "11/14"],
    ["**B (cap 30 s)**", "**0.990**", "**0.988**", "**0.94**", "**13/15**", "**19 s / 40 s**", "**4/14**"],
    ["C (dibuang)", "0.956", "0.952", "0.50", "12/15", "19 s / 40 s", "11/14"],
], cap="Perbandingan konfigurasi fitur untuk LogisticRegression")
FIG("feature_selection.png", "Perbandingan konfigurasi feature selection")
FIG("transition_latency.png", "Latensi transisi label (uji sambungan sesi)")
FIG("feature_importance_rf.png", "Feature importance Random Forest")
P("Fitur paling berpengaruh menurut permutation importance adalah ldr_dark_ratio (0.268), secs_since_motion "
  "(0.139), pir_ratio (0.093), dan h_mean (0.058). Ablation menunjukkan bahwa membuang kelompok fitur mana pun "
  "menurunkan macro-F1 LOSO. Tanpa fitur suhu/kelembapan, recall NYAMAN turun ke 0.445 dan GERAH ke 0.408.")
FIG("ablation.png", "Ablation subset fitur (macro-F1 LOSO)")
H2("Insight dan keterbatasan")
B(["**Skor tinggi bukan berarti masalahnya sulit.** Pohon keputusan kedalaman 2 (setara 3 if-else) pada konfigurasi A sudah mencapai macro-F1 LOSO 0.987 ± 0.018. Pada konfigurasi B skornya 0.668 ± 0.239 karena pemilihan cabang yang greedy, bukan karena data sulit. Nilai tambah ML dibanding aturan sederhana belum terbukti oleh dataset ini.",
   "**Confound jam rekam.** Ketiga sesi NYAMAN direkam pagi/siang atau malam (RH ±45–49%), sedangkan ketiga sesi GERAH direkam sore (RH ±60–70%). Model belum bisa membedakan rasa gerah dari kondisi ruangan pada jam rekam. Tidak ada data di zona tengah (T ±29–31 °C, RH ±50–60%).",
   "**Fold S01 paling sulit.** BOROS S01 yang sejuk dan kering diprediksi NYAMAN oleh RandomForest (F1 fold 0.644), karena di sesi latih semua BOROS panas/lembap.",
   "**Orang duduk diam.** Dengan batas 30 s, window berpenghuni tanpa gerak hanya benar 4 dari 14. Orang yang diam lebih dari ±30 s bisa terbaca BOROS dan lampu dimatikan. Ini trade-off sadar demi respons demo.",
   "**Latensi diukur dengan sambungan sesi (splice),** bukan rekaman transisi asli. Lompatan suhu/RH di titik sambung tidak realistis, sehingga latensi NYAMAN→GERAH hanya indikatif.",
   "**Data hanya 1 hari** (3 sesi per kelas, 4 Desember 2026). Std LOSO dari 3 fold masih kasar.",
   "**Model deploy dilatih pada ke-12 sesi.** Angka evaluasi di atas berasal dari model fold yang tidak melihat sesi uji; model deploy sendiri tidak punya data uji independen."])

# ============================================================ 10. HASIL PENGUJIAN
H1("Hasil Pengujian")
H2("Skenario uji live")
P("Pengujian live dilakukan dengan menjalankan bridge.py pada ESP32 fisik dan memperagakan keempat kondisi "
  "berurutan. Kolom hasil diisi dari pengamatan tim saat uji.")
T(["ID", "Skenario diperagakan", "Label diharapkan", "Aksi diharapkan", "Label teramati", "Waktu respons", "Status"], [
    ["G1", "Orang belajar di meja, lampu menyala, udara sejuk", "NYAMAN", "Relay CH1 ON, CH2 OFF (LED indikator relay), LED merah OFF", "[TODO]", "[TODO]", "[TODO]"],
    ["G2", "Semua orang keluar, lampu tetap menyala", "BOROS", "Relay CH1 & CH2 OFF, LED merah kedip 2 Hz", "[TODO]", "[TODO]", "[TODO]"],
    ["G3", "Lampu ruangan dimatikan manual, ruangan gelap dan kosong", "KOSONG", "Relay CH1 & CH2 OFF, LED merah OFF", "[TODO]", "[TODO]", "[TODO]"],
    ["G4", "Orang beraktivitas, ruangan panas/lembap", "GERAH", "Relay CH1 & CH2 ON (LED indikator relay + klik)", "[TODO]", "[TODO]", "[TODO]"],
    ["G5", "Bridge dihentikan saat mode AI", "NO_AI (state)", "Semua OFF setelah 15 s, LED kedip 0.5 Hz, OLED AI OFFLINE", "[TODO]", "[TODO]", "[TODO]"],
], cap="Skenario uji live end-to-end", fs=8.5)
P("Catatan: pada skenario BOROS, relay mematikan lampu sehingga LDR menjadi gelap dan prediksi berikutnya menjadi "
  "KOSONG. Ini efek loop tertutup yang memang diharapkan.")
H2("Uji replay (mode SIMULATION)")
P("Semua CSV raw diputar ulang tanpa pemotongan, persis seperti mode SIMULATION dashboard, menggunakan model deploy. "
  "Karena model deploy dilatih pada data yang sama, hasil ini hanya membuktikan jalur kode berjalan benar, bukan "
  "kemampuan generalisasi.")
T(["Sesi", "Window", "Mayoritas", "Cocok", "Confidence rata-rata"], [
    ["S01_BOROS", 136, "BOROS", "0.956", "0.930"], ["S01_GERAH", 136, "GERAH", "1.000", "0.990"],
    ["S01_KOSONG", 136, "KOSONG", "1.000", "0.996"], ["S01_NYAMAN", 136, "NYAMAN", "0.941", "0.979"],
    ["S02_BOROS", 136, "BOROS", "1.000", "0.995"], ["S02_GERAH", 136, "GERAH", "1.000", "0.999"],
    ["S02_KOSONG", 136, "KOSONG", "1.000", "0.996"], ["S02_NYAMAN", 136, "NYAMAN", "1.000", "0.998"],
    ["S03_BOROS", 136, "BOROS", "1.000", "0.993"], ["S03_GERAH", 136, "GERAH", "1.000", "0.999"],
    ["S03_KOSONG", 136, "KOSONG", "1.000", "0.997"], ["S03_NYAMAN", 136, "NYAMAN", "1.000", "0.999"],
], cap="Replay seluruh sesi dengan model deploy (in-sample)")
H2("Uji latensi transisi")
T(["Sesi", "NYAMAN →\nBOROS", "BOROS →\nKOSONG", "KOSONG →\nNYAMAN", "NYAMAN →\nGERAH", "GERAH →\nBOROS"], [
    ["S01", "40 s (29 s dari gerak terakhir)", "4 s", "13 s", "19 s", "40 s (29 s)"],
    ["S02", "19 s", "7 s", "19 s", "19 s", "19 s"],
    ["S03", "19 s", "10 s", "19 s", "19 s", "19 s"],
], cap="Latensi transisi LogisticRegression konfigurasi B (uji splice)", fs=8.5, widths=[1.3, 3.6, 2.6, 2.6, 2.6, 3.3])
H2("Uji perangkat lunak")
P("Seluruh 83 unit test (protokol serial, fitur, smoothing, guard LLM, fallback offline) lulus dengan perintah "
  "python -m unittest discover -s tests.")
H2("Dokumentasi output")
PH("OLED untuk tiap label: KOSONG, BOROS, NYAMAN, GERAH, dan AI OFFLINE (5 foto)", "Tampilan OLED untuk setiap label")
PH("LED indikator modul relay: NYAMAN (CH1 ON), GERAH (CH1 + CH2 ON), BOROS (semua OFF + LED merah kedip)", "Respons relay 2 channel (LED indikator onboard)")
PH("terminal bridge.py menampilkan baris D, prediksi, dan perintah L yang dikirim", "Output terminal bridge saat inference live")
PH("dashboard Streamlit mode LIVE (reading, label, confidence, grafik riwayat)", "Dashboard Streamlit mode LIVE")

# ============================================================ 11. INTEGRASI IOT + AI
H1("Integrasi IoT + AI")
P("Integrasi memakai **Serial USB dua arah** (115200 8N1, satu pesan per baris), bukan MQTT. Pilihan ini membuat "
  "sistem tidak bergantung pada WiFi saat demo dan latensi pengiriman sangat kecil.")
T(["Arah", "Pesan", "Contoh", "Fungsi"], [
    ["ESP32 → PC", "H (hello)", "H,ENVIRA,1,0.4.0", "Perkenalan saat boot"],
    ["ESP32 → PC", "D (data)", "D,1024,1024337,28.0,71.0,4095,0,1", "Reading sensor 1 Hz"],
    ["ESP32 → PC", "A (ack)", "A,57,GERAH,AI", "Konfirmasi perintah diterima"],
    ["ESP32 → PC", "S (status)", "S,WDT,NO_AI", "Event watchdog / error"],
    ["PC → ESP32", "L (label)", "L,57,GERAH,87", "Label prediksi + confidence"],
    ["PC → ESP32", "M (mode)", "M,1,AI", "Ganti mode LOG/AI"],
    ["PC → ESP32", "R (rekam)", "R,2,BOROS", "Label sesi rekam di OLED"],
    ["PC → ESP32", "P (ping)", "P,3", "Minta balasan H"],
], cap="Protokol serial dua arah")
P("**Inference** berjalan di laptop (bridge.py) setiap 3 detik. Hasilnya dikirim ke ESP32 sebagai perintah L. "
  "ESP32 hanya mencocokkan label dengan tabel aksi berikut:")
T(["Label", "Relay CH1 (lampu)", "Relay CH2 (kipas)", "LED merah", "OLED"], [
    ["KOSONG", "OFF", "OFF", "OFF", "KOSONG - hemat"],
    ["BOROS", "OFF (matikan lampu)", "OFF", "Kedip 2 Hz", "BOROS! lampu OFF"],
    ["NYAMAN", "ON", "OFF", "OFF", "NYAMAN"],
    ["GERAH", "ON", "ON", "OFF", "GERAH - kipas ON"],
    ["NO_AI (state watchdog)", "OFF", "OFF", "Kedip 0.5 Hz", "AI OFFLINE"],
], cap="Mapping label prediksi ke aksi aktuator")
P("Aktuator **hanya** digerakkan oleh label prediksi model. Tidak ada aturan if-else pada nilai sensor, termasuk "
  "sebagai cadangan. Smoothing (2 prediksi sama dan confidence ≥ 0.60) bekerja pada output model, bukan pada "
  "sensor. Bila bridge berhenti atau model gagal, watchdog 15 detik melepas semua relay (NO_AI).")
P("Bridge juga menulis reading dan prediksi ke SQLite (mode WAL). Dashboard dan AI Assistant hanya membaca database "
  "ini, sehingga sistem inti (ESP32 + bridge + model) tetap berjalan walaupun dashboard ditutup atau LLM offline.")

# ============================================================ 12. PEMBAGIAN PERAN
H1("Pembagian Peran Anggota Team")
T(["Nama", "Peran", "Tanggung jawab dan hasil kerja"], [
    ["Zaim Kholirohim Ramadhan", "Ketua", "Koordinasi tim, integrasi sistem (ESP32 – bridge – dashboard), dan pengujian end-to-end"],
    ["Abdullah Syafiq", "Anggota", "Perekaman dataset, pipeline Machine Learning, evaluasi model, dan integrasi AI Assistant"],
    ["Muhammad Rizky Nur Fajri", "Anggota", "Perakitan hardware, wiring ESP32, simulasi Wokwi, dan firmware"],
    ["Vyra Syabina", "Anggota", "Dashboard Streamlit, dokumentasi laporan akhir, dan skrip/produksi video demo"],
], cap="Pembagian peran anggota tim", widths=[4.5, 2, 9.5])

# ============================================================ 13. KENDALA
H1("Kendala & Solusi")
T(["Kendala", "Dampak", "Solusi"], [
    ["Windows hanya mengizinkan satu proses membuka port COM", "Dashboard dan bridge berebut port", "Hanya bridge.py yang membuka serial; dashboard membaca SQLite"],
    ["Jam PC mundur karena sinkronisasi NTP (S03_NYAMAN)", "Urutan waktu data kacau", "Sumbu waktu memakai jam internal ESP32 (ms)"],
    ["Window bertumpuk membuat split acak bocor", "Skor terlihat sempurna padahal menipu", "Evaluasi utama LOSO per sesi; split acak hanya pembanding"],
    ["Label lambat berubah setelah orang keluar (cap 600 s)", "Lampu tetap menyala hingga ±10 menit", "Batas secs_since_motion diturunkan ke 30 s (13/15 transisi ≤ 30 s)"],
    ["Orang duduk diam terbaca kosong pada cap 30 s", "Lampu bisa dimatikan saat orang masih ada", "Dicatat sebagai keterbatasan; saat demo hindari diam lama; rencana rekam sesi orang diam"],
    ["NYAMAN dan GERAH terkonfound jam rekam", "Batas kelas di zona tengah belum teruji", "Dilaporkan jujur; rencana rekam NYAMAN sore dan GERAH malam"],
    ["Relay ON saat boot pada sebagian modul (active-LOW, level 3.3V)", "Relay aktif (LED indikator menyala) tanpa perintah", "Firmware menulis OFF saat boot; polaritas diatur RELAY_ACTIVE_LOW"],
    ["Posisi sensor IR tidak konsisten antar sesi", "ir_ratio NYAMAN S01 selalu 0", "Posisi sensor ditandai dan dikunci untuk sesi berikutnya"],
    ["Jawaban LLM bisa mengarang angka", "Informasi menyesatkan", "Prompt grounded + number guard + fallback offline"],
], cap="Kendala dan solusi", fs=9)

# ============================================================ 14. PENGEMBANGAN LANJUTAN
H1("Pengembangan Lanjutan (Opsional)")
H2("AI Assistant berbasis LLM (sudah diterapkan)")
P("Dashboard dilengkapi AI Assistant yang menjawab pertanyaan pengguna dalam bahasa alami tentang kondisi ruangan. "
  "Provider yang dipakai adalah **Google Gemini API** dengan model **gemini-3.8-flash** (diatur lewat variabel "
  "GEMINI_MODEL; bila kosong, kode memakai alias gemini-flash-latest). GEMINI_API_KEY disimpan di file .env yang "
  "tidak di-commit ke repositori dan tidak ditampilkan di laporan maupun video.")
P("Peran LLM hanya **menjelaskan**. LLM tidak pernah mengendalikan relay, tidak menulis ke database, dan tidak "
  "dipanggil dari bridge. Aktuator tetap digerakkan oleh label model ML.")
H2("Alur data menuju LLM")
FLOW([
    ("1. SQLite (envirasense.db)", "Reading sensor dan prediksi yang ditulis bridge.py"),
    ("2. build_context()", "Ringkas 15 menit terakhir menjadi JSON: reading terbaru + umur data, label + confidence, probabilitas, hitungan label, min/max/rata-rata T/RH/heat index, waktu gerak terakhir, mapping aksi dari label terkirim. Field kosong = null"),
    ("3. Prompt", "System prompt (aturan grounded) + CONTEXT JSON + pertanyaan pengguna"),
    ("4. Gemini API", "Menghasilkan jawaban (timeout 20 s, 1 percobaan)"),
    ("5. Number guard", "Setiap angka dan label di jawaban dicocokkan dengan konteks; yang tidak ada diberi peringatan"),
    ("6. UI dashboard", "Jawaban + peringatan guard + disclaimer 'bukan pengganti sistem keselamatan'"),
], "Alur data dari database ke AI Assistant")
P("Aturan utama system prompt: jawab hanya dari CONTEXT JSON; field null dijawab \"data tidak tersedia\"; dilarang "
  "mengarang angka; asisten bersifat read-only; pertanyaan di luar topik ditolak; jawaban berbahasa Indonesia, "
  "maksimal sekitar 150 kata. Bila belum ada data sama sekali, sistem menjawab \"data tidak tersedia\" tanpa "
  "memanggil API.")
H2("Contoh tanya-jawab")
P("Contoh berikut adalah **ilustrasi format**. Nilainya mengikuti rentang data NYAMAN yang terekam (T ±28.0–28.9 °C, "
  "RH ±45–49%), bukan salinan log sesi tertentu.", italic=True)
T(["", "Isi"], [
    ["Pertanyaan", "Kenapa sistem bilang NYAMAN dan kipas tidak menyala?"],
    ["Jawaban (ilustrasi)", "Label terakhir adalah NYAMAN dengan confidence 99.8%. Reading terbaru menunjukkan suhu 28.3 °C dan "
     "kelembapan 48.3%, ruangan terang, dan ada gerak dalam beberapa detik terakhir. Berdasarkan mapping label NYAMAN, "
     "lampu menyala dan kipas mati. Kipas hanya menyala pada label GERAH. Ini penjelasan dari data dashboard, bukan "
     "pengganti sistem keselamatan."],
    ["Peringatan guard", "Tidak ada (semua angka ada di konteks)"],
], cap="Contoh interaksi AI Assistant (ilustrasi format)", widths=[3.5, 12.5])
PH("panel AI Assistant Gemini di dashboard (pertanyaan + jawaban + status guard), pastikan tidak ada API key di layar", "Panel AI Assistant di dashboard")
H2("Fallback offline dan batasan")
B(["**Fallback offline**: bila LLM_PROVIDER=none, kunci/model kosong, timeout, atau terjadi error apa pun, sistem menampilkan jawaban template deterministik dari konteks dengan catatan \"mode offline\". Dashboard tidak pernah crash karena LLM.",
   "LLM butuh internet dan kuota API; jawaban bisa lambat hingga batas timeout 20 detik.",
   "Number guard hanya memeriksa angka dan nama label. Kalimat yang salah tafsir tanpa angka tidak terdeteksi.",
   "Konteks hanya 15 menit terakhir; asisten tidak tahu riwayat lebih lama.",
   "Mapping aksi di konteks berasal dari label terkirim, bukan pengukuran status relay sebenarnya.",
   "Rekomendasi bersifat saran, bukan sistem keselamatan."])
H2("Ide pengembangan lain")
B(["Rekam sesi tambahan di hari dan jam berbeda (NYAMAN sore, GERAH malam) dan sesi orang duduk diam, untuk menghilangkan confound jam rekam dan menguji kelemahan cap 30 s.",
   "Rekam transisi asli (orang keluar/masuk) untuk mengukur latensi tanpa splice.",
   "Ganti DHT11 dengan sensor yang lebih akurat dan tambah sensor arus (mis. INA219) untuk mengukur energi yang dihemat.",
   "Edge AI: menjalankan model LogisticRegression langsung di ESP32 (koefisien linear kecil) agar sistem tidak bergantung pada laptop.",
   "Komunikasi nirkabel (MQTT lewat WiFi) untuk pemantauan jarak jauh."])

doc.save(OUT)
print("saved", OUT)
print("placeholders", len(PLACEHOLDERS))
for p in PLACEHOLDERS: print(" -", p)

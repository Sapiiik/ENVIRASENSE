// ENVIRASENSE AIoT — firmware ESP32 DevKit V1
// Kontrak: docs/SPEC.md (§3 pin, §5 protokol Serial, §6 mapping label -> aksi).
//
// Prinsip:
// - ESP32 hanya mengirim sampel mentah 1 Hz (D,...). Fitur & model ada di Python.
// - Aktuator HANYA digerakkan dari label yang diterima (tabel ACTIONS di bawah).
// - TIDAK ADA logika threshold pada nilai sensor yang menggerakkan relay/LED/OLED status,
//   termasuk sebagai fallback. Tanpa label valid -> state aman NO_AI.
// - Loop berbasis millis(), tanpa delay() panjang.
//
// Library (Arduino IDE Library Manager):
//   - "DHT sensor library" (Adafruit) + "Adafruit Unified Sensor"
//   - "Adafruit SSD1306" + "Adafruit GFX Library"

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <DHT.h>
#include <string.h>
#include <stdlib.h>
#include <math.h>
#include "pins.h"

// ---------- Konstanta ----------
#define PROTO_VER            1
#if MODE_WOKWI
#define FW_VER               "0.4.0-wokwi"   // H,... menandai build Wokwi (bukan untuk dataset)
#else
#define FW_VER               "0.4.0"
#endif
#define SERIAL_BAUD          115200
#define SAMPLE_PERIOD_MS     1000UL   // D,... 1 Hz (DHT11 dibaca <= 1 Hz)
#define LABEL_TIMEOUT_MS     15000UL  // watchdog mode AI (SPEC §5.3)
#define OLED_PERIOD_MS       500UL    // refresh OLED 2 Hz
#define BLINK_FAST_HALF_MS   250UL    // 2 Hz  -> toggle tiap 250 ms
#define BLINK_SLOW_HALF_MS   1000UL   // 0.5 Hz -> toggle tiap 1000 ms
#define RX_BUF_LEN           64       // panjang maks satu baris perintah
#define MAX_FIELDS           5
#define LABEL_LEN            12

// ---------- Tipe ----------
enum RunMode { RUN_LOG = 0, RUN_AI = 1 };
enum LedMode { LEDM_OFF = 0, LEDM_ON = 1, LEDM_BLINK_2HZ = 2, LEDM_BLINK_SLOW = 3 };

struct Action {
  const char* label;   // label dari model
  bool lamp;           // relay CH1
  bool fan;            // relay CH2
  LedMode led;         // LED merah
  const char* status;  // teks baris status OLED
};

// Tabel lookup label -> aksi (SPEC §6). Satu-satunya sumber keputusan aktuator.
const Action ACTIONS[] = {
  {"KOSONG",  false, false, LEDM_OFF,       "KOSONG - hemat"},
  {"BOROS",   false, false, LEDM_BLINK_2HZ, "BOROS! lampu OFF"},
  {"NYAMAN",  true,  false, LEDM_OFF,       "NYAMAN"},
  {"GERAH",   true,  true,  LEDM_OFF,       "GERAH - kipas ON"},
  {"WASPADA", false, false, LEDM_ON,        "WASPADA!"},  // kelas cadangan
};
const int N_ACTIONS = sizeof(ACTIONS) / sizeof(ACTIONS[0]);

// State aman tanpa label (bukan label model)
const Action ACTION_NO_AI = {"NO_AI", false, false, LEDM_BLINK_SLOW, "AI OFFLINE"};
// Mode LOG: semua aktuator OFF
const Action ACTION_LOG   = {"LOG",   false, false, LEDM_OFF,        "MODE LOG"};

// ---------- Objek global ----------
DHT dht(PIN_DHT, DHT_TYPE);   // DHT11 fisik, DHT22 di Wokwi (pins.h)
Adafruit_SSD1306 display(OLED_WIDTH, OLED_HEIGHT, &Wire, -1);
bool oledOk = false;

// Reading terakhir (hanya untuk dikirim & ditampilkan, tidak untuk keputusan)
float lastT = NAN;
float lastH = NAN;
int lastLdr = 0;
int lastPir = 0;
int lastIr = 0;
unsigned long dataSeq = 0;

// State mode & label
RunMode mode = RUN_LOG;
const Action* current = &ACTION_LOG;   // aksi yang sedang diterapkan
char aiLabel[LABEL_LEN] = "-";        // label terakhir yang diterima
int aiConf = 0;                       // confidence (%) label terakhir
char recLabel[LABEL_LEN] = "-";       // label sesi rekam (mode LOG)
bool labelValid = false;              // ada L valid & belum timeout
unsigned long lastLabelMs = 0;
bool dhtErrReported = false;

// Timer
unsigned long lastSampleMs = 0;
unsigned long lastOledMs = 0;
unsigned long lastBlinkMs = 0;
bool ledPhase = false;

// Buffer baris Serial (non-blocking)
char rxBuf[RX_BUF_LEN];
size_t rxLen = 0;
bool rxOverflow = false;

// ---------- Output fisik ----------
void writeRelay(uint8_t pin, bool on) {
  // active-LOW: ON = LOW
  digitalWrite(pin, (on ^ (RELAY_ACTIVE_LOW != 0)) ? HIGH : LOW);
}

void applyAction(const Action* a) {
  current = a;
  writeRelay(PIN_RELAY_LAMP, a->lamp);
  writeRelay(PIN_RELAY_FAN, a->fan);
  // LED ditangani updateLed() agar kedip berbasis millis()
  ledPhase = false;
  lastBlinkMs = millis();
  digitalWrite(PIN_LED, a->led == LEDM_ON ? HIGH : LOW);
}

void updateLed(unsigned long now) {
  unsigned long half;
  if (current->led == LEDM_BLINK_2HZ) {
    half = BLINK_FAST_HALF_MS;
  } else if (current->led == LEDM_BLINK_SLOW) {
    half = BLINK_SLOW_HALF_MS;
  } else {
    digitalWrite(PIN_LED, current->led == LEDM_ON ? HIGH : LOW);
    return;
  }
  if (now - lastBlinkMs >= half) {
    lastBlinkMs = now;
    ledPhase = !ledPhase;
    digitalWrite(PIN_LED, ledPhase ? HIGH : LOW);
  }
}

// ---------- Lookup label ----------
const Action* findAction(const char* label) {
  for (int i = 0; i < N_ACTIONS; i++) {
    if (strcmp(ACTIONS[i].label, label) == 0) return &ACTIONS[i];
  }
  return NULL;
}

void copyLabel(char* dst, const char* src) {
  strncpy(dst, src, LABEL_LEN - 1);
  dst[LABEL_LEN - 1] = '\0';
}

// ---------- Pesan keluar ----------
void sendHello() {
  Serial.print("H,ENVIRA,");
  Serial.print(PROTO_VER);
  Serial.print(',');
  Serial.println(FW_VER);
}

void sendStatus(const char* code, const char* text) {
  Serial.print("S,");
  Serial.print(code);
  Serial.print(',');
  Serial.println(text);
}

void sendAck(const char* seqCmd, const char* label) {
  Serial.print("A,");
  Serial.print(seqCmd);
  Serial.print(',');
  Serial.print(label);
  Serial.print(',');
  Serial.println(mode == RUN_AI ? "AI" : "LOG");
}

void printFloatOrNan(float v) {
  if (isnan(v)) Serial.print("nan");
  else Serial.print(v, 1);
}

void sendData(unsigned long now) {
  Serial.print("D,");
  Serial.print(dataSeq);
  Serial.print(',');
  Serial.print(now);
  Serial.print(',');
  printFloatOrNan(lastT);
  Serial.print(',');
  printFloatOrNan(lastH);
  Serial.print(',');
  Serial.print(lastLdr);
  Serial.print(',');
  Serial.print(lastPir);
  Serial.print(',');
  Serial.println(lastIr);
}

// ---------- Sampling 1 Hz ----------
void sampleSensors(unsigned long now) {
  // Library DHT menyimpan cache hasil (interval min. sensor), aman dipanggil 1 Hz.
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  lastT = t;
  lastH = h;
  if (isnan(t) || isnan(h)) {
    if (!dhtErrReported) {
      sendStatus("ERR", "DHT_READ");
      dhtErrReported = true;
    }
  } else {
    dhtErrReported = false;
  }
  lastLdr = analogRead(PIN_LDR);   // mentah; normalisasi di Python
  lastPir = digitalRead(PIN_PIR);
  lastIr = digitalRead(PIN_IR);    // mentah; polaritas dinormalisasi di Python
  dataSeq++;
  sendData(now);
}

// ---------- Mode & label ----------
void setMode(RunMode m) {
  mode = m;
  labelValid = false;
  copyLabel(aiLabel, "-");
  aiConf = 0;
  if (m == RUN_LOG) {
    applyAction(&ACTION_LOG);
  } else {
    // Masuk AI tanpa label -> NO_AI sampai L valid pertama
    applyAction(&ACTION_NO_AI);
  }
}

void checkWatchdog(unsigned long now) {
  if (mode != RUN_AI || !labelValid) return;
  if (now - lastLabelMs >= LABEL_TIMEOUT_MS) {
    labelValid = false;
    copyLabel(aiLabel, "-");
    aiConf = 0;
    applyAction(&ACTION_NO_AI);
    sendStatus("WDT", "NO_AI");
  }
}

// ---------- Parser perintah ----------
// Pecah baris "X,a,b,c" jadi field (in-place). Return jumlah field.
int splitFields(char* line, char* fields[], int maxFields) {
  int n = 0;
  char* p = line;
  fields[n++] = p;
  while (*p != '\0' && n < maxFields) {
    if (*p == ',') {
      *p = '\0';
      fields[n++] = p + 1;
    }
    p++;
  }
  return n;
}

void handleLabel(char* fields[], int n) {
  if (n < 4) {
    sendStatus("ERR", "BAD_CMD");
    return;
  }
  const Action* a = findAction(fields[2]);
  if (a == NULL) {
    sendStatus("ERR", "BAD_LABEL");
    return;
  }
  int conf = atoi(fields[3]);
  if (conf < 0) conf = 0;
  if (conf > 100) conf = 100;
  copyLabel(aiLabel, a->label);
  aiConf = conf;
  if (mode == RUN_AI) {
    // Aksi murni dari lookup label (SPEC §6)
    labelValid = true;
    lastLabelMs = millis();
    if (current != a) applyAction(a);
  }
  // Mode LOG: label dicatat untuk tampilan saja, aktuator tetap OFF
  sendAck(fields[1], a->label);
}

void handleMode(char* fields[], int n) {
  if (n < 3) {
    sendStatus("ERR", "BAD_CMD");
    return;
  }
  if (strcmp(fields[2], "AI") == 0) {
    setMode(RUN_AI);
  } else if (strcmp(fields[2], "LOG") == 0) {
    setMode(RUN_LOG);
  } else {
    sendStatus("ERR", "BAD_MODE");
    return;
  }
  sendAck(fields[1], aiLabel);
}

void handleRec(char* fields[], int n) {
  if (n < 3) {
    sendStatus("ERR", "BAD_CMD");
    return;
  }
  if (findAction(fields[2]) == NULL) {
    sendStatus("ERR", "BAD_LABEL");
    return;
  }
  copyLabel(recLabel, fields[2]);   // tampilan OLED saja, tanpa aksi
}

void handleLine(char* line) {
  // Buang '\r' (Serial Monitor "Both NL & CR") dan spasi di akhir
  size_t len = strlen(line);
  while (len > 0 && (line[len - 1] == '\r' || line[len - 1] == ' ')) {
    line[--len] = '\0';
  }
  if (len == 0) return;

  char* fields[MAX_FIELDS];
  int n = splitFields(line, fields, MAX_FIELDS);
  if (strlen(fields[0]) != 1) {
    sendStatus("ERR", "BAD_CMD");
    return;
  }
  switch (fields[0][0]) {
    case 'L': handleLabel(fields, n); break;
    case 'M': handleMode(fields, n); break;
    case 'R': handleRec(fields, n); break;
    case 'P': sendHello(); break;
    default: sendStatus("ERR", "BAD_CMD"); break;
  }
}

void pollSerial() {
  // Non-blocking: baca byte yang tersedia saja, proses saat '\n'
  while (Serial.available() > 0) {
    int c = Serial.read();
    if (c < 0) break;
    if (c == '\n') {
      if (rxOverflow) {
        sendStatus("ERR", "LINE_TOO_LONG");
      } else {
        rxBuf[rxLen] = '\0';
        handleLine(rxBuf);
      }
      rxLen = 0;
      rxOverflow = false;
    } else if (!rxOverflow) {
      if (rxLen < RX_BUF_LEN - 1) {
        rxBuf[rxLen++] = (char)c;
      } else {
        rxOverflow = true;   // buang sisa baris sampai '\n'
      }
    }
  }
}

// ---------- OLED ----------
void drawOled() {
  if (!oledOk) return;
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);

  // Baris 1: judul + mode
  display.print("ENVIRASENSE  ");
  display.println(mode == RUN_AI ? "[AI]" : "[LOG]");

  // Baris 2-3: reading mentah terkini
  display.print("T:");
  if (isnan(lastT)) display.print("--"); else display.print(lastT, 1);
  display.print("C H:");
  if (isnan(lastH)) display.print("--"); else display.print(lastH, 0);
  display.println("%");
  display.print("LDR:");
  display.print(lastLdr);
  display.print(" P:");
  display.print(lastPir);
  display.print(" IR:");
  display.println(lastIr);
  display.println();

  if (mode == RUN_LOG) {
    display.print("REC:");
    display.println(recLabel);
  } else {
    // Label + confidence (SPEC §6: semua baris menampilkan <LABEL> <conf>%)
    display.print(aiLabel);
    display.print(" ");
    display.print(aiConf);
    display.println("%");
  }
  // Baris status dari aksi aktif
  display.println(current->status);
  display.display();
}

// ---------- Setup & loop ----------
void setup() {
  // Relay langsung OFF setelah pin jadi OUTPUT
  pinMode(PIN_RELAY_LAMP, OUTPUT);
  pinMode(PIN_RELAY_FAN, OUTPUT);
  writeRelay(PIN_RELAY_LAMP, false);
  writeRelay(PIN_RELAY_FAN, false);
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, LOW);

  pinMode(PIN_PIR, INPUT);
  pinMode(PIN_IR, INPUT);    // GPIO35 input-only, modul IR punya driver output sendiri
  pinMode(PIN_LDR, INPUT);   // GPIO34 input-only, tanpa pull-up internal

  Serial.begin(SERIAL_BAUD);
  dht.begin();

  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  Wire.setClock(400000);
  oledOk = display.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR);
  if (!oledOk) oledOk = display.begin(SSD1306_SWITCHCAPVCC, OLED_ADDR_ALT);  // fallback 0x3D

  setMode(RUN_LOG);   // default boot (SPEC §5.3)
  sendHello();
  if (!oledOk) sendStatus("ERR", "OLED_INIT");

  unsigned long now = millis();
  lastSampleMs = now;
  lastOledMs = now;
  drawOled();
}

void loop() {
  unsigned long now = millis();

  pollSerial();

  if (now - lastSampleMs >= SAMPLE_PERIOD_MS) {
    lastSampleMs += SAMPLE_PERIOD_MS;
    // Kejar ketertinggalan besar tanpa burst
    if (now - lastSampleMs >= SAMPLE_PERIOD_MS) lastSampleMs = now;
    sampleSensors(now);
  }

  checkWatchdog(now);
  updateLed(now);

  if (now - lastOledMs >= OLED_PERIOD_MS) {
    lastOledMs = now;
    drawOled();
  }
}

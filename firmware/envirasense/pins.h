// pins.h — pinout ENVIRASENSE AIoT (SPEC §3).
// Sesuai rakitan fisik tim + diagram.json Wokwi (dikonfirmasi 2026-12-03).
#pragma once

// ---------- Target build ----------
// 0 = alat fisik (DHT11, relay active-LOW, IR active-LOW)  <- DEFAULT, dipakai untuk dataset & demo
// 1 = simulasi Wokwi (DHT22, relay active-HIGH, IR slide-switch active-HIGH)
// Dataset CSV WAJIB direkam dari alat fisik (MODE_WOKWI 0), bukan dari Wokwi.
#ifndef MODE_WOKWI
#define MODE_WOKWI 0
#endif

// ---------- Sensor ----------
#define PIN_DHT        33   // DHT11 DATA (Wokwi: DHT22)
#define PIN_LDR        34   // LDR modul -> analogRead (ADC1, input-only): 0 = terang, 4095 = gelap
#define PIN_PIR        32   // PIR HC-SR501 OUT, 1 = gerak
#define PIN_IR         35   // IR obstacle OUT (input-only, tanpa pull-up internal)

// ---------- OLED SSD1306 (I2C) ----------
#define PIN_I2C_SDA    21
#define PIN_I2C_SCL    22
#define OLED_ADDR      0x3C // alamat utama
#define OLED_ADDR_ALT  0x3D // fallback bila 0x3C tidak merespons
#define OLED_WIDTH     128
#define OLED_HEIGHT    64

// ---------- Aktuator ----------
#define PIN_LED        25   // LED merah (anode, via 220 ohm)
#define PIN_RELAY_LAMP 26   // Relay CH1 (lampu) IN1
#define PIN_RELAY_FAN  27   // Relay CH2 (kipas) IN2

// ---------- Tipe sensor & polaritas per target ----------
#if MODE_WOKWI
  #define DHT_TYPE         DHT22
  #define RELAY_ACTIVE_LOW 0   // Wokwi: RELAY_ON = HIGH
  #define IR_ACTIVE_LOW    0   // Wokwi slide-switch: 1 = ada objek
#else
  #define DHT_TYPE         DHT11
  #define RELAY_ACTIVE_LOW 1   // fisik: RELAY_ON = LOW (modul 5V ber-optocoupler)
  #define IR_ACTIVE_LOW    1   // fisik: 0 = ada objek
#endif
// Catatan: firmware mengirim ir_raw apa adanya. Normalisasi di Python (app/features.py)
// memakai env ENVIRA_IR_ACTIVE_LOW (default 1 = fisik). Set 0 hanya saat bridge dipakai dengan Wokwi.

#include <WiFi.h>
#include <PubSubClient.h>
#include <ESP32Servo.h>
#include "config.h"

// GPIO34 is ADC1. ADC2 pins stop working while Wi-Fi is on.
static const int PIN_KY013 = 34;
// KY-018 photoresistor (lid light), also ADC1. Power the module from 3V3 so the ADC
// pin never sees more than 3.3 V.
static const int PIN_LDR = 32;
static const int PIN_TRIG = 5;
static const int PIN_ECHO = 18;  // behind a 1k/2k divider, the HC-SR04 echo is 5 V
static const int PIN_SERVO = 13;

static const uint32_t PERIOD_MS = 2000;
// Wi-Fi gets a longer retry gap so a slow join is not restarted mid-way.
static const uint32_t WIFI_RETRY_MS = 10000;
static const uint32_t MQTT_RETRY_MS = 5000;

static const float SUPPLY_MV = 3300.0f;
static const float SERIES_OHM = 10000.0f;
static const float NTC_OHM_25C = 10000.0f;
static const float NTC_BETA = 3950.0f;

static const char *TOPIC_ENV = "parcelbox/node/env";
static const char *TOPIC_FILL = "parcelbox/node/fill";
static const char *TOPIC_LOCK = "parcelbox/node/lock";
static const char *TOPIC_LID = "parcelbox/node/lid";
static const char *TOPIC_CMD = "parcelbox/cmd/lock";

struct Reading {
  float tempC;  // NAN when the sensor reads open or shorted
  bool echoOk;
  float distanceCm;
  float fillPct;
  int lidAdc;    // raw KY-018 light level, 0..4095
  bool lidOpen;  // light differs enough from the closed-box baseline
};

static WiFiClient wifi;
static PubSubClient mqtt(wifi);
static Servo servo;
static bool locked = true;
static bool lidOpen = false;  // hysteresis state for the KY-018 lid light

// Light level that means "lid closed", captured at boot (the box locks itself, so the
// lid should be closed then). 0 in config.h = measure it; a number = use it as-is.
static int lidBaseline = LID_ADC_BASELINE;

static int calibrateLid() {
#if LID_ADC_BASELINE == 0
  const int samples = 20;
  long sum = 0;
  Serial.println("Calibrating KY-018: keep the box closed for 2 seconds...");
  for (int i = 0; i < samples; i++) {
    sum += analogRead(PIN_LDR);
    delay(2000 / samples);
  }
  lidBaseline = sum / samples;
  Serial.printf("Lid baseline (closed): %d\n", lidBaseline);
#endif
  return lidBaseline;
}

// Open when the reading moves LID_ADC_DELTA away from the baseline, closed again at
// half of that. Working from the boot baseline makes the module's divider direction
// irrelevant, so any KY-018 orientation works.
static bool updateLid(int adc) {
  int delta = abs(adc - lidBaseline);
  if (lidOpen) {
    if (delta < LID_ADC_DELTA / 2) lidOpen = false;
  } else if (delta >= LID_ADC_DELTA) {
    lidOpen = true;
  }
  return lidOpen;
}

static float ntcTempC(float mv) {
  if (mv <= 0 || mv >= SUPPLY_MV) return NAN;
#if KY013_FLIP
  float ohm = SERIES_OHM * mv / (SUPPLY_MV - mv);  // NTC to GND
#else
  float ohm = SERIES_OHM * (SUPPLY_MV - mv) / mv;  // NTC to 3V3
#endif
  float invK = 1.0f / 298.15f + logf(ohm / NTC_OHM_25C) / NTC_BETA;
  return 1.0f / invK - 273.15f;
}

static float fillPct(float distanceCm) {
  float pct = (BOX_DEPTH_CM - distanceCm) / BOX_DEPTH_CM * 100.0f;
  return constrain(pct, 0.0f, 100.0f);
}

static Reading readSensors() {
  Reading r;
  r.tempC = ntcTempC(analogReadMilliVolts(PIN_KY013));

  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  unsigned long us = pulseIn(PIN_ECHO, HIGH, 30000);
  r.echoOk = us > 0;
  r.distanceCm = us * 0.0343f / 2.0f;
  r.fillPct = r.echoOk ? fillPct(r.distanceCm) : 0.0f;
  r.lidAdc = analogRead(PIN_LDR);
  r.lidOpen = updateLid(r.lidAdc);
  return r;
}

static void publishLock() {
  char msg[24];
  snprintf(msg, sizeof msg, "{\"locked\": %d}", locked ? 1 : 0);
  mqtt.publish(TOPIC_LOCK, msg);
}

// The only place that moves the servo or changes `locked`.
static void setLock(bool lockIt) {
  servo.write(lockIt ? LOCK_ANGLE : UNLOCK_ANGLE);
  locked = lockIt;
  publishLock();
}

static void publishLid(const Reading &r) {
  char msg[40];
  snprintf(msg, sizeof msg, "{\"adc\": %d, \"open\": %d}", r.lidAdc, r.lidOpen ? 1 : 0);
  mqtt.publish(TOPIC_LID, msg);
}

static void publishReading(const Reading &r) {
  char msg[64];
  if (!isnan(r.tempC)) {
    snprintf(msg, sizeof msg, "{\"temp_c\": %.1f}", r.tempC);
    mqtt.publish(TOPIC_ENV, msg);
  }
  if (r.echoOk) {
    snprintf(msg, sizeof msg, "{\"distance_cm\": %.1f, \"fill_pct\": %.0f}", r.distanceCm, r.fillPct);
    mqtt.publish(TOPIC_FILL, msg);
  }
  publishLid(r);
  publishLock();
}

static void printReading(const Reading &r) {
  Serial.printf("temp %.1f C  lid %s  ", r.tempC, r.lidOpen ? "open" : "closed");
  if (r.echoOk) Serial.printf("dist %.1f cm  fill %.0f %%\n", r.distanceCm, r.fillPct);
  else Serial.println("dist -- cm  fill -- %");
}

static void onMessage(char *topic, byte *payload, unsigned int len) {
  if (len == 6 && memcmp(payload, "unlock", 6) == 0) {
    Serial.println("lock: unlock");
    setLock(false);
  } else if (len == 4 && memcmp(payload, "lock", 4) == 0) {
    Serial.println("lock: lock");
    setLock(true);
  }
}

// Retries are rate-limited so loop() keeps reading sensors and holding the lock while offline.
static void keepConnected() {
  static uint32_t lastWifiTry = -WIFI_RETRY_MS;
  static uint32_t lastMqttTry = -MQTT_RETRY_MS;
  static bool wifiWasUp = false;
  uint32_t now = millis();

  if (WiFi.status() != WL_CONNECTED) {
    wifiWasUp = false;
    if (now - lastWifiTry >= WIFI_RETRY_MS) {
      lastWifiTry = now;
      Serial.println("wifi...");
      WiFi.begin(WIFI_SSID, WIFI_PASS);
    }
    return;
  }
  if (!wifiWasUp) {
    wifiWasUp = true;
    Serial.println("wifi ok");
  }
  if (!mqtt.connected() && now - lastMqttTry >= MQTT_RETRY_MS) {
    lastMqttTry = now;
    char id[32];
    snprintf(id, sizeof id, "parcelbox-node-%012llX", (unsigned long long)ESP.getEfuseMac());
    if (mqtt.connect(id)) {
      Serial.println("mqtt ok");
      mqtt.subscribe(TOPIC_CMD);
      publishLock();
    } else {
      Serial.printf("mqtt failed, state %d\n", mqtt.state());
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);

  ESP32PWM::allocateTimer(0);
  servo.setPeriodHertz(50);
  servo.attach(PIN_SERVO, 500, 2400);
  setLock(true);
  calibrateLid();  // the box is locked, so the lid should be closed right now

  WiFi.mode(WIFI_STA);
  mqtt.setServer(LAPTOP_IP, 1883);
  mqtt.setSocketTimeout(3);
  mqtt.setCallback(onMessage);
}

void loop() {
  static uint32_t lastReading = -PERIOD_MS;
  static bool lastLidOpen = false;

  keepConnected();
  mqtt.loop();

  // The lid light is polled every pass, so opening or closing goes out at once
  // instead of waiting for the next 2 s reading period.
  int adc = analogRead(PIN_LDR);
  bool openNow = updateLid(adc);
  if (openNow != lastLidOpen && mqtt.connected()) {
    char msg[40];
    snprintf(msg, sizeof msg, "{\"adc\": %d, \"open\": %d}", adc, openNow ? 1 : 0);
    mqtt.publish(TOPIC_LID, msg);
    Serial.printf("lid: %s\n", openNow ? "open" : "closed");
    lastLidOpen = openNow;
  }

  if (millis() - lastReading >= PERIOD_MS) {
    lastReading = millis();
    Reading r = readSensors();
    printReading(r);
    if (mqtt.connected()) {
      publishReading(r);
      lastLidOpen = r.lidOpen;
    }
  }
}

# Wiring guide: every wire, board by board

Follow the sections in order. Each wire gets a number, so you can tick them off as you go.
The pin tables and the reasoning are in [MANUAL-STEPS.md](MANUAL-STEPS.md) sections 5–7; this file is the drawing-only companion.

## 0. The big picture

```
        ┌────────────── THE BOX ─────────────────┐
        │ KY-013  HC-SR04  KY-018 (lid light)    │   KY-013, HC-SR04, KY-018,
        │    │        │          │               │   servo are wired to the ESP32.
        │ [ ESP32 ]──USB power                   │
        └─────┬──────────────────────────────────┘
              │ wires run out of the box (MPU, slot IR, camera)
        ┌─────┴─────────── next to the box ──────┐      MPU6050, KY-032, camera
        │ [ Raspberry Pi ] ── camera looks at slot│   are wired to the Pi.
        └─────┬──────────────────────────────────┘
              │ Wi-Fi (phone hotspot, 2.4 GHz)  ← NO wire between Pi and ESP32!
              │ (the lid state also travels over MQTT: node/lid → gateway)
        ┌─────┴──────────────────────────────────┐
        │ [ Laptop ]  Mosquitto broker (docker)  │   Every message goes through
        │             InfluxDB + Grafana         │   the broker on the laptop.
        │             vision service (OCR)       │
        └────────────────────────────────────────┘
```

Rules that prevent burned boards:

1. **Pi GPIO pins are 3.3 V only.** A 5 V signal on a Pi GPIO kills the Pi.
2. **ESP32 VIN pin = 5 V** (that's what HC-SR04 and the servo use). **3V3 pin = 3.3 V** (KY-013 and KY-018 — 3.3 V keeps the KY-018's output inside the ADC's range).
3. Wire colours (suggestion): red = +, black = GND, yellow/blue/green = signals.
4. Wire everything with power **unplugged**, then plug in.

## 1. ESP32 — Sensor Node (breadboard)

Parts: KY-013 (temperature), KY-018 (lid light), HC-SR04 (fill level), servo (the lock). 14 wires + 2 resistors.

```
                    ESP32 DevKit
                   ┌───────────────┐
        KY-013 S ──┤ GPIO34        │
   KY-013 mid(+) ──┤ 3V3       VIN ├── 5 V out → HC-SR04 VCC, servo +
     KY-013 (−) ───┤ GND       GND ├── GND rail → KY-013 −, KY-018 −, HC-SR04 GND, servo −
        KY-018 AO ──┤ GPIO32        │
        HC-SR04 Trig┤ GPIO5        │
     (divider) 1kΩ ─┤ GPIO18       │
        servo signal┤ GPIO13       │
                   └───────────────┘
```

| # | From | To | Note |
|---|---|---|---|
| 1 | KY-013 **S** | ESP32 **GPIO34** | analog input; ADC1 only (ADC2 dies when Wi-Fi is on) |
| 2 | KY-013 **middle (+)** | ESP32 **3V3** | |
| 3 | KY-013 **−** | breadboard GND rail | rail ties to ESP32 **GND** |
| 4 | KY-018 **AO** | ESP32 **GPIO32** | lid light, ADC1; module powered at 3.3 V (#5) keeps AO in range |
| 5 | KY-018 **middle (+)** | ESP32 **3V3** | not 5 V — protects the ADC pin |
| 6 | KY-018 **−** | breadboard GND rail | |
| 7 | HC-SR04 **VCC** | ESP32 **VIN** (5 V) | |
| 8 | HC-SR04 **Trig** | ESP32 **GPIO5** | |
| 9 | HC-SR04 **Echo** → **1 kΩ** | ESP32 **GPIO18** | the divider: Echo—1 kΩ—GPIO18 |
| 10 | ESP32 **GPIO18** → **2 kΩ** | breadboard GND rail | …and GPIO18—2 kΩ—GND. Skip both resistors only for HC-SR04P / RCWL-1601 |
| 11 | HC-SR04 **GND** | breadboard GND rail | |
| 12 | servo **signal** (orange/yellow) | ESP32 **GPIO13** | |
| 13 | servo **+** (red) | ESP32 **VIN** (5 V) | bigger servo (MG996R)? see the note below |
| 14 | servo **−** (brown/black) | breadboard GND rail | |

How the lid detection works: the KY-018 is a photoresistor. At boot (box locked, lid closed) the firmware measures the light level for 2 s as the **closed baseline** ([`calibrateLid()`](../firmware/sensor_node/sensor_node.ino)); opening the lid changes the light by more than `LID_ADC_DELTA` → `lid open`. No magnet involved.

- **ESP32 resets when the servo moves** → power the servo's + from a **separate 5 V supply** (USB power bank or phone charger) and connect **that supply's GND to the ESP32's GND**. Signal wire stays on GPIO13.
- Flash it: copy `config.example.h` → `config.h`, fill `WIFI_SSID`, `WIFI_PASS` (hotspot) and `LAPTOP_IP` (laptop's IP on the hotspot). `BOX_DEPTH_CM` comes later, after the box is built. `LID_ADC_DELTA` (default 600) may need tuning for your room.
- **Verify:** boot prints `Calibrating KY-018: keep the box closed...` — keep the box closed. Serial Monitor 115200 then shows every 2 s `temp … lid closed  dist … fill …`. Pinch the KY-013 → temp goes **up** (down? set `KY013_FLIP 1`, reflash). Wave over the HC-SR04 → `dist` changes. Open the lid (or cover/uncover the KY-018) → `lid: open` prints at once, `lid: closed` shortly after closing. False `lid: open` under a bright lamp? Raise `LID_ADC_DELTA`. Servo test from the laptop: `docker compose -f server/docker-compose.yml exec mosquitto mosquitto_pub -t parcelbox/cmd/lock -m unlock` → servo swings, `lock: unlock` on serial. Backwards? swap `LOCK_ANGLE`/`UNLOCK_ANGLE`.

## 2. Raspberry Pi — Gateway

Parts: MPU6050 (tilt), KY-032 (slot IR), camera. 10 wires, **all 3.3 V**.
Pin numbers below are **physical** — pin 1 is the corner pin next to the SD-card slot.

Where they land on the header (● = used):

```
        (corner by SD card)
 pin 1  ● 3V3          5V ○  pin 2
 pin 3  ● SDA (GPIO2)  5V ○  pin 4     ← MPU6050 SDA
 pin 5  ● SCL (GPIO3) GND ●  pin 6     ← SCL / MPU6050 GND
 pin 7  ○ GPIO4      GPIO14 ○ pin 8
 pin 9  ○ GND        GPIO15 ○ pin 10
 pin 11 ○ GPIO17     GPIO18 ○ pin 12
 pin 13 ● GPIO27      GND ●  pin 14   ← KY-032 OUT / KY-032 GND
 pin 15 ○ GPIO22     GPIO23 ○ pin 16
 pin 17 ● 3V3        GPIO24 ○ pin 18   ← KY-032 + (3.3 V rail)
```

| # | From | To | Note |
|---|---|---|---|
| 15 | MPU6050 **VCC** | Pi **pin 1** (3.3 V) | never 5 V |
| 16 | MPU6050 **GND** | Pi **pin 6** | |
| 17 | MPU6050 **SDA** | Pi **pin 3** (GPIO2) | I2C data |
| 18 | MPU6050 **SCL** | Pi **pin 5** (GPIO3) | I2C clock; **AD0 stays unconnected** → address 68 |
| 19 | KY-032 **+** | Pi **pin 17** (3.3 V) | |
| 20 | KY-032 **GND** | Pi **pin 14** | |
| 21 | KY-032 **OUT** | Pi **pin 13** (GPIO27) | leave the **EN jumper** on the module |
| — | camera | CSI ribbon (Pi camera) or USB | points at the slot from 20–30 cm |

The MPU6050 connects with 4 female–female jumpers **directly to the header** (a breadboard is optional, only as a pass-through). Before the box build it lives loose on the desk; in the box it is **glued flat** to an inside wall or the floor so it tilts with the box, and its wires run out to the Pi. The KY-032 also moves to the box wall at the drop zone.

The **lid is not wired to the Pi**: the KY-018 on the ESP32 publishes `parcelbox/node/lid`, the gateway forwards it as `parcelbox/gw/lid` over MQTT.

- One-time: `sudo raspi-config nonint do_i2c 0`, reboot, then `sudo apt install -y i2c-tools python3-gpiozero python3-opencv python3-picamera2`.
- **Verify:** `i2cdetect -y 1` shows `68` (69? tie MPU6050 AD0 to GND). `rpicam-hello --list-cameras` (or `ls /dev/video*`). Then from `~/smart-parcel-box` with the venv active: `export CAMERA=picamera2 && python gateway/gateway.py --check` →
  - hand 5–10 cm in front of KY-032 → `slot=1` (wrong range → turn its potentiometer; backwards? `export SLOT_INVERT=1`)
  - tilt the wiring bundle → `tilt` climbs past 15°
  - `check.jpg` saved → open it, the label would be readable at that angle and light

## 3. How the Pi and ESP32 "connect": they don't — by wire

Both join the same **phone hotspot (2.4 GHz; iPhone: Maximize Compatibility)**, together with the laptop:

```
phone hotspot ── laptop (broker, LAPTOP_IP) ── Raspberry Pi ── ESP32
```

1. `ipconfig` (Windows) / `hostname -I` (Linux) on the laptop → that's `LAPTOP_IP`
2. Laptop: `cd server && cp .env.example .env && docker compose up -d`; allow port 1883 in the firewall
3. ESP32: `LAPTOP_IP` in `config.h` (already done in section 1)
4. Pi: `export MQTT_HOST=<LAPTOP_IP>` then `python gateway/gateway.py` (keep it still 2 s for MPU calibration)

**Verify both boards talk:** `docker compose -f server/docker-compose.yml exec mosquitto mosquitto_sub -v -t 'parcelbox/#' -T parcelbox/gw/snapshot` → ESP32 lines (`parcelbox/node/env`, `node/fill`, `node/lid`, `node/lock`) and Pi lines (`parcelbox/gw/...`) interleave. `mqtt failed` on either board = wrong `LAPTOP_IP`, devices on different networks, or the firewall.

## 4. When the box is built (section 7)

- servo glued inside, under the lid edge, with a tab on the lid it catches at `LOCK_ANGLE`
- KY-018: inside the box near the lid seam, so opening the lid lets light in and closing leaves it dark
- KY-032: outside "drop zone", pointing at the courier's hands
- camera: 20–30 cm from the slot, good light (OCR fails in the dark)
- HC-SR04: inside top wall, pointing **down** at the floor → measure that distance → `BOX_DEPTH_CM` in `config.h` → reflash
- KY-013: inside the box. MPU6050: glued flat inside. ESP32: inside the box. Pi: next to the box with its wires in
- Power: ESP32 on USB, Pi on its own PSU, laptop on mains

## 5. If something doesn't work

| Symptom | Check |
|---|---|
| ESP32 stuck at `wifi...` | hotspot must be 2.4 GHz; SSID/password in `config.h` |
| either board: `mqtt failed` | wrong `LAPTOP_IP`, different network, firewall on 1883 |
| `i2cdetect` shows nothing | I2C not enabled or SDA/SCL swapped; after a fix, reboot |
| `i2cdetect` shows `68` but tilt never moves | VCC/GND loose — `imu read failed` in the gateway log means the same |
| `lid: open` all the time | a lamp shines into the box, or `LID_ADC_DELTA` too low — raise it in `config.h` |
| `lid` never goes `open` | the KY-018 sees the same light either way — point it at the lid seam, add light, or set `LID_ADC_BASELINE` to your closed-box ADC count |
| `slot` backwards | `SLOT_INVERT=1` |
| servo backwards | swap `LOCK_ANGLE` and `UNLOCK_ANGLE` in `config.h` |
| ESP32 resets on servo move | separate 5 V for the servo, shared GND |
| dashboard empty | is anything publishing? run the `mosquitto_sub` command above; `docker compose logs telegraf` |

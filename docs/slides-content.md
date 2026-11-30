# Slide content

Text for each slide of the course template (`2110575_IoT_Term_Project_Presentation_Outline`), in template order.
Copy it into the slides and add the screenshots listed in [MANUAL-STEPS.md](MANUAL-STEPS.md) section 10.
Replace every `<...>` with your own result.

## 14.1 Project objectives and SDGs

**Smart Parcel Box.** A parcel box that opens only for parcels addressed to the owner, locks itself after the delivery, and warns the owner if someone tilts or lifts it.

Objectives:

1. Reduce parcel theft at the door.
2. Accept a delivery with no app or code for the courier. The box reads the label.
3. Show the owner live and past box data: lock, lid, fill level, temperature, and every delivery photo.

SDGs:

| SDG | How the box helps |
|---|---|
| 9. Industry, Innovation and Infrastructure | Low-cost IoT infrastructure for last-mile delivery |
| 11. Sustainable Cities and Communities | Safer homes. Parcels are not left in the open |
| 12. Responsible Consumption and Production | Fewer failed or repeated deliveries, so fewer extra trips and less replacement packaging |

## 14.2 System architecture

Use the diagram [`architecture.png`](architecture.png).

Explanation:

- The **Sensor Node** (ESP32) is inside the box. It reads the temperature (KY-013), the fill level (ultrasonic) and the lid light (KY-018), and it drives the servo lock.
- The **Gateway** (Raspberry Pi) reads the slot sensor (KY-032), the tilt sensor (MPU6050 over I2C), and the camera. It receives the lid state from the Sensor Node and runs the lock state machine.
- Both boards talk only through the **MQTT broker** (Mosquitto) on the server laptop.
- On the server, **Telegraf** copies the readings into **InfluxDB**, and **Grafana** shows them.
- The **vision service** reads each photo with EasyOCR and asks Gemini for a caption.

Discussion:

- MQTT decouples the parts. Each board works on its own, and you can restart the server without reflashing anything.
- The vision service runs on the laptop, not on the Pi. EasyOCR needs PyTorch, which is too slow on a Pi.
- Only the gateway decides when to lock or unlock. One decision maker means two parts can never send opposite commands.
- The unlock decision uses OCR only. If the internet or Gemini is down, the box still works.

## 14.3 Input and output

| Input | Sensor or source | Output it drives |
|---|---|---|
| Parcel at the slot | KY-032 IR | Camera takes a photo |
| Label text | Camera + EasyOCR | Servo unlocks if the label names the owner |
| Lid closed again | KY-018 light sensor | Servo locks |
| Box tilted or lifted | MPU6050 (I2C) | `theft_alarm` event on the dashboard |
| Free space | Ultrasonic | Fill gauge. The box refuses parcels above 85 % |
| Temperature | KY-013 | Temperature chart |
| Delivery photo | Camera + Gemini | Caption in the dashboard table |

## 14.4 Strengths and limitations

Strengths:

- The courier needs no app, account, or code.
- The box locks itself after every delivery, or 30 s after an unlock if nobody opens the lid.
- It reads Thai and English labels.
- It keeps working without the internet. Only the Gemini caption needs it.
- The dashboard keeps the full history of every reading and every decision.

Limitations:

- Anyone with a fake label that shows the owner's name can open the box.
- OCR needs good light and a readable label. Accuracy on our test set was `<accuracy>` (section 9.1).
- One photo takes about 5 s to read on a laptop CPU.
- KY-032 sees any object, not only a parcel. MPU6050 cannot tell a theft from a bump.
- MQTT has no password or encryption. This setup is for a demo on a private network only.
- The server laptop must stay on.

## 14.5 Comparison with commercial products

| | This project | Smart delivery box (for example Yale Smart Delivery Box) | Shared parcel lockers (station lockers) | Doorbell camera (for example Ring) |
|---|---|---|---|---|
| Keeps the parcel locked | Yes | Yes | Yes | No |
| Checks who the parcel is for | Yes, OCR on the label | No | Yes, through the courier's system | No |
| Courier needs an app or code | No | No | Yes | No |
| Detects theft of the box | Yes, tilt and lift | No | Fixed in place | Records video only |
| Fill level and temperature | Yes | No | No | No |
| Cost | Parts we already own | Bought product | Free to use, but you travel to the locker | Bought product + subscription |

The product columns come from general product descriptions. Check each product's current web page before you present, and correct any row that changed.

## 1. Five sensor types

| Sensor | What it measures | Board |
|---|---|---|
| HC-SR04 ultrasonic | Distance to the parcels, which gives the fill level | Sensor Node |
| KY-013 | Temperature inside the box (analog NTC) | Sensor Node |
| MPU6050 | Acceleration. Gives tilt and lift (I2C) | Gateway |
| KY-018 | Light level. Lid open lets light in, closed leaves it dark | Sensor Node |
| KY-032 | Object in front of the slot (infrared) | Gateway |
| Camera | Photo of the parcel label | Gateway |

## 2. I2C

The MPU6050 talks I2C at address `0x68` on bus 1 of the Raspberry Pi (SDA on GPIO2, SCL on GPIO3).
The gateway writes `0` to register `0x6B` to wake the chip. Then it reads 6 bytes from register `0x3B`, which are the X, Y and Z acceleration as signed 16-bit values. It divides each value by 16384 to get g.
Code snapshot: the `read_accel` function in `gateway/gateway.py`.

## 3. Sensor Node platform

The ESP32 reads three sensors (KY-013, the ultrasonic and the KY-018 lid light) every 2 s and publishes them to `parcelbox/node/env`, `parcelbox/node/fill` and `parcelbox/node/lid`.
It also owns the servo and reports the lock state on `parcelbox/node/lock`.

## 4. Gateway platform

The Raspberry Pi reads the MPU6050, the KY-032 and the camera, and receives the lid state from the ESP32.
It publishes `parcelbox/gw/motion`, `parcelbox/gw/lid`, `parcelbox/gw/slot` and `parcelbox/gw/snapshot`. It decides when the box unlocks and locks.

## 5. Actuator

A servo motor is the lock. At `LOCK_ANGLE` its arm sits under a tab on the lid, so the lid cannot open. At `UNLOCK_ANGLE` the arm swings clear.
It moves only when the gateway sends `lock` or `unlock` on `parcelbox/cmd/lock`.

## 6. Camera

When KY-032 sees an object at the slot, the gateway takes one photo and publishes the JPEG on `parcelbox/gw/snapshot`.
The vision service saves every photo in `vision/captures/`. Show 2 or 3 of them.

## 7.1 Image processing with a pretrained model

EasyOCR is a pretrained deep-learning text reader. It reads Thai and English text on the shipping label.
The service removes spaces, changes the text to upper case, and checks if it contains an owner name from `OWNER_KEYWORDS`.

## 7.2 AI service

Google Gemini (`gemini-2.5-flash`) gets the same photo. It returns a one-sentence caption and whether the photo shows a parcel.
The caption appears in the dashboard's vision table, so the owner knows what was delivered.

## 8. The image result changes the system

- If the OCR text names the owner and the box is below 85 % full, the gateway sends `unlock` to the servo.
- If the label names someone else, the box stays locked, and the dashboard shows `denied_no_match`.
- Every result is stored in InfluxDB and shown on the dashboard.

## 9.1 Quantitative evaluation

Test data: `<N>` photos from the box camera. `<n1>` labels name the owner and `<n0>` labels name someone else. They include blur, distance, dim light, and tilted labels.
Run `python vision/evaluate.py eval/images` and copy the table from `eval/out/report.md`:

| Metric | Value |
|---|---|
| Accuracy | `<...>` |
| Precision (the box opened only for the owner) | `<...>` |
| Recall (the owner's parcels that opened the box) | `<...>` |
| Mean OCR time | `<...>` ms |
| Throughput | `<...>` fps |

Precision matters most. A false unlock opens the box for someone who is not delivering to the owner, and that person can reach the parcels already inside.

A pilot run on 6 generated labels gave 66.7 % accuracy, 100 % precision, 50 % recall, and 0.21 fps on a laptop CPU. The two misses were a blurred label and a small, dark label.

## 9.2 Qualitative evaluation

Show 2 or 3 photos from `eval/out/success/` and 2 or 3 from `eval/out/failure/`, each with its OCR text from the report.
For each failure, say why it failed, for example blur, glare, a small font, or a crumpled label.

## 10. MQTT topics

| Topic | Source | Purpose |
|---|---|---|
| `parcelbox/node/env` | ESP32, KY-013 | Temperature inside the box |
| `parcelbox/node/fill` | ESP32, ultrasonic | Distance and fill level |
| `parcelbox/node/lock` | ESP32, servo | Actual lock state |
| `parcelbox/cmd/lock` | Gateway | Command to the servo: `lock` or `unlock` |
| `parcelbox/node/lid` | ESP32, KY-018 | Lid light level, open or closed |
| `parcelbox/gw/lid` | Pi, from the node | Lid open or closed, forwarded |
| `parcelbox/gw/slot` | Pi, KY-032 | Object at the slot |
| `parcelbox/gw/motion` | Pi, MPU6050 | Acceleration, tilt, theft alarm |
| `parcelbox/gw/snapshot` | Pi, camera | JPEG photo for the vision service |
| `parcelbox/gw/event` | Pi, state machine | Decisions: unlocked, locked, denied, theft alarm |
| `parcelbox/vision/result` | Vision service | OCR text, owner match, Gemini caption, timings |

AI in the system: EasyOCR and Gemini run in the vision service, which subscribes to `parcelbox/gw/snapshot` and publishes `parcelbox/vision/result`.

## 11. Server

On-premise. The message queue (Mosquitto), Telegraf, InfluxDB and Grafana run as Docker containers on the team's laptop.
`docker compose up -d` in `server/` starts all four from `docker-compose.yml`. The ESP32 and the Pi connect to the laptop's IP address on port 1883.

## 12. Time-series database

InfluxDB 2 stores every reading as one measurement, `parcelbox`, with the MQTT topic as a tag. The fields are the JSON values, for example `temp_c`, `fill_pct`, `tilt_deg`, `ocr_text`, and `event`.
Photos and lock commands are not stored.
Grafana reads the history with Flux queries, for example:

```flux
from(bucket: "parcelbox")
  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)
  |> filter(fn: (r) => r.topic == "parcelbox/node/env" and r._field == "temp_c")
  |> aggregateWindow(every: v.windowPeriod, fn: last)
```

## 13. Dashboard

Grafana refreshes every 5 seconds.

- **Real-time row.** Temperature now, fill gauge, lock, lid, parcel at the slot, and theft alarm.
- **History.** Temperature, fill level, and tilt charts, plus a lid, slot and lock timeline. Use the time picker to look back hours or days.
- **Tables.** The last 50 vision results (OCR text, match, Gemini caption, timings) and the last 50 events.

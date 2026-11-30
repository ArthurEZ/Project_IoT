# Manual steps: what the team has to do by hand

Slides **and** video are due in myCourseVille by **9:00 AM, Dec 2, 2026**.

The code is done (GitHub: `pawarisklampol49-maker/smart-parcel-box`). This file covers the work only people can do:
wiring, flashing, building the box, testing, taking photos, recording and the slides.
Slide text is drafted in [`slides-content.md`](slides-content.md).

## 0. Who does what, and when

| Person | Job | Sections |
|---|---|---|
| A | ESP32 Sensor Node: wire, flash, test | 5 |
| B | Raspberry Pi Gateway: wire, set up, test | 6 |
| C | Server laptop, Gemini key, evaluation photos | 1, 2, 3, 4, 9 |
| D | Box build, screenshots, video, slides | 7, 10, 11, 12 |

| When | Goal |
|---|---|
| Nov 30 evening | Server running (sections 2–4). ESP32 wired and publishing (section 5) |
| Dec 1 morning | Pi wired and publishing (section 6), box built (section 7) |
| Dec 1 afternoon | Full system test (section 8), evaluation photos (section 9) |
| Dec 1 evening | Screenshots, video, slides (sections 10–12) |
| Dec 2 before 9:00 | Upload slides + video to myCourseVille |

## 1. Parts checklist

You have: ESP32, Raspberry Pi, camera, servo motor, Ultrasonic (HC-SR04), MPU6050, KY-013, KY-018, KY-032, breadboard.

The servo is the lock. It is the only part that counts as an actuator. A buzzer or an LED does **not** count.
If your servo is bigger than an SG90 (for example an MG996R), power it from a separate 5 V supply (section 5).

Also get:
- [ ] **Good light near the box.** The KY-018 lid sensor works by light: opening the lid must change how much light reaches it. No magnet is needed.
- [ ] **1 kΩ and 2 kΩ resistors.** They make a voltage divider for the ultrasonic Echo pin. Skip them if your ultrasonic module is a 3.3 V type (HC-SR04P or RCWL-1601).
- [ ] Jumper wires (male–female and male–male).
- [ ] A box with a lid (plastic or thick cardboard), plus tape and hot glue.
- [ ] **Power.** A USB cable for the ESP32, the Pi's own power supply, and a phone with a hotspot.
- [ ] Printed or hand-written **test labels** (section 9).

## 2. Network (do this first)

Campus Wi-Fi usually blocks devices from talking to each other, and **the ESP32 only works on 2.4 GHz**.

1. Turn on a **phone hotspot**. On an iPhone, enable **Maximize Compatibility** (forces 2.4 GHz).
2. Connect the **laptop**, the **Raspberry Pi** and the **ESP32** to that hotspot.
3. On the laptop, find its IP address and write it down. All the steps below call it `LAPTOP_IP`.
   - Linux: `hostname -I`
   - Windows: `ipconfig` (the IPv4 address)
   - Mac: `ipconfig getifaddr en0`
4. If the laptop runs a firewall, allow ports 1883 (MQTT) and 3000 (Grafana).
   For example, on Linux: `sudo ufw allow 1883/tcp && sudo ufw allow 3000/tcp`. On Windows, click **Allow** when Docker asks.

## 3. Server laptop: MQTT + InfluxDB + Grafana

You need Docker (Docker Desktop on Windows/Mac) and git.

```sh
git clone https://github.com/pawarisklampol49-maker/smart-parcel-box.git
cd smart-parcel-box/server
cp .env.example .env          # Windows: copy .env.example .env
docker compose up -d
```

Check it works with fake data:

```sh
cd ..
pip install paho-mqtt
python tools/simulate.py      # leave it running, Ctrl+C to stop
```

- Open **http://localhost:3000**, log in as `admin` / `admin`, and skip the password change. The **Smart Parcel Box** dashboard should fill with data within about 10 seconds.
- Open **http://localhost:8086** and log in as `admin` / `parcelbox123`. That's the InfluxDB UI, which you'll need for a screenshot.
- To watch all MQTT messages live:
  `docker compose -f server/docker-compose.yml exec mosquitto mosquitto_sub -v -t 'parcelbox/#' -T parcelbox/gw/snapshot`

**Stop the simulator before the real demo.** Otherwise fake and real data mix.

To wipe all stored data and start clean: `docker compose down -v`, then `docker compose up -d`.

## 4. Gemini key + vision service (on the laptop)

1. Go to **https://aistudio.google.com/apikey** and create an API key. Never put the key in git.
2. Install the vision service. It needs **Python 3.12** (PyTorch has no wheels for the newest Python yet). With `uv`:

   ```sh
   cd smart-parcel-box/vision
   uv venv -p 3.12 .venv
   source .venv/bin/activate          # Windows: .venv\Scripts\activate
   uv pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
   uv pip install -r requirements.txt
   pytest -q                          # 4 passed
   ```

3. Run it. `OWNER_KEYWORDS` = the names on the labels that should open the box (the owner). Use English and Thai spellings, separated by commas:

   ```sh
   export GEMINI_API_KEY=your-key
   export OWNER_KEYWORDS="SOMCHAI,สมชาย"
   python vision_service.py
   ```

   On Windows, use `set GEMINI_API_KEY=...` instead of `export`.

   The first start downloads the OCR models (~100 MB). Wait for `connected, waiting for snapshots`.

   If you see `gemini failed: 404`, the model name changed. Copy the current "Flash" model name from AI Studio and run `export GEMINI_MODEL=<that name>`.

## 5. ESP32 Sensor Node (temperature, fill level, servo lock)

### Wiring

| Part | Part pin | ESP32 pin |
|---|---|---|
| KY-013 temperature | S | GPIO34 |
| KY-013 | middle pin (+) | 3V3 |
| KY-013 | − | GND |
| KY-018 light (lid) | S (AO) | GPIO32 |
| KY-018 | middle pin (+) | 3V3 |
| KY-018 | − | GND |
| HC-SR04 ultrasonic | VCC | VIN (5 V) |
| HC-SR04 | Trig | GPIO5 |
| HC-SR04 | Echo | **Echo → 1 kΩ → GPIO18**, and **GPIO18 → 2 kΩ → GND** (the divider turns 5 V into about 3.3 V) |
| HC-SR04 | GND | GND |
| Servo | signal (orange or yellow) | GPIO13 |
| Servo | + (red) | VIN (5 V) |
| Servo | − (brown or black) | GND |

If the ESP32 resets every time the servo moves, power the servo from a separate 5 V supply. Connect that supply's GND to the ESP32's GND.

### Flash

1. Install **Arduino IDE 2**.
2. Add the ESP32 boards. Under **File → Preferences → Additional boards manager URLs**, add
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`, then in **Boards Manager** install **esp32 by Espressif**.
3. In **Library Manager**, install **PubSubClient** (by Nick O'Leary) and **ESP32Servo** (by Kevin Harrington).
4. In `firmware/sensor_node/`, copy `config.example.h` to **`config.h`**. Fill in your hotspot name, password and `LAPTOP_IP`.
   For `BOX_DEPTH_CM`, put in the distance from the ultrasonic sensor to the empty box floor (measure it after section 7).
   For the KY-018, `LID_ADC_BASELINE 0` measures the closed-box light level at boot (keep the box closed then, like the MPU6050 keep-still step), and `LID_ADC_DELTA` (600 by default) is how much the light must change before the lid counts as open. Raise it if a bright room causes false `lid: open`.
5. Open `firmware/sensor_node/sensor_node.ino`, select board **ESP32 Dev Module**, choose the port, then click **Upload**.
   If the upload hangs at `Connecting...`, hold the **BOOT** button on the ESP32 until it starts.
6. Open **Serial Monitor** at **115200**. Boot prints the KY-018 calibration line, then `wifi ok`, `mqtt ok`, and a line every 2 s like `temp 29.8 C  lid closed  dist 27.4 cm  fill 8 %`.

### Test

- **Temperature.** Pinch the KY-013 between your fingers. The temperature must go **up**.
  If it goes down, set `KY013_FLIP 1` in `config.h` and upload again.
- **Fill level.** Move your hand over the ultrasonic sensor. The distance changes.
- **Lid light.** Open the lid or cover the KY-018 with your hand. Serial Monitor prints `lid: open`, and `lid: closed` a moment after closing. If a bright lamp keeps it `lid: open`, raise `LID_ADC_DELTA` in `config.h`.
- **Servo.** Run these on the laptop. The servo should move, and Serial Monitor prints `lock: unlock` or `lock: lock`:

  ```sh
  docker compose -f server/docker-compose.yml exec mosquitto mosquitto_pub -t parcelbox/cmd/lock -m unlock
  docker compose -f server/docker-compose.yml exec mosquitto mosquitto_pub -t parcelbox/cmd/lock -m lock
  ```

  If locked and unlocked come out backwards for your latch, swap `LOCK_ANGLE` and `UNLOCK_ANGLE` in `config.h`.

## 6. Raspberry Pi Gateway (slot, MPU6050, camera, lock logic)

Use Raspberry Pi OS (Bookworm) and connect the Pi to the hotspot.

### Enable I2C (and the camera, if you use a Pi camera)

```sh
sudo raspi-config nonint do_i2c 0
sudo apt update && sudo apt install -y i2c-tools python3-gpiozero python3-opencv python3-picamera2 git
sudo reboot
```

### Wiring

The table uses physical pin numbers. Pin 1 is the corner pin next to the SD card side. Use **3.3 V only**. A 5 V signal on a GPIO pin kills the Pi.

| Part | Part pin | Pi pin |
|---|---|---|
| MPU6050 (I2C) | VCC | pin 1 (3.3 V) |
| MPU6050 | GND | pin 6 (GND) |
| MPU6050 | SDA | pin 3 (GPIO2) |
| MPU6050 | SCL | pin 5 (GPIO3) |
| KY-032 IR (slot) | + | 3.3 V (pin 1 or 17, share with a breadboard rail) |
| KY-032 | GND | pin 14 (GND) |
| KY-032 | OUT | pin 13 (GPIO27). Leave the **EN jumper** on the module |
| Camera | ribbon to the CSI port (Pi camera), or USB | |

The lid is not wired to the Pi. The KY-018 on the ESP32 reports it on `parcelbox/node/lid`, and the gateway forwards it as `parcelbox/gw/lid`.

To check the MPU6050, run `i2cdetect -y 1`. It must show **68**.

Check the camera:
- Pi camera: `rpicam-hello --list-cameras`
- USB camera: `ls /dev/video*`

### Install and test

```sh
git clone https://github.com/pawarisklampol49-maker/smart-parcel-box.git
cd smart-parcel-box
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r gateway/requirements.txt
pytest -q gateway                      # logic tests, no hardware needed
```

Set where the camera is (`picamera2` for a Pi camera, `0` for a USB camera, or a stream URL), then run the sensor check:

```sh
export CAMERA=picamera2
python gateway/gateway.py --check
```

`--check` saves one photo as `check.jpg` (open it and check the label would be readable), then prints the sensors every half second:

- **Lid** is not checked here — the KY-018 on the ESP32 owns it. Test it there (section 5); it reaches the dashboard once both boards run with MQTT.
- **Slot.** Put a hand in front of KY-032 and it should say `slot=1`. Turn its potentiometer to set the range (about 5–10 cm). If it's backwards, run `export SLOT_INVERT=1`.
- **Motion.** Tilt the board and `tilt` should rise above 15°.

Then run it for real (Ctrl+C to stop):

```sh
export MQTT_HOST=LAPTOP_IP
python gateway/gateway.py
```

At start the gateway calibrates the MPU6050 and the ESP32 calibrates the KY-018, so **keep the box still and closed for 2 seconds**.

## 7. Build the box

- **Lock.** Glue the servo inside the box, just under the lid edge. With the arm at `LOCK_ANGLE` it should sit under a tab (plastic or cardboard) glued to the lid, so the lid can't lift. At `UNLOCK_ANGLE` it should swing clear.
- **Lid sensor.** Glue the KY-018 inside the box near the lid seam, so opening the lid lets light in and closing leaves it dark. Its wires go to the ESP32.
- **Slot sensor.** Mount KY-032 at the outside "drop zone", pointing outward, where a courier holds the parcel label.
- **Camera.** Mount it looking at the same spot from about 20–30 cm away, with good light. OCR fails in the dark.
- **Fill level.** Mount the ultrasonic inside, on the top of the box wall, pointing **down** at the floor. Measure the distance from the sensor to the floor in cm, and put it in `BOX_DEPTH_CM` (section 5).
- **Temperature.** Put KY-013 inside the box.
- **MPU6050.** Glue it flat to the inside wall or floor of the box, so it moves with the box.
- **Boards.** Put the ESP32 inside the box. The Pi can sit next to the box, since it carries the camera and MPU6050 wires.

## 8. Full system test (this is also the video demo)

Run all four pieces: the server (section 3, **without** the simulator), the vision service (section 4), the ESP32 (section 5) and the gateway (section 6).
Then go through this list:

1. **Right recipient:** hold a label with the owner name at the slot. Within about 10 seconds the dashboard shows the OCR text (OCR takes about 5 s per photo on a laptop CPU), the lock goes **UNLOCKED** and Events shows `unlocked`.
2. Open the lid, put a parcel in and close the lid. The box locks itself, and Events shows `locked`.
3. **Wrong recipient:** hold a label with another name. The box stays locked, and Events shows `denied_no_match`.
4. **No lid opened:** unlock with a right label but don't open the lid. It relocks after 30 s.
5. **Box full:** put enough in that fill goes above 85 %, then hold a right label. Events shows `denied_full`.
6. **Theft:** tilt or lift the box. Theft alarm turns red, and Events shows `theft_alarm`.

If a step fails, see **Troubleshooting** at the bottom.

## 9. Evaluation photos (rubric 9.1 and 9.2)

1. Make **at least 40 labels**: 20 with the owner name (some English, some Thai, some printed, some hand-written) and 20 with other names.
   Include hard cases on purpose, such as a blurry label, one far away, one in dim light, one tilted, one crumpled or one half covered. Those become your "unsuccessful cases".
2. Take the photos with the **real box camera**. Run the full system and hold each label at the slot.
   Every photo is saved on the laptop in `vision/captures/`.
3. Copy the photos into `eval/images/` and create `eval/images/labels.csv`:

   ```csv
   file,expected
   20261201-140512.jpg,1
   20261201-140530.jpg,0
   ```

   Use `1` if the label is addressed to the owner, `0` if not.
4. Run (in the vision venv, with `OWNER_KEYWORDS` set):

   ```sh
   python vision/evaluate.py eval/images
   ```

   You get accuracy, precision, recall and fps, plus `eval/out/report.md` with every case. The photos are sorted into `eval/out/success/` and `eval/out/failure/`.
   If Gemini returns `429` (free-tier rate limit), add `--no-ai` for the numbers. Then show a few Gemini captions from live captures instead.

## 10. Screenshots for the slides

| Slide | Screenshot |
|---|---|
| 1 (5 sensors) | Photo of each sensor + the SG90 |
| 2 (I2C) | Photo of the MPU6050 wiring + the `read_accel` function in `gateway/gateway.py` + the `i2cdetect -y 1` output |
| 3 (Sensor Node) | Arduino Serial Monitor showing temp / dist / fill |
| 4 (Gateway) | Terminal running `gateway.py --check` or `gateway.py` |
| 5 (actuator) | Photo of the servo latch, locked and unlocked |
| 6 (camera) | A capture from `vision/captures/` |
| 7.1 / 7.2 | Vision service terminal showing OCR text + Gemini caption |
| 8 | Dashboard Events: `unlocked` / `denied_no_match` after a label |
| 9.1 / 9.2 | The metric table + a few success/failure photos from `eval/out/` |
| 10 (MQTT) | **MQTT Explorer** app (mqtt-explorer.com) connected to `LAPTOP_IP:1883`, showing the `parcelbox/...` topics |
| 11 (server) | `docker compose ps` output |
| 12 (database) | InfluxDB Data Explorer (http://localhost:8086) with a query |
| 13 (dashboard) | The Grafana dashboard: the top row is live, the charts are history |

## 11. Record the video (~5 min, rubric 15)

| Time | Show |
|---|---|
| 0:00–0:30 | Problem (stolen / lost parcels) and what the box does |
| 0:30–1:30 | Hardware tour: each sensor, which board it's on (Sensor Node vs Gateway), the I2C MPU6050, the servo lock |
| 1:30–2:45 | Live demo: steps 1, 2, 3 and 6 of section 8, with the dashboard visible |
| 2:45–3:45 | System: MQTT Explorer topics → InfluxDB → Grafana live + history |
| 3:45–4:30 | Vision: OCR text + Gemini caption, then the evaluation numbers and success/fail cases |
| 4:30–5:00 | Strengths, limitations, wrap-up |

To earn the quality point, record the screen with OBS and the hardware with a phone on a stand. Use a quiet room, add subtitles, and edit in CapCut.

## 12. Slides

Copy the text from [`slides-content.md`](slides-content.md) into the course template, add the screenshots from section 10, put in your group number and names, then **upload slides + video before 9:00 AM Dec 2**.

## Troubleshooting

| Problem | Fix |
|---|---|
| ESP32 stuck at `wifi...` | Hotspot must be 2.4 GHz. Check the SSID and password in `config.h` |
| ESP32 or gateway: `mqtt failed` | Wrong `LAPTOP_IP`, the laptop is on a different network, or a firewall blocks port 1883 |
| Dashboard is empty | Is anything publishing? Run the `mosquitto_sub` command (section 3). Check `docker compose logs telegraf` |
| Nothing happens at the slot | Watch `slot=` in `gateway.py --check` and turn KY-032's potentiometer |
| `lid: open` never clears | A lamp shines into the box, or `LID_ADC_DELTA` is too low — raise it in `config.h` |
| Lid never shows `lid: open` | KY-018 sees the same light either way — aim it at the lid seam, add light, or set `LID_ADC_BASELINE` to the closed-box ADC count |
| Box never unlocks | Check the vision terminal: is the owner name in the OCR text, and is `OWNER_KEYWORDS` set? |
| OCR text is garbage | Better light, camera closer, bigger/bolder label text |
| `gemini failed: 429` | Free-tier rate limit. Wait a minute. The lock still works without Gemini |
| ESP32 resets when the servo moves | Power the servo from a separate 5 V supply with a shared GND |
| Gateway prints `imu read failed` | An MPU6050 wire is loose. The box keeps working, but theft detection is off until you fix the wire |

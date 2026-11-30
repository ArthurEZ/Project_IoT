# Smart Parcel Box

A parcel box that reads the shipping label with a camera, opens only for parcels addressed to the owner, locks itself after the delivery, and warns the owner if someone tilts or lifts it.
Term project for 2110575 IoT Systems and Digital Solutions (2026/1).

![System architecture](docs/architecture.png)

| Part | Folder | Runs on |
|---|---|---|
| Sensor Node: temperature, fill level, lid light, servo lock | `firmware/sensor_node` | ESP32 |
| Gateway: slot, tilt (I2C), camera, lock state machine | `gateway` | Raspberry Pi |
| MQTT broker, Telegraf, InfluxDB, Grafana | `server` | Laptop (Docker) |
| OCR owner match, Gemini caption, evaluation | `vision` | Laptop (Python 3.12) |
| Fake sensor data for the dashboard | `tools/simulate.py` | Laptop |

The MQTT topic contract is in [issue #1](https://github.com/pawarisklampol49-maker/smart-parcel-box/issues/1).

## Run it

Follow [docs/MANUAL-STEPS.md](docs/MANUAL-STEPS.md). It covers wiring, flashing, setup, testing, evaluation, and the demo.
To see the dashboard without hardware:

```sh
cd server && cp .env.example .env && docker compose up -d && cd ..
pip install paho-mqtt && python tools/simulate.py
```

Then open http://localhost:3000 and log in as `admin` / `admin`.

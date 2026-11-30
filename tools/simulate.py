"""Fake sensor data on every stored MQTT topic, so the dashboard works before the hardware does.

    pip install paho-mqtt
    python tools/simulate.py [--host localhost] [--seconds 0]   # 0 = run forever
"""
import argparse, json, math, random, time
import paho.mqtt.client as mqtt

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="localhost")
ap.add_argument("--seconds", type=float, default=0)
args = ap.parse_args()

c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
c.connect(args.host, 1883)
c.loop_start()
pub = lambda topic, data: c.publish(topic, json.dumps(data))

start, temp, fill, step, ok = time.time(), 30.0, 10.0, 0, True
while not args.seconds or time.time() - start < args.seconds:
    temp += random.uniform(-0.3, 0.3)
    pub("parcelbox/node/env", {"temp_c": round(temp, 2)})
    pub("parcelbox/node/fill", {"distance_cm": round(30 * (1 - fill / 100), 1), "fill_pct": round(fill, 1)})
    tilt = abs(random.gauss(0, 1.5)) + (25 if step % 60 == 45 else 0)
    pub("parcelbox/gw/motion", {"ax": 0.0, "ay": round(math.sin(math.radians(tilt)), 3), "az": round(math.cos(math.radians(tilt)), 3),
                                "tilt_deg": round(tilt, 1), "alarm": int(tilt > 15)})
    if tilt > 15:
        pub("parcelbox/gw/event", {"event": "theft_alarm"})
    phase = step % 30  # every 60 s: a delivery
    present, locked, lid = int(phase in (2, 3)), int(not (ok and 4 <= phase <= 8)), int(ok and phase in (6, 7))
    pub("parcelbox/gw/slot", {"present": present})
    pub("parcelbox/node/lock", {"locked": locked})
    pub("parcelbox/gw/lid", {"open": lid})
    if phase == 3:
        ok = random.random() < 0.8
        pub("parcelbox/vision/result", {"match": int(ok), "is_parcel": 1, "ocr_ms": random.randint(400, 900), "ai_ms": random.randint(800, 2000),
                                        "ocr_text": "TO: SOMCHAI K. BANGKOK 10330" if ok else "TO: WICHAI J.", "caption": "A brown cardboard box with a shipping label"})
        pub("parcelbox/gw/event", {"event": "unlocked" if ok else "denied_no_match"})
    if phase == 9 and ok:
        pub("parcelbox/gw/event", {"event": "locked"})
        fill = min(fill + random.uniform(5, 15), 95) if fill < 90 else 5
    step += 1
    time.sleep(2)

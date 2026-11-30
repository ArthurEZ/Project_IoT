"""Listens for gateway snapshots, runs OCR + Gemini, publishes parcelbox/vision/result.

    MQTT_HOST=localhost GEMINI_API_KEY=... OWNER_KEYWORDS="SOMCHAI,สมชาย" python vision/vision_service.py
"""
import json, os, pathlib, time
import paho.mqtt.client as mqtt
import pipeline

CAPTURES = pathlib.Path(__file__).parent / "captures"
CAPTURES.mkdir(exist_ok=True)


def on_message(client, userdata, msg):
    result = pipeline.analyse(msg.payload)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (CAPTURES / f"{stamp}.jpg").write_bytes(msg.payload)
    (CAPTURES / f"{stamp}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    client.publish("parcelbox/vision/result", json.dumps(result, ensure_ascii=False))
    print(stamp, result)


def on_connect(client, userdata, flags, reason, props):
    client.subscribe("parcelbox/gw/snapshot")
    print("connected, waiting for snapshots")


if not pipeline.OWNER_KEYWORDS:
    print("warning: OWNER_KEYWORDS is empty, so no label will unlock the box")
pipeline.reader()  # load the OCR model now, so the first delivery isn't slow
c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
c.on_connect, c.on_message = on_connect, on_message
c.connect(os.environ.get("MQTT_HOST", "localhost"), 1883)
c.loop_forever()

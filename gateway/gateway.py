"""Raspberry Pi gateway: reads lid, slot and MPU6050, talks MQTT, runs logic.step().

Run `python gateway/gateway.py --check` to test the sensors without MQTT.
"""
import argparse
import importlib
import io
import json
import os
import queue
import struct
import sys
import time

from logic import (
    Capture, Command, Config, Event, Fill, Lid, Machine, Motion, Slot, Tick, Vision,
    is_alarm, step, tilt_deg,
)

MPU_ADDR = 0x68
LOOP_SECONDS = 0.2
PUBLISH_EVERY = 2.0
CALIBRATE_SAMPLES = 20


def env(name, default):
    return os.environ.get(name, str(default))


def need(module):
    try:
        return importlib.import_module(module)
    except ImportError:
        sys.exit(
            f"Hardware library '{module}' is missing. On the Pi run: "
            "sudo apt install python3-opencv python3-picamera2 python3-gpiozero, "
            "and create the venv with --system-site-packages."
        )


def read_accel(bus):
    """Read the MPU6050 acceleration as (ax, ay, az) in g."""
    bus.write_byte_data(MPU_ADDR, 0x6B, 0)  # PWR_MGMT_1 = 0 wakes the chip
    raw = bus.read_i2c_block_data(MPU_ADDR, 0x3B, 6)  # ACCEL_XOUT_H .. ACCEL_ZOUT_L
    ax, ay, az = struct.unpack(">hhh", bytes(raw))  # big-endian signed 16-bit
    return ax / 16384, ay / 16384, az / 16384  # 16384 LSB per g at +-2 g


def calibrate(bus):
    print("Calibrating MPU6050: keep the box still for 2 seconds...", flush=True)
    samples = []
    for _ in range(CALIBRATE_SAMPLES):
        samples.append(read_accel(bus))
        time.sleep(2 / CALIBRATE_SAMPLES)
    baseline = tuple(sum(axis) / len(samples) for axis in zip(*samples))
    print("Calibrated. Resting gravity vector: (%.2f, %.2f, %.2f) g" % baseline, flush=True)
    return baseline


def open_camera(spec):
    """Return a function that takes one photo and returns JPEG bytes."""
    if spec == "picamera2":
        picamera2 = need("picamera2")
        try:
            cam = picamera2.Picamera2()
            cam.configure(cam.create_still_configuration(main={"size": (1280, 960)}))
            cam.start()
        except Exception as e:
            sys.exit(f"Pi camera not available ({e}). Check the ribbon cable: rpicam-hello --list-cameras")
        time.sleep(1)  # auto exposure needs a moment before the first photo

        def capture():
            buf = io.BytesIO()
            cam.capture_file(buf, format="jpeg")
            return buf.getvalue()

        return capture

    cv2 = need("cv2")
    cap = cv2.VideoCapture(int(spec) if spec.isdigit() else spec)
    if not cap.isOpened():
        sys.exit(f"Cannot open camera '{spec}'. Check `ls /dev/video*` or the stream URL.")

    def capture():
        for _ in range(5):  # drop buffered frames, they are older than the slot trigger
            cap.read()
        ok, frame = cap.read()
        if not ok:
            raise RuntimeError("camera returned no frame")
        return cv2.imencode(".jpg", frame)[1].tobytes()

    return capture


def open_imu():
    smbus2 = need("smbus2")
    try:
        return smbus2.SMBus(1)
    except OSError as e:
        sys.exit(f"I2C bus 1 not available ({e}). Run: sudo raspi-config nonint do_i2c 0, then reboot.")


def open_switches():
    gpiozero = need("gpiozero")
    lid_pin, slot_pin = int(env("LID_PIN", 17)), int(env("SLOT_PIN", 27))
    lid_invert, slot_invert = env("LID_INVERT", 0) == "1", env("SLOT_INVERT", 0) == "1"
    try:
        # pull_up=None: both modules drive the line themselves. KY-025 is active (magnet near,
        # lid closed) when HIGH; KY-032 is active (obstacle) when LOW.
        lid = gpiozero.DigitalInputDevice(lid_pin, pull_up=None, active_state=not lid_invert)
        slot = gpiozero.DigitalInputDevice(slot_pin, pull_up=None, active_state=slot_invert)
    except Exception as e:
        sys.exit(f"GPIO not available ({e}). This must run on the Raspberry Pi.")
    return lid, slot


def run_check(camera_spec):
    capture = open_camera(camera_spec)
    with open("check.jpg", "wb") as f:
        f.write(capture())
    print("Saved check.jpg. Open it and check the label would be readable.", flush=True)
    bus = open_imu()
    lid, slot = open_switches()
    baseline = calibrate(bus)
    while True:
        tilt = tilt_deg(read_accel(bus), baseline)
        print(
            f"lid={'closed' if lid.is_active else 'open'} slot={int(slot.is_active)} tilt={tilt:.1f}",
            flush=True,
        )
        time.sleep(0.5)


def run_gateway(camera_spec, cfg):
    import paho.mqtt.client as mqtt

    host = env("MQTT_HOST", "localhost")
    capture = open_camera(camera_spec)
    bus = open_imu()
    lid, slot = open_switches()
    baseline = calibrate(bus)

    inbox = queue.Queue()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = lambda c, u, f, rc, p: c.subscribe(
        [("parcelbox/vision/result", 1), ("parcelbox/node/fill", 0)]
    )
    client.on_message = lambda c, u, msg: inbox.put((msg.topic, msg.payload))
    try:
        client.connect(host, 1883, keepalive=30)
    except OSError as e:
        sys.exit(
            f"mqtt failed: cannot reach broker at {host}:1883 ({e}). "
            "Check MQTT_HOST, that both machines are on the same network, and the firewall."
        )
    client.loop_start()
    print(f"Gateway running, broker {host}. Ctrl+C to stop.", flush=True)

    def publish_json(topic, payload):
        client.publish(topic, json.dumps(payload))

    last_sent = {}

    def publish_state(topic, key, payload, now):
        """Publish when the state changed, and at least every PUBLISH_EVERY seconds."""
        prev = last_sent.get(topic)
        if prev is None or prev[0] != key or now - prev[1] >= PUBLISH_EVERY:
            publish_json(topic, payload)
            last_sent[topic] = (key, now)

    def execute(actions):
        for action in actions:
            if isinstance(action, Capture):
                try:
                    jpeg = capture()
                except Exception as e:
                    print(f"capture failed: {e}", flush=True)
                    continue
                client.publish("parcelbox/gw/snapshot", jpeg, qos=1)
                print(f"snapshot sent ({len(jpeg) // 1024} KB), waiting for vision...", flush=True)
            elif isinstance(action, Command):
                client.publish("parcelbox/cmd/lock", action.name, qos=1)
                print(f"command: {action.name}", flush=True)
            elif isinstance(action, Event):
                publish_json("parcelbox/gw/event", {"event": action.name})
                print(f"EVENT {action.name}", flush=True)

    def parse(topic, payload):
        try:
            data = json.loads(payload)
            if topic == "parcelbox/vision/result":
                return Vision(bool(data["match"]))
            return Fill(float(data["fill_pct"]))
        except (ValueError, KeyError, TypeError) as e:
            print(f"ignored bad message on {topic}: {e}", flush=True)

    machine = Machine()
    try:
        while True:
            now = time.monotonic()
            events = []
            while not inbox.empty():
                event = parse(*inbox.get())
                if event:
                    events.append(event)

            try:
                accel = read_accel(bus)
            except OSError as e:
                print(f"imu read failed: {e}", flush=True)
                accel = baseline  # a loose wire must not look like theft, and must not stop lid/slot
            alarm = is_alarm(accel, baseline, cfg)
            lid_open, present = not lid.is_active, slot.is_active
            publish_state("parcelbox/gw/lid", lid_open, {"open": int(lid_open)}, now)
            publish_state("parcelbox/gw/slot", present, {"present": int(present)}, now)
            publish_state(
                "parcelbox/gw/motion",
                alarm,
                {
                    "ax": round(accel[0], 3), "ay": round(accel[1], 3), "az": round(accel[2], 3),
                    "tilt_deg": round(tilt_deg(accel, baseline), 1), "alarm": int(alarm),
                },
                now,
            )

            events += [Slot(present), Lid(lid_open), Motion(alarm), Tick()]
            for event in events:
                machine, actions = step(machine, event, now, cfg)
                execute(actions)
            time.sleep(LOOP_SECONDS)
    except KeyboardInterrupt:
        print("Stopping.", flush=True)
    finally:
        client.loop_stop()
        client.disconnect()


def main():
    parser = argparse.ArgumentParser(description="Smart Parcel Box gateway")
    parser.add_argument("--check", action="store_true", help="test sensors and camera, no MQTT")
    args = parser.parse_args()
    cfg = Config(
        full_pct=float(env("FULL_PCT", 85)),
        relock_seconds=float(env("RELOCK_SECONDS", 30)),
        vision_timeout=float(env("VISION_TIMEOUT", 20)),
        tilt_alarm_deg=float(env("TILT_ALARM_DEG", 15)),
        accel_alarm_g=float(env("ACCEL_ALARM_G", 0.35)),
    )
    camera = env("CAMERA", "picamera2")
    try:
        run_check(camera) if args.check else run_gateway(camera, cfg)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

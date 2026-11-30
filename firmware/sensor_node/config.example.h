#pragma once

// Hotspot name. The ESP32 only joins 2.4 GHz networks.
#define WIFI_SSID "your-hotspot"
// Hotspot password.
#define WIFI_PASS "your-password"
// IP address of the laptop that runs Mosquitto, as a string.
#define LAPTOP_IP "192.168.1.50"
// Distance in cm from the ultrasonic sensor to the empty box floor.
#define BOX_DEPTH_CM 30.0f
// Servo angle that locks the lid. Swap with UNLOCK_ANGLE if your latch works backwards.
#define LOCK_ANGLE 90
// Servo angle that unlocks the lid.
#define UNLOCK_ANGLE 0
// 0 or 1. Set 1 if pinching the KY-013 makes the temperature go down.
#define KY013_FLIP 0
// 0 = measure the KY-018 "lid closed" light level at boot (keep the box closed, like
// the MPU6050 keep-still step). Or set the ADC count of your closed box (0..4095).
#define LID_ADC_BASELINE 0
// How far the KY-018 reading must move from the baseline before the lid counts as
// open; it counts as closed again at half of this. Raise it if a bright room causes
// false "lid open", lower it if opening the lid is not detected.
#define LID_ADC_DELTA 600

/**
 * LogFire on a board without WiFi (for example Arduino Uno)
 *
 * On boards other than ESP32/ESP8266 the library is built without network
 * code: the calls stay the same and log() prints to Serial only. The same
 * sketch sends to the hub when it is built for an ESP board with WiFi.
 *
 * Setup:
 *   1. Copy the LogFire/ folder into your Arduino libraries directory
 *   2. Upload and open Serial Monitor at 115200 baud
 */

#include <LogFire.h>

unsigned long lastLog = 0;

void setup() {
    Serial.begin(115200);
    LogFire.begin("SerialLog", "10.0.0.XX");  // host is not used without WiFi
    LogFire.log("Device booted", 1);          // prints "[INFO] Device booted"
}

void loop() {
    if (millis() - lastLog >= 5000) {
        lastLog = millis();
        LogFire.log("A0 = " + String(analogRead(A0)));
    }
}

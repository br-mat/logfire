/**
 * LogFireUDP Arduino IDE Example
 *
 * Connects to WiFi and sends a log message every 5 seconds via UDP.
 *
 * Setup:
 *   1. Copy the LogFire/ folder into your Arduino libraries directory:
 *      Windows: Documents/Arduino/libraries/
 *      Linux/Mac: ~/Arduino/libraries/
 *   2. Select your board in Tools > Board (ESP32 or ESP8266)
 *   3. Edit WIFI_SSID, WIFI_PASS, and LOGFIRE_HOST below
 *   4. Upload and open Serial Monitor at 115200 baud
 */

#ifdef ESP32
  #include <WiFi.h>
#elif defined(ESP8266)
  #include <ESP8266WiFi.h>
#endif

#include <LogFireUDP.h>

const char* WIFI_SSID = "YOUR_SSID";
const char* WIFI_PASS = "YOUR_PASSWORD";
const char* LOGFIRE_HOST = "10.0.0.XX";
const uint16_t LOGFIRE_PORT = 1880;

unsigned long lastLog = 0;
int counter = 0;

void setup() {
    Serial.begin(115200);

    WiFi.begin(WIFI_SSID, WIFI_PASS);
    Serial.print("Connecting to WiFi");
    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.println(" connected!");

    LogFireUDP.begin("ArduinoLog", LOGFIRE_HOST, LOGFIRE_PORT);
    // LogFireUDP.localOnly(true);   // Serial only, no network
    LogFireUDP.log("Device booted");
}

void loop() {
    if (millis() - lastLog >= 5000) {
        lastLog = millis();
        counter++;
        uint8_t lvl = counter % 5;  // cycle through 0-4
        LogFireUDP.log("Heartbeat #" + String(counter), lvl);
    }
}

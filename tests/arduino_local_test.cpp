// Built without -DESP32/-DESP8266, like a board without the ESP WiFi stack:
// LogFire and LogFireUDP must compile without network headers and only print.
#include "LogFire.h"
#include "LogFireUDP.h"
#include <iostream>
#include <string>

static int failed = 0;

static void expect(const std::string& actual, const char* expected, const char* name) {
    if (actual == expected) {
        std::cout << "PASS " << name << '\n';
    } else {
        std::cerr << "FAIL " << name << "\n  expected: " << expected << "\n  actual:   " << actual << '\n';
        failed++;
    }
}

int main() {
    LogFireClass client;
    client.begin("pump", "192.168.1.100");
    client.log("started");
    client.log("connected", 1);
    client.log(String("RTC unavailable"), 2);
    client.log("unknown level", 9);
    expect(Serial.text, "started\r\n[INFO] connected\r\n[WARN] RTC unavailable\r\nunknown level\r\n",
           "LogFire prints the same Serial format as on ESP boards");

    Print other;
    client.setOutput(other);
    client.log("on another port", 3);
    expect(other.text, "[ERROR] on another port\r\n", "setOutput() redirects the output");

    client.mirrorSerial(false);
    client.log("silent");
    expect(other.text, "[ERROR] on another port\r\n", "mirrorSerial(false) prints nothing");

    Serial.text.clear();
    LogFireUDPClass udp;
    udp.begin("pump", "192.168.1.100");
    udp.log("udp message", 4);
    expect(Serial.text, "[CRITICAL] udp message\r\n", "LogFireUDP prints the same format");

    std::cout << (failed ? "Local-only build checks failed\n" : "Local-only build checks passed\n");
    return failed ? 1 : 0;
}

#ifndef LOGFIRE_UDP_H
#define LOGFIRE_UDP_H

#include <Arduino.h>

// Same rule as LogFire.h: without the ESP32/ESP8266 WiFi stack the class is
// built without network code and log() only prints.
#if defined(ESP32) || defined(ESP8266)
  #define LOGFIRE_NETWORK
#endif

#ifdef ESP32
  #include <WiFi.h>
  #include <WiFiUdp.h>
#elif defined(ESP8266)
  #include <ESP8266WiFi.h>
  #include <WiFiUdp.h>
#endif

class LogFireUDPClass {
public:
    void begin(const char* deviceName, const char* host, uint16_t port = 1880);
    void log(const char* message, uint8_t level = 0);
    void log(const String& message, uint8_t level = 0);
    void mirrorSerial(bool enable);
    void localOnly(bool enable);
    void setOutput(Print& output);

private:
    String _deviceName;
    String _host;
    uint16_t _port = 1880;
    bool _mirrorSerial = true;
    bool _localOnly = false;
    Print* _output = &Serial;

    #ifdef LOGFIRE_NETWORK
    WiFiUDP _udp;
    #endif
};

extern LogFireUDPClass LogFireUDP;

#endif

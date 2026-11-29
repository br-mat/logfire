# LogFire

A small debug logging setup I put together for WiFi microcontroller projects. When the device is wireless or across the room, `log()` sends the message over HTTP to a Node-RED hub — you can watch it live in the browser. Serial output is mirrored by default so the existing workflow stays intact. Libraries for Arduino (network logging on ESP8266/ESP32, Serial only on other boards), MicroPython (Pico W) and Python's `logging` module (for example on a Raspberry Pi). Without a hub, the same `log()` calls print locally or do nothing; see [Switching LogFire off](#switching-logfire-off).

![LogFire browser UI](logfire.jpg)

---

## How it works

```text
[Your Device]  →  HTTP POST or UDP plain text  →  [Node-RED Hub]  →  WebSocket  →  [Browser UI]
```

The library formats each message automatically before sending:

```text
DEVICENAME: your message here
DEVICENAME(-2): something to warn about
```

The device name and log level are added by the library — you only pass the message string and an optional level integer to `log()`.

| Level | Name | Color |
| --- | --- | --- |
| 0 | *(plain)* | white |
| 1 | INFO | green |
| 2 | WARN | yellow |
| 3 | ERROR | red |
| 4 | CRITICAL | purple |

Node-RED receives it, parses the device name and level, timestamps it, and stores it in memory. Logs can be observed live at `http://<node-red-host>:1880/logfire`. Per-device logs are capped at 3 MB — oldest entries are evicted as soon as the limit is reached. Messages may span several lines (for example stack traces). The browser UI shows a live tab per device with a filter dropdown.
To keep large histories responsive, each browser tab renders the latest 2,000
retained entries while preserving the complete retained count.
Device count is not capped: the 3 MB limit applies to each device's retained
logs, not to total hub memory.

---

## Transport status

| Transport | Node-RED hub | Bundled clients | Status |
| --- | --- | --- | --- |
| HTTP over TCP | Yes, `POST /log` | `LogFire` (Arduino), `logfire.py` (MicroPython), `logfire_logging.py` (Python `logging`) | Supported |
| UDP | Yes, input on UDP port 1880 | `LogFireUDP` (Arduino), `logfire_udp.py` (MicroPython) | Experimental |

Both transports use the same message format, parser and storage path. UDP sends
without waiting for a hub response; packets can be lost, duplicated or reordered.
DNS lookup and socket operations can still take time. HTTP waits for the hub's
response. If a send fails on a reused connection, the HTTP clients reconnect
and send the message once more (a duplicate is possible); beyond
that, neither client queues failed messages, so neither transport guarantees
delivery. Compilation and desktop tests do not establish delivery on physical
ESP32, ESP8266 or Pico boards. Client network behavior still needs hardware
validation; UDP remains experimental.

---

## Quick start

> For a step-by-step guide see [HOWTO.md](HOWTO.md).

### Try it without hardware

You need a running Node-RED. Without one, start it in Docker as described in
[HOWTO.md → Docker port mapping](HOWTO.md#docker-port-mapping).

1. In Node-RED, open the menu → **Import**, select
   [`nodered/flow.json`](nodered/flow.json) and click **Deploy**.
2. Open `http://<node-red-host>:1880/logfire`. Two seconds after the deploy, a
   `TestDevice` tab shows `Hello World!`.
3. Send your own message from any computer on the network:

   ```sh
   curl -H "Content-Type: text/plain" --data-binary "my-laptop(-2): hello from curl" http://<node-red-host>:1880/log
   ```

   The hub answers `OK` and a `my-laptop` tab shows the message as WARN. In
   Windows PowerShell, type `curl.exe` instead of `curl`.

### 1. Hub (Node-RED)

Import `nodered/flow.json` into Node-RED. The flow serves the UI at
`GET /logfire`. The checked-in `flow.json` is ready to import; run
`python nodered/build.py` only after changing `nodered/logfireUI.html` or
`nodered/functions/*.js`.

The hub periodically saves logs to `/data/logfire_logs.json`. Keep `/data` on a
persistent volume to retain saved logs when recreating the container. An
unexpected stop can lose changes since the last successful save; an HTTP
response does not confirm a disk write. See [HOWTO.md](HOWTO.md) for setup and
delivery limitations.

### 2. Arduino

Copy `arduino/LogFire/` into your project's `lib/` directory. On ESP32 and
ESP8266, `log()` sends to the hub and prints to Serial. On other boards the
library is built without network code and the same calls print to Serial only.

```cpp
#include <LogFire.h>

LogFire.begin("MyDevice", "192.168.1.100", 1880);

LogFire.log("Device booted");              // level 0 (plain)
LogFire.log("Sensor timeout", 2);          // level 2 (WARN)
// LogFire.mirrorSerial(false);            // disable Serial echo (on by default)
// LogFire.localOnly(true);                // Serial only, no network
// LogFire.setOutput(Serial1);             // print to another port
```

**UDP** — fire and forget, without waiting for a hub response:

```cpp
#include <LogFireUDP.h>

LogFireUDP.begin("MyDevice", "192.168.1.100", 1880);

LogFireUDP.log("Device booted");
LogFireUDP.log("Sensor timeout", 2);
// LogFireUDP.mirrorSerial(false);
// LogFireUDP.localOnly(true);
```

See [`arduino/LogFire/examples/`](arduino/LogFire/examples/) for full examples
(TCP, UDP, and `serialOnly/` for boards without WiFi).

### 3. MicroPython (Pico W / Pico W2)

Copy `micropython/logfire.py` to your Pico W:

```python
import logfire

logfire.init("MyPico", "192.168.1.100", 1880)
# logfire.init("MyPico", "192.168.1.100", 1880, local_only=True)   # print only, no network

logfire.log("Device booted")               # level 0 (plain)
logfire.log("Sensor timeout", 2)           # level 2 (WARN)
```

On firmware without networking (for example a Pico without W), the module
loads and `log()` only prints.

**UDP** — copy `micropython/logfire_udp.py` to your Pico W:

```python
import logfire_udp

logfire_udp.init("MyPico", "192.168.1.100", 1880)

logfire_udp.log("Device booted")
logfire_udp.log("Sensor timeout", 2)
# logfire_udp.mirror_serial(False)
# logfire_udp.local_only(True)
```

See [`micropython/example/main.py`](micropython/example/main.py) (TCP),
[`micropython/example/main_udp.py`](micropython/example/main_udp.py) (UDP) and
[`micropython/example/main_local.py`](micropython/example/main_local.py) (no WiFi,
print only) for full examples.

### 4. Python on a Raspberry Pi

Programs on regular Python use the standard `logging` module. Copy
`micropython/logfire.py` and `micropython/logfire_logging.py` next to your
program; `attach()` adds the hub as one more logging output:

```python
import logging
import os
import logfire_logging

logging.basicConfig(level=logging.INFO)            # console output as usual

if os.environ.get("LOGFIRE_HOST"):                  # send to the hub only when configured
    logfire_logging.attach("raspi-cam", os.environ["LOGFIRE_HOST"])

logging.getLogger(__name__).warning("Temperature high")
```

Levels map as DEBUG → 0, INFO → 1, WARNING → 2, ERROR → 3, CRITICAL → 4.
Sending runs in a background thread, so the program does not wait for the hub.
At most 1000 messages wait to be sent; while the queue is full, new messages are
dropped. After a failed send, messages are dropped for 30 seconds. Calling
`attach()` again replaces the previous setup.

### 5. Other senders

The hub accepts plain text over HTTP, so a shell script needs no library:

```sh
curl -s -m 1 -H "Content-Type: text/plain" --data-binary "backup(-3): disk full" \
  http://192.168.1.100:1880/log || true
```

`-m 1` limits the wait to one second and `|| true` keeps the script running when
the hub is down. The `Content-Type: text/plain` header is required: without it,
curl sends a form-encoded body, which the hub rejects.

---

## Switching LogFire off

The `log()` calls can stay in the code. The mode is set once at startup:

| Mode | Arduino | MicroPython | Python `logging` |
| --- | --- | --- | --- |
| Hub + local output (default) | `LogFire.begin("pump", host);` | `logfire.init("pump", host)` | `logfire_logging.attach("pump", host)` |
| Local output only | add `LogFire.localOnly(true);` (automatic on boards other than ESP32/ESP8266) | `init(..., local_only=True)` | do not call `attach()` |
| No output | add `localOnly(true);` and `mirrorSerial(false);` | `init(..., local_only=True, mirror_serial=False)` | `logging` level settings |

`LogFire.localOnly()`, `logfire.local_only()` and `logfire.mirror_serial()` also
change the mode while the program runs. Options left out of `init()` keep their
current value. The UDP clients work the same way.

---

## Network scope and security

LogFire is intended for a private, trusted local network. Its HTTP, WebSocket,
and UDP interfaces have no authentication or encryption. Do not expose Node-RED
port `1880` to the public internet, configure router port forwarding for it, or
place it on an untrusted network.

When Node-RED runs in Docker, bind published ports to the host's LAN address and
restrict access to the local subnet with the host firewall. UDP packets can be
forged, lost, duplicated, or reordered, so UDP remains appropriate only for
best-effort debug logs.

---

## Requirements

- **Hub:** Node-RED (any machine on your local network; tested with 5.0.10)
- **Flow build:** Python 3 to run `nodered/build.py` before importing the flow
- **Arduino:** ESP8266 or ESP32 with WiFi connected for network logging; other
  boards print to Serial only
- **MicroPython:** Raspberry Pi Pico W or Pico W2 for network logging
- **Python:** Python 3 for `logfire_logging.py`

Development and test dependencies are listed in [`tests/README.md`](tests/README.md).

---

## License

MIT

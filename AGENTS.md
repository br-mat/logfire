# Notes for coding agents

Read `README.md`, `HOWTO.md` and `DESIGN.md` before changing client code.
`project_outlines.md`, if present locally, is the original spec and is out of
date (it predates retries, log levels, UDP and local-only mode). Follow the
current code and docs instead.

## Client design

- One client per platform and transport: `LogFire` and `LogFireUDP` (Arduino),
  `logfire.py` and `logfire_udp.py` (MicroPython and regular Python),
  `logfire_logging.py` (Python `logging`). Add a variant as a mode of the
  existing client, not as a new class or library.
- Local-only and silent operation are modes:
  - Arduino: `localOnly(true)`, `mirrorSerial(false)`. Boards without
    `ESP32`/`ESP8266` are built without network code automatically. Do not add
    build flags that change the class layout; a `#define` in a sketch does not
    reach the library's `.cpp`.
  - Python: `init(..., local_only=True, mirror_serial=False)` or the
    `local_only()` / `mirror_serial()` functions. Options left out of `init()`
    keep their current value.
- Existing calls must keep their behaviour. New options default to the old
  behaviour.
- Serial format: `[LEVEL] message`, level 0 without a prefix. Do not change it.
- Wire format: `DEVICE: message` or `DEVICE(-N): message`, N = 1–4.
- `log()` must not raise into the caller or wait longer than the documented
  timeouts.
- Keep code small and readable. Comment the reason for non-obvious decisions.

## Checks

- `python micropython/test_logfire.py`
- `python tests/arduino_retry_test.py` (needs a C++17 host compiler)
- `pio ci --board uno --lib arduino/LogFire arduino/LogFire/examples/serialOnly/serialOnly.ino`
- Hub and UI tests: see `tests/README.md`

## Docs

- Factual and direct, no marketing tone.
- Update `README.md`, `HOWTO.md`, `DESIGN.md` and `tests/README.md` with every
  behaviour change.
- Use placeholder addresses (`10.0.0.XX`, `192.168.1.100`), never a real hub
  address.

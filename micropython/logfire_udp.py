"""
LogFire UDP — lightweight debug logging for MicroPython over UDP.
Works on Raspberry Pi Pico W and Pico W2, and on regular Python.
On firmware without networking (e.g. Pico without W) log() only prints.

Usage:
    import logfire_udp
    logfire_udp.init("MyPico", "10.0.0.XX")
    logfire_udp.log("Device booted")
    logfire_udp.log("Low battery", 2)   # 0=plain 1=INFO 2=WARN 3=ERROR 4=CRITICAL

    logfire_udp.init("MyPico", "10.0.0.XX", local_only=True)   # print only, no network
    logfire_udp.init("MyPico", "10.0.0.XX", local_only=True,
                     mirror_serial=False)                       # no output at all

    logfire_udp.mirror_serial(False)    # change the same settings while running
    logfire_udp.local_only(True)
"""

try:
    import socket
except ImportError:  # firmware without networking: log() only prints
    socket = None

_LEVEL_NAMES = {1: "INFO", 2: "WARN", 3: "ERROR", 4: "CRITICAL"}

_device_name = None
_host = None
_port = None
_mirror = True
_local_only = False
_sock = None


def init(device_name, host, port=1880, local_only=None, mirror_serial=None):
    # Options left at None keep their current value, so code that calls
    # local_only() or mirror_serial() before init() behaves as before.
    global _device_name, _host, _port, _sock, _local_only, _mirror
    if _sock is not None:
        try:
            _sock.close()
        except OSError:
            pass
        _sock = None
    _device_name = device_name
    _host = host
    _port = port
    if local_only is not None:
        _local_only = local_only
    if mirror_serial is not None:
        _mirror = mirror_serial
    # The socket is created on the first send, so local-only use never needs one.


def mirror_serial(enable):
    global _mirror
    _mirror = enable


def local_only(enable):
    global _local_only
    _local_only = enable


def log(message, level=0):
    global _sock
    if _mirror:
        if level > 0 and level in _LEVEL_NAMES:
            print("[{}] {}".format(_LEVEL_NAMES[level], message))
        else:
            print(message)

    if _local_only or _host is None or socket is None:
        return

    if level > 0:
        payload = "{}(-{}): {}".format(_device_name, level, message)
    else:
        payload = "{}: {}".format(_device_name, message)

    try:
        if _sock is None:
            _sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        addr = socket.getaddrinfo(_host, _port)[0][-1]
        _sock.sendto(payload.encode(), addr)
    except OSError:
        pass

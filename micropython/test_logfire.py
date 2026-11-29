"""
LogFire test script — development use only.

Verifies logfire.py (TCP) and logfire_udp.py (UDP) on standard CPython (no Pico needed).
Not intended for deployment — the example/ folder contains the usage reference.

TCP Tests:
  1.  local_only skips DNS and socket creation (mock proof)
  2.  local_only stdout format (captured and verified)
  3.  mirror_serial=False produces no output (captured and verified)
  4.  local_only=False restores normal network path (mock proof)
  5.  local_only(True) disconnects existing socket (state check)
  5a. full HTTP response consumed, connection reused (scripted socket)
  5b. connection closed by the hub -> reconnect and resend once
  5c. failure on a fresh connection is not retried (hub down)
  5d. idle > 4 s -> reconnect before sending (hub keep-alive is 5 s)
  5e. "Connection: close" response -> socket not reused

UDP Tests:
  6.  local_only skips sendto (proved by mock socket)
  7.  local_only stdout format (captured and verified)
  8.  mirror_serial=False produces no output (captured and verified)
  9.  local_only(False) clears flag (state check)
  10. socket created on the first send, not at init() or in local-only mode
       Reinitialization closes the previous socket; loopback verifies all levels.

Option and handler tests:
  13. init(local_only=..., mirror_serial=...) for TCP and UDP; options left out keep their value
  14. log() returns True only when the hub answered (TCP)
  15. firmware without a socket module: both modules load and only print
  16. logfire_logging: level mapping, wire format, pause after failure, attach() thread,
      repeated attach() replaces the setup, full queue drops records silently

Live Tests (--live only, requires hub at LOGFIRE_HOST:LOGFIRE_PORT):
  11. TCP: sends 4 levels to pylog-tcp, verifies all arrived on hub via /logs
  12. UDP: same to pylog-udp (requires the selected UDP port to be reachable)

Usage:
  python test_logfire.py           # runs unit tests only
  python test_logfire.py --live --host 192.168.1.10 --port 1880
"""

LOGFIRE_HOST = "10.0.0.XX"   # override with --host for live tests
LOGFIRE_PORT = 1880

import argparse
import sys
import io
import time
import urllib.request
import json
import socket
from unittest.mock import patch

parser = argparse.ArgumentParser(description="Run LogFire client unit tests and optional live delivery checks.")
parser.add_argument("--live", action="store_true", help="also send TCP and UDP messages to a running hub")
parser.add_argument("--host", default=LOGFIRE_HOST, help="hub hostname or IP for live tests")
parser.add_argument("--port", type=int, default=LOGFIRE_PORT, help="hub HTTP and UDP port (default: 1880)")
args = parser.parse_args()
if not 1 <= args.port <= 65535:
    parser.error("--port must be between 1 and 65535")
LOGFIRE_HOST = args.host
LOGFIRE_PORT = args.port

# ── Helpers ───────────────────────────────────────────────────────────────────

def fresh():
    """Reset TCP module state between tests."""
    if "logfire" in sys.modules:
        sys.modules["logfire"]._disconnect()
        del sys.modules["logfire"]
    import logfire
    return logfire

def fresh_udp():
    """Reset UDP module state between tests."""
    if "logfire_udp" in sys.modules:
        sock = sys.modules["logfire_udp"]._sock
        if sock is not None:
            sock.close()
        del sys.modules["logfire_udp"]
    import logfire_udp
    return logfire_udp

OK_RESPONSE = (
    b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\n"
    b"Content-Length: 2\r\nConnection: keep-alive\r\nKeep-Alive: timeout=5\r\n\r\nOK"
)


class FakeTcp:
    """Scripted TCP socket: each send consumes one scripted reply.

    A reply is bytes (delivered in small chunks), b"" (hub closed the
    connection: recv returns EOF) or an OSError instance (raised on send).
    """
    created = []

    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []
        self.inbox = b""
        self.closed = False
        FakeTcp.created.append(self)

    def settimeout(self, value):
        pass

    def connect(self, addr):
        pass

    def sendall(self, data):
        reply = self.replies.pop(0) if self.replies else b""
        if isinstance(reply, OSError):
            raise reply
        self.sent.append(data)
        self.inbox += reply

    def recv(self, size):
        size = min(size, 7)            # deliver in small chunks
        data, self.inbox = self.inbox[:size], self.inbox[size:]
        return data

    def close(self):
        self.closed = True


def fake_sockets(*scripts):
    """Patch socket creation so each new connection gets the next script."""
    scripts = list(scripts)
    FakeTcp.created = []
    addr = ("127.0.0.1", 1880)
    return (
        patch.object(socket, "getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 0, "", addr)]),
        patch.object(socket, "socket", side_effect=lambda *a, **k: FakeTcp(scripts.pop(0))),
    )


def capture(fn):
    """Run fn() with stdout redirected, return what was printed."""
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        fn()
    finally:
        sys.stdout = old
    return buf.getvalue()

results = []

def check(name, ok):
    tag = "PASS" if ok else "FAIL"
    print(f"  [{tag}] {name}")
    results.append((name, ok))

def fetch_device_logs(device):
    """Fetch all log entries for a device from the hub. Returns list or None on error."""
    try:
        r = urllib.request.urlopen(
            f"http://{LOGFIRE_HOST}:{LOGFIRE_PORT}/logs",
            timeout=5
        )
        all_logs = json.loads(r.read().decode())
        return all_logs.get(device, [])
    except Exception as e:
        print(f"  [!] Could not fetch hub logs: {e}")
        return None

def verify_delivery(tag, device, expected_levels, wait=1.0):
    """
    Wait briefly, fetch /logs, then check that messages containing tag
    arrived at the expected levels. Returns list of (level, arrived) tuples.
    tag must be transport-specific (e.g. "tcp-1234567" vs "udp-1234567")
    so TCP and UDP messages don't cross-match on the same device.
    """
    time.sleep(wait)
    entries = fetch_device_logs(device)
    if entries is None:
        return [(lvl, False) for lvl in expected_levels]
    results_per_level = []
    for lvl in expected_levels:
        found = any(
            tag in e.get("message", "") and e.get("level") == lvl
            for e in entries
        )
        results_per_level.append((lvl, found))
    return results_per_level


# ── TCP Unit Tests ─────────────────────────────────────────────────────────────

# Test 1: local_only skips network (mock proof)
print("\nTest 1: local_only skips network entirely (TCP)")
lf = fresh()
lf.init("TestDevice", "127.0.0.1", 1880)
lf.local_only(True)
lf.mirror_serial(False)

with patch.object(socket, "getaddrinfo") as resolve, patch.object(socket, "socket") as create:
    for _ in range(10):
        lf.log("local only", 1)
    check("local_only skips DNS and socket creation", not resolve.called and not create.called)


# Test 2: local_only stdout format (TCP)
print("\nTest 2: local_only stdout format (TCP)")
lf = fresh()
lf.init("TestDevice", "127.0.0.1", 1880)
lf.local_only(True)

out = capture(lambda: (
    lf.log("plain message"),
    lf.log("info message", 1),
    lf.log("warn message", 2),
    lf.log("error message", 3),
    lf.log("critical message", 4),
))
check("plain message printed bare (no prefix)", "plain message" in out and "[" not in out.split("plain message")[0].split("\n")[-1])
check("[INFO] prefix on level 1",     "[INFO] info message" in out)
check("[WARN] prefix on level 2",     "[WARN] warn message" in out)
check("[ERROR] prefix on level 3",    "[ERROR] error message" in out)
check("[CRITICAL] prefix on level 4", "[CRITICAL] critical message" in out)


# Test 3: mirror_serial=False produces no output (TCP)
print("\nTest 3: mirror_serial=False produces no output (TCP)")
lf = fresh()
lf.init("TestDevice", "10.0.255.254", 1880)
lf.mirror_serial(False)
lf.local_only(True)

out = capture(lambda: lf.log("this must be silent"))
check("no output when mirror_serial=False", out == "")


# Test 4: local_only(False) restores network path (TCP)
print("\nTest 4: local_only(False) re-enables network path (TCP)")
lf = fresh()
lf.init("TestDevice", "10.0.255.254", 1880)
lf.local_only(True)
lf.mirror_serial(False)
lf.log("local only")

addr = ("127.0.0.1", 1880)
with patch.object(socket, "getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 0, "", addr)]), patch.object(socket, "socket") as create:
    create.return_value.recv.side_effect = [OK_RESPONSE]
    lf.local_only(False)
    lf.log("now tries network")
    sock = create.return_value
    check("network path reconnects after local_only(False)", sock.connect.call_args is not None and sock.connect.call_args.args == (addr,))
    check("restored network path sends the log", sock.sendall.called and b"now tries network" in sock.sendall.call_args.args[0])


# Test 5: local_only(True) disconnects existing socket (TCP)
print("\nTest 5: local_only(True) disconnects existing socket (TCP)")
lf = fresh()
lf.local_only(True)
lf.init("TestDevice", "10.0.255.254", 1880)
lf.mirror_serial(False)

import logfire as _lf_mod
_lf_mod._connected = True
_lf_mod._sock = None   # no real socket, but _connected flag is set

lf.local_only(True)    # must call _disconnect() and reset the flag
check("_connected reset to False after local_only(True)", not _lf_mod._connected)


# Test 5a: the full HTTP response is consumed (nothing left in the socket)
print("\nTest 5a: full HTTP response consumed (TCP)")
lf = fresh()
lf.mirror_serial(False)
lf.init("TestDevice", "127.0.0.1", 1880)
p1, p2 = fake_sockets([OK_RESPONSE, OK_RESPONSE, OK_RESPONSE])
with p1, p2:
    for i in range(3):
        lf.log("msg %d" % i)
    conn = FakeTcp.created[0]
    check("3 logs reuse one connection", len(FakeTcp.created) == 1 and len(conn.sent) == 3)
    check("no unread response bytes left in the socket", conn.inbox == b"")


# Test 5b: hub closed the reused connection -> reconnect and send once more
print("\nTest 5b: closed keep-alive connection is retried once (TCP)")
lf = fresh()
lf.mirror_serial(False)
lf.init("TestDevice", "127.0.0.1", 1880)
p1, p2 = fake_sockets([OK_RESPONSE, b""], [OK_RESPONSE])
with p1, p2:
    lf.log("first")
    lf.log("after hub closed the connection")
    second = FakeTcp.created[1] if len(FakeTcp.created) > 1 else None
    check("a new connection was opened", second is not None)
    check("the message was re-sent on the new connection",
          second is not None and any(b"after hub closed" in d for d in second.sent))
    check("client is connected afterwards", lf._connected)

p1, p2 = fake_sockets([OK_RESPONSE, OSError(104, "ECONNRESET")], [OK_RESPONSE])
with p1, p2:
    lf = fresh(); lf.mirror_serial(False); lf.init("TestDevice", "127.0.0.1", 1880)
    lf.log("first")
    lf.log("send raises on the stale connection")
    check("send error on a reused connection is retried once",
          len(FakeTcp.created) == 2 and any(b"send raises" in d for d in FakeTcp.created[1].sent))


# Test 5c: a fresh connection that fails is not retried (hub down)
print("\nTest 5c: failure on a fresh connection is not retried (TCP)")
lf = fresh()
lf.mirror_serial(False)
lf.init("TestDevice", "127.0.0.1", 1880)
p1, p2 = fake_sockets([OSError(113, "EHOSTUNREACH")], [OK_RESPONSE])
with p1, p2:
    lf.log("hub is down")
    check("only one connection attempt", len(FakeTcp.created) == 1)
    check("client is disconnected afterwards", not lf._connected)


# Test 5d: idle longer than the hub's keep-alive -> reconnect before sending
print("\nTest 5d: idle connection is replaced before sending (TCP)")
lf = fresh()
lf.mirror_serial(False)
lf.init("TestDevice", "127.0.0.1", 1880)
clock = [1000]
p1, p2 = fake_sockets([OK_RESPONSE], [OK_RESPONSE])
with p1, p2, patch.object(lf, "ticks_ms", side_effect=lambda: clock[0]):
    lf.log("before idle")
    clock[0] += 4500
    lf.log("after idle")
    check("new connection after > 4 s idle", len(FakeTcp.created) == 2 and FakeTcp.created[0].closed)
    check("message sent on the new connection", any(b"after idle" in d for d in FakeTcp.created[1].sent))


# Test 5e: Connection: close from the hub -> do not reuse the socket
print("\nTest 5e: 'Connection: close' response closes the socket (TCP)")
lf = fresh()
lf.mirror_serial(False)
lf.init("TestDevice", "127.0.0.1", 1880)
close_resp = OK_RESPONSE.replace(b"Connection: keep-alive", b"Connection: close")
p1, p2 = fake_sockets([close_resp], [OK_RESPONSE])
with p1, p2:
    lf.log("one")
    lf.log("two")
    check("second message uses a new connection", len(FakeTcp.created) == 2)


# ── UDP Unit Tests ─────────────────────────────────────────────────────────────

class MockSock:
    """Replaces _sock to detect whether sendto is called."""
    def __init__(self):
        self.called = False
    def sendto(self, data, addr):
        self.called = True
    def close(self):
        pass


# Test 6: local_only skips sendto (mock proof, UDP)
# UDP sendto() returns instantly even to unreachable hosts, so timing cannot
# prove the network path was skipped. A mock socket is used instead.
print("\nTest 6: local_only skips sendto entirely (UDP)")
lf = fresh_udp()
lf.init("TestDevice", "10.0.255.254", 1880)
lf.mirror_serial(False)

import logfire_udp as _lf_udp_mod
mock = MockSock()
_lf_udp_mod._sock = mock

lf.local_only(True)
lf.log("should not reach sendto", 1)
check("sendto not called when local_only=True", not mock.called)


# Test 7: local_only stdout format (UDP)
print("\nTest 7: local_only stdout format (UDP)")
lf = fresh_udp()
lf.init("TestDevice", "10.0.255.254", 1880)
lf.local_only(True)

out = capture(lambda: (
    lf.log("plain message"),
    lf.log("info message", 1),
    lf.log("warn message", 2),
    lf.log("error message", 3),
    lf.log("critical message", 4),
))
check("plain message printed bare (no prefix)", "plain message" in out and "[" not in out.split("plain message")[0].split("\n")[-1])
check("[INFO] prefix on level 1",     "[INFO] info message" in out)
check("[WARN] prefix on level 2",     "[WARN] warn message" in out)
check("[ERROR] prefix on level 3",    "[ERROR] error message" in out)
check("[CRITICAL] prefix on level 4", "[CRITICAL] critical message" in out)


# Test 8: mirror_serial=False produces no output (UDP)
print("\nTest 8: mirror_serial=False produces no output (UDP)")
lf = fresh_udp()
lf.init("TestDevice", "10.0.255.254", 1880)
lf.mirror_serial(False)
lf.local_only(True)

out = capture(lambda: lf.log("this must be silent"))
check("no output when mirror_serial=False", out == "")


# Test 9: local_only(False) clears flag (UDP)
print("\nTest 9: local_only(False) clears flag (UDP)")
lf = fresh_udp()
lf.init("TestDevice", "10.0.255.254", 1880)
lf.local_only(True)
lf.local_only(False)
import logfire_udp as _lf_udp_mod2
check("_local_only flag cleared", not _lf_udp_mod2._local_only)


# Test 10: socket created on the first send (UDP)
print("\nTest 10: socket created on the first send (UDP)")
lf = fresh_udp()
lf.init("TestDevice", "127.0.0.1", 9, mirror_serial=False)   # port 9: discard
check("no socket after init()", lf._sock is None)
lf.local_only(True)
lf.log("local")
check("no socket in local-only mode", lf._sock is None)
lf.local_only(False)
lf.log("first send")
check("socket created on the first send", lf._sock is not None)


print("\nUDP socket reinitialization")
old_sock = lf._sock
lf.init("NewDevice", "127.0.0.1", 9)
check("reinitialization closes the old socket", old_sock.fileno() == -1)
lf.log("after reinitialization")
check("the next send creates a usable replacement", lf._sock is not None and lf._sock.fileno() >= 0)


print("\nUDP loopback delivery")
lf = fresh_udp()
lf.mirror_serial(False)
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
    receiver.bind(("127.0.0.1", 0))
    receiver.settimeout(1)
    lf.init("Loopback", "127.0.0.1", receiver.getsockname()[1])
    for level in range(5):
        message = "temperature: 23\u00b0C"
        lf.log(message, level)
        prefix = "Loopback(-{})".format(level) if level else "Loopback"
        expected = "{}: {}".format(prefix, message).encode("utf-8")
        try:
            received = receiver.recvfrom(4096)[0]
        except socket.timeout:
            received = None
        check("UTF-8 datagram delivered at level {}".format(level), received == expected)
lf._sock.close()


# ── Option and handler tests ──────────────────────────────────────────────────

# Test 13: init() keyword arguments (TCP and UDP)
print("\nTest 13: init() keyword arguments (TCP and UDP)")
for name, load in (("TCP", fresh), ("UDP", fresh_udp)):
    lf = load()
    with patch.object(socket, "getaddrinfo") as resolve:
        out = capture(lambda: (lf.init("TestDevice", "127.0.0.1", local_only=True),
                               lf.log("offline", 2)))
    check(name + ": local_only=True prints and skips DNS", out == "[WARN] offline\n" and not resolve.called)
    out = capture(lambda: (lf.init("TestDevice", "127.0.0.1", local_only=True, mirror_serial=False),
                           lf.log("silent")))
    check(name + ": local_only=True, mirror_serial=False prints nothing", out == "")
    lf.init("TestDevice", "127.0.0.1")
    check(name + ": init() without options keeps earlier settings", lf._local_only and not lf._mirror)
    lf.init("TestDevice", "127.0.0.1", local_only=False, mirror_serial=True)
    check(name + ": init() options change earlier settings", not lf._local_only and lf._mirror)


# Test 14: log() return value (TCP)
print("\nTest 14: log() reports whether the hub answered (TCP)")
lf = fresh()
lf.init("TestDevice", "127.0.0.1", mirror_serial=False)
p1, p2 = fake_sockets([OK_RESPONSE], [OSError(113, "EHOSTUNREACH")])
with p1, p2:
    check("True after a hub response", lf.log("ok") is True)
    lf._disconnect()
    check("False when the hub is unreachable", lf.log("down") is False)
lf.local_only(True)
check("False in local-only mode", lf.log("local") is False)


# Test 15: firmware without networking has no socket module (e.g. Pico without W)
print("\nTest 15: firmware without a socket module (TCP and UDP)")
with patch.dict(sys.modules, {"socket": None}):   # makes "import socket" fail
    lf = fresh()
    lf_udp = fresh_udp()
check("TCP module loads without socket", lf.socket is None)
check("UDP module loads without socket", lf_udp.socket is None)
out = capture(lambda: (lf.init("TestDevice", "127.0.0.1"), lf.log("no network", 2),
                       lf_udp.init("TestDevice", "127.0.0.1"), lf_udp.log("no network", 3)))
check("both print and skip sending", out == "[WARN] no network\n[ERROR] no network\n")


# Test 16: logfire_logging (Python logging handler)
print("\nTest 16: logfire_logging handler")
import logging
import logfire_logging

check("levels map to 0-4",
      [logfire_logging._level(n) for n in (0, 10, 20, 30, 40, 50, 60)] == [0, 0, 1, 2, 3, 4, 4])

record = logging.LogRecord("test", logging.WARNING, __file__, 0, "Temperature %d", (41,), None)

lf = fresh()
logfire_logging.logfire = lf
lf.init("raspi", "127.0.0.1", mirror_serial=False)
sender = logfire_logging._SendHandler()
p1, p2 = fake_sockets([OK_RESPONSE])
with p1, p2:
    sender.handle(record)
    sent = FakeTcp.created[0].sent if FakeTcp.created else []
check("record sent as DEVICE(-N): message", len(sent) == 1 and sent[0].endswith(b"raspi(-2): Temperature 41"))

lf = fresh()
logfire_logging.logfire = lf
lf.init("raspi", "127.0.0.1", mirror_serial=False)
sender = logfire_logging._SendHandler()
p1, p2 = fake_sockets([OSError(113, "EHOSTUNREACH")], [OK_RESPONSE])
with p1, p2:
    sender.handle(record)
    sender.handle(record)
check("after a failed send, the next record is dropped without a connection attempt",
      len(FakeTcp.created) == 1)

lf = fresh()
logfire_logging.logfire = lf
root = logging.getLogger()
old_level, old_handlers = root.level, list(root.handlers)
root.setLevel(logging.DEBUG)
p1, p2 = fake_sockets([OK_RESPONSE])
with p1, p2:
    logfire_logging.attach("raspi", "127.0.0.1", level=logging.INFO)
    logging.getLogger("test").debug("below the handler level")
    logging.getLogger("test").error("sent from the background thread")
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and not (FakeTcp.created and FakeTcp.created[0].sent):
        time.sleep(0.01)
    sent = FakeTcp.created[0].sent if FakeTcp.created else []
    logfire_logging._detach()
check("attach() sends records at or above its level from a background thread",
      len(sent) == 1 and sent[0].endswith(b"raspi(-3): sent from the background thread"))
check("_detach() removes the handler", root.handlers == old_handlers)

lf = fresh()
logfire_logging.logfire = lf
p1, p2 = fake_sockets([OK_RESPONSE, OK_RESPONSE], [OK_RESPONSE])
with p1, p2:
    logfire_logging.attach("first", "127.0.0.1")
    logfire_logging.attach("second", "127.0.0.1")
    added = len(root.handlers) - len(old_handlers)
    logging.getLogger("test").warning("only once")
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and not any(c.sent for c in FakeTcp.created):
        time.sleep(0.01)
    time.sleep(0.2)                      # a duplicate from a second sender would arrive now
    sent = [d for c in FakeTcp.created for d in c.sent]
    logfire_logging._detach()
check("a second attach() replaces the first handler", added == 1)
check("the record is sent once, with the new device name",
      len(sent) == 1 and sent[0].endswith(b"second(-2): only once"))
root.setLevel(old_level)

import queue
full = queue.Queue(2)
dropper = logfire_logging._DropWhenFull(full)
old_stderr, sys.stderr = sys.stderr, io.StringIO()
try:
    for _ in range(5):
        dropper.handle(record)
    errors = sys.stderr.getvalue()
finally:
    sys.stderr = old_stderr
check("a full queue keeps its size and drops new records silently", full.qsize() == 2 and errors == "")


# ── Live Delivery Tests ────────────────────────────────────────────────────────

if not args.live:
    print("\nLive tests skipped (run with --live to enable)")
else:
    RUN_ID = str(int(time.time()))
    LEVELS = [0, 1, 2, 3]
    LEVEL_NAMES = {0: "plain", 1: "INFO", 2: "WARN", 3: "ERROR"}

    # TCP and UDP send to separate devices so they show as distinct tabs in the UI
    # and cannot cross-match during hub verification.
    TCP_DEVICE = "pylog-tcp"
    UDP_DEVICE = "pylog-udp"

    # ── Test 11: TCP live delivery ─────────────────────────────────────────────
    print(f"\nTest 11: TCP live delivery -> {TCP_DEVICE} (run {RUN_ID})")
    lf = fresh()
    lf.init(TCP_DEVICE, LOGFIRE_HOST, LOGFIRE_PORT)
    lf.mirror_serial(False)
    for lvl in LEVELS:
        lf.log(f"tcp-{RUN_ID} {LEVEL_NAMES[lvl]}", lvl)

    print("  Sent 4 messages, fetching hub in 1s...")
    delivered = verify_delivery(f"tcp-{RUN_ID}", TCP_DEVICE, LEVELS)
    for lvl, arrived in delivered:
        check(f"level {lvl} ({LEVEL_NAMES[lvl]}) arrived on hub", arrived)


    # ── Test 12: UDP live delivery ─────────────────────────────────────────────
    print(f"\nTest 12: UDP live delivery -> {UDP_DEVICE} (run {RUN_ID})")
    print(f"  Requires UDP port {LOGFIRE_PORT} to be reachable on the hub")
    lf = fresh_udp()
    lf.init(UDP_DEVICE, LOGFIRE_HOST, LOGFIRE_PORT)
    lf.mirror_serial(False)
    for lvl in LEVELS:
        lf.log(f"udp-{RUN_ID} {LEVEL_NAMES[lvl]}", lvl)

    print("  Sent 4 messages, fetching hub in 1s...")
    delivered = verify_delivery(f"udp-{RUN_ID}", UDP_DEVICE, LEVELS)
    for lvl, arrived in delivered:
        check(f"UDP level {lvl} ({LEVEL_NAMES[lvl]}) arrived on hub", arrived)


# ── Summary ────────────────────────────────────────────────────────────────────
print("\n" + "-" * 40)
passed = sum(1 for _, ok in results if ok)
total = len(results)
print(f"Results: {passed}/{total} passed")
if passed < total:
    print("Failed:")
    for name, ok in results:
        if not ok:
            print(f"  - {name}")
    sys.exit(1)
else:
    print("All tests passed.")

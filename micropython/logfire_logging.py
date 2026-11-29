"""
LogFire for Python's logging module (regular Python, e.g. on a Raspberry Pi).

Copy this file and logfire.py next to your program.

Usage:
    import logging
    import logfire_logging

    logging.basicConfig(level=logging.INFO)              # console output as usual
    logfire_logging.attach("raspi-cam", "10.0.0.XX")     # also send to the hub

    logging.getLogger(__name__).warning("Temperature high")

Without attach() the program logs as usual and LogFire does nothing. Calling
attach() again replaces the previous setup.

Levels: DEBUG -> 0 (plain), INFO -> 1, WARNING -> 2, ERROR -> 3, CRITICAL -> 4.

Sending runs in a background thread, so a slow or offline hub never blocks
the program. At most QUEUE_SIZE messages wait to be sent; newer ones are
dropped while the queue is full. After a failed send, messages are dropped for
PAUSE_S seconds instead of trying the hub for each one. Do not call
logfire.log() directly while attached: logfire.py is not thread-safe.

MicroPython has no standard logging module; use logfire.py directly there.
"""

import atexit
import logging
import logging.handlers
import queue
import time

import logfire

PAUSE_S = 30
QUEUE_SIZE = 1000

_handler = None
_listener = None


def _level(levelno):
    # DEBUG (10) -> 0, INFO (20) -> 1, ... CRITICAL (50) -> 4; custom levels round down.
    return min(max(levelno // 10 - 1, 0), 4)


class _SendHandler(logging.Handler):
    """Runs in the listener thread and sends one record with logfire.py."""

    def __init__(self):
        super().__init__()
        self._paused_until = 0

    def emit(self, record):
        if time.monotonic() < self._paused_until:
            return
        try:
            sent = logfire.log(self.format(record), _level(record.levelno))
        except Exception:
            # logfire.log() only catches network errors; never let anything
            # else stop the listener thread.
            self.handleError(record)
            sent = False
        if not sent:
            self._paused_until = time.monotonic() + PAUSE_S


class _DropWhenFull(logging.handlers.QueueHandler):
    """Queues records for the listener thread; drops them when the queue is full."""

    def enqueue(self, record):
        try:
            self.queue.put_nowait(record)
        except queue.Full:
            pass  # best effort: drop instead of growing memory or blocking the program


def attach(device_name, host, port=1880, level=logging.NOTSET):
    """Send records of the root logger to the hub. level filters what is sent."""
    global _handler, _listener
    _detach()  # one sender at a time: logfire.py has a single connection
    # logging prints already, so logfire.py only sends.
    logfire.init(device_name, host, port, local_only=False, mirror_serial=False)
    records = queue.Queue(QUEUE_SIZE)
    _listener = logging.handlers.QueueListener(records, _SendHandler())
    _listener.start()
    _handler = _DropWhenFull(records)
    _handler.setLevel(level)
    logging.getLogger().addHandler(_handler)


def _detach():
    """Remove the handler and send what is still queued."""
    global _handler, _listener
    if _handler is None:
        return
    logging.getLogger().removeHandler(_handler)
    _listener.stop()
    _handler = _listener = None


atexit.register(_detach)

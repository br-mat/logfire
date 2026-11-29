"""
LogFire without WiFi or hub: log() prints to the REPL only.

Runs on any Pico, also without W. To send to a hub instead, connect WiFi
first (see main.py) and remove local_only=True.
"""
import time
import logfire

logfire.init("PicoLog", "10.0.0.XX", local_only=True)
logfire.log("Device booted", 1)  # prints "[INFO] Device booted"

counter = 0
while True:
    time.sleep(5)
    counter += 1
    logfire.log("Heartbeat #" + str(counter), counter % 5)  # cycle through 0-4

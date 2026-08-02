"""Hard-reset the MagTag over the serial console.

Called by sync.sh after a verified copy. With auto-reload disabled in
boot.py, the board keeps running old code until it is reset, so this is
what actually starts the newly deployed version.

Exits 0 even when it cannot reach the board -- a failed reset is not a
failed deploy, the user can just press the reset button.
"""

import glob
import sys
import time

try:
    import serial
except ImportError:
    print("  (pyserial not installed; press the board's reset button)")
    sys.exit(0)

ports = glob.glob("/dev/cu.usbmodem*")
if not ports:
    print("  (no serial port found; press the board's reset button)")
    sys.exit(0)

try:
    s = serial.Serial(ports[0], 115200, timeout=1)
    s.write(b"\x03\x03")          # Ctrl-C: interrupt into the REPL
    time.sleep(1.0)
    s.reset_input_buffer()
    s.write(b"\r\nimport microcontroller; microcontroller.reset()\r\n")
    time.sleep(0.5)
    s.close()
    print("  board reset")
except Exception as exc:  # noqa: BLE001
    print("  (could not reset over serial: %s; press the reset button)" % exc)

sys.exit(0)

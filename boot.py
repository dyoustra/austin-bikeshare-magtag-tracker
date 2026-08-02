"""Runs once at hard reset, before main.py.

Disables auto-reload. CIRCUITPY is mounted by both the host and the board,
and with auto-reload on CircuitPython restarts the instant it sees the first
copied file -- then re-reads the filesystem while the host is still writing
the rest. That race has been observed to leave a module at zero length,
which fails later at import with a confusing AttributeError.

With auto-reload off the board keeps running the old code until every file
has landed, and sync.sh resets it explicitly when the copy is verified.

Note: this does NOT call storage.remount(). Making the filesystem writable
to CircuitPython would make it read-only to the host and break sync.sh.
Brightness persists in microcontroller.nvm instead.
"""

try:
    import supervisor

    supervisor.runtime.autoreload = False
    print("boot.py: auto-reload disabled")
except Exception as exc:  # noqa: BLE001 - never let boot.py brick the board
    print("boot.py: could not disable auto-reload:", exc)

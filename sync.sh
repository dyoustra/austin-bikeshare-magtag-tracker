#!/bin/bash
# Copy the project to the MagTag, verify every byte, and reset the board.
#
#   ./sync.sh                     deploy for live network use
#   WITH_FIXTURE=busy ./sync.sh   also copy one fixture for offline mode
#
# CIRCUITPY is mounted by both the host and the board at once, which makes it
# a hostile copy target:
#   * macOS buffers writes, so an unflushed file can leave the board booting
#     a half-written module into the safe-mode REPL.
#   * With auto-reload on, CircuitPython restarts the moment it sees the first
#     copied file and re-reads the filesystem while the host is still writing
#     the rest. This has been observed to leave a module at ZERO length, which
#     fails much later at import with a confusing AttributeError.
#
# boot.py disables auto-reload so the board sits still during the copy, every
# file is then compared byte-for-byte, and only then is the board reset.
set -uo pipefail

VOLUME=/Volumes/CIRCUITPY
SRC="$(cd "$(dirname "$0")" && pwd)"

if [ ! -d "$VOLUME" ]; then
  echo "CIRCUITPY not mounted. Plug in the MagTag." >&2
  exit 1
fi

# CircuitPython prefers code.py over main.py, so a stale code.py from the
# factory demo would silently shadow everything we deploy.
rm -f "$VOLUME/code.py"

MODULES="boot.py main.py model.py layout.py render.py glow.py bikeshare.py stations.py wifinet.py"

# -X suppresses macOS extended attributes. Without it cp leaves an AppleDouble
# "._name.py" beside every file, each burning a 4KB cluster on a 941KB volume.
# Failures here are tolerated: the verify pass below is the real gate, and a
# transient error must not abort the deploy and leave a module missing.
for f in $MODULES; do
  rm -f "$VOLUME/$f" 2>/dev/null
  cp -X "$SRC/$f" "$VOLUME/$f" 2>/dev/null || true
done
sync

# Verify byte-for-byte, retrying anything that did not land.
FAILED=""
for f in $MODULES; do
  for attempt in 1 2 3; do
    cmp -s "$SRC/$f" "$VOLUME/$f" && break
    [ "$attempt" -gt 1 ] && echo "  retry $attempt: $f"
    rm -f "$VOLUME/$f" 2>/dev/null
    cp -X "$SRC/$f" "$VOLUME/$f" 2>/dev/null || true
    sync
  done
  cmp -s "$SRC/$f" "$VOLUME/$f" || FAILED="$FAILED $f"
done

if [ -n "$FAILED" ]; then
  echo "FAILED to copy:$FAILED" >&2
  exit 1
fi

# Fixtures are ~37KB each against ~460KB free, so copy only the one named.
if [ -n "${WITH_FIXTURE:-}" ]; then
  if [ ! -f "$SRC/fixtures/$WITH_FIXTURE.json" ]; then
    echo "No such fixture: $WITH_FIXTURE" >&2
    /bin/ls "$SRC/fixtures" | sed 's/\.json$//' | sed 's/^/  /' >&2
    exit 1
  fi
  mkdir -p "$VOLUME/fixtures"
  cp -X "$SRC/fixtures/$WITH_FIXTURE.json" "$VOLUME/fixtures/"
  echo "Copied fixture: $WITH_FIXTURE (set USE_FIXTURE in main.py to use it)"
else
  rm -rf "$VOLUME/fixtures" 2>/dev/null
fi

# Strip AppleDouble metadata files, then flush.
find "$VOLUME" -name '._*' -delete 2>/dev/null || true
dot_clean -m "$VOLUME" 2>/dev/null || true
sync

echo "Deployed and verified -> $VOLUME"
df -h "$VOLUME" | tail -1

# Auto-reload is off, so the board is still running the previous code.
python3 "$SRC/tools/reset_board.py"

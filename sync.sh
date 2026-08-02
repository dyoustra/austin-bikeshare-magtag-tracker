#!/bin/bash
# Copy the project to the MagTag and flush it to disk.
# macOS buffers writes to the CIRCUITPY drive; without the sync the board can
# reboot into a half-written file and land in the CircuitPython safe-mode REPL.
#
#   ./sync.sh                     deploy for live network use
#   WITH_FIXTURE=busy ./sync.sh   also copy one fixture for offline mode
set -euo pipefail

VOLUME=/Volumes/CIRCUITPY
SRC="$(cd "$(dirname "$0")" && pwd)"

if [ ! -d "$VOLUME" ]; then
  echo "CIRCUITPY not mounted. Plug in the MagTag." >&2
  exit 1
fi

# CircuitPython prefers code.py over main.py, so a stale code.py from the
# factory demo would silently shadow everything we deploy.
rm -f "$VOLUME/code.py"

for f in main.py model.py layout.py render.py glow.py bikeshare.py stations.py; do
  cp "$SRC/$f" "$VOLUME/$f"
done

# Fixtures are ~37KB each against ~531KB free, so copy only the one named.
if [ -n "${WITH_FIXTURE:-}" ]; then
  if [ ! -f "$SRC/fixtures/$WITH_FIXTURE.json" ]; then
    echo "No such fixture: $WITH_FIXTURE" >&2
    ls "$SRC/fixtures" | sed 's/\.json$//' | sed 's/^/  /' >&2
    exit 1
  fi
  mkdir -p "$VOLUME/fixtures"
  cp "$SRC/fixtures/$WITH_FIXTURE.json" "$VOLUME/fixtures/"
  echo "Copied fixture: $WITH_FIXTURE (set USE_FIXTURE in main.py to use it)"
else
  rm -rf "$VOLUME/fixtures"
fi

sync
echo "Deployed to $VOLUME"
df -h "$VOLUME" | tail -1

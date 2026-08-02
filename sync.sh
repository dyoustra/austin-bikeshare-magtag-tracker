#!/bin/bash
# Copy code.py to the MagTag and flush it to disk.
# macOS buffers writes to the CIRCUITPY drive; without the sync the board can
# reboot into a half-written file and land in the CircuitPython safe-mode REPL.
set -euo pipefail

VOLUME=/Volumes/CIRCUITPY

if [ ! -d "$VOLUME" ]; then
  echo "CIRCUITPY not mounted. Plug in the MagTag." >&2
  exit 1
fi

cp "$(dirname "$0")/code.py" "$VOLUME/code.py"
sync
echo "Deployed code.py -> $VOLUME"

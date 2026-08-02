import sys
from pathlib import Path

# Device modules live at the repo root so they can be copied straight to CIRCUITPY.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

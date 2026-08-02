"""Diagnostic: check which characters terminalio.FONT can actually draw.

Copy to CIRCUITPY as main.py and read the serial output.

The layout deliberately uses ASCII only, because terminalio.FONT returns
None from get_glyph() for codepoints it lacks and renders them as blanks.
The host PNG preview uses a full Unicode font, so a missing glyph looks
perfect in a preview and silently vanishes on the panel.

If this reports the nicer forms as AVAILABLE, the constants at the top of
layout.py (EBIKE_MARK, UP, DOWN, CHEVRON) and model.ELLIPSIS can be
switched over -- nothing else needs to change.
"""

import time

import terminalio

CANDIDATES = (
    ("e-bike mark", "⚡", "*"),
    ("up arrow", "↑", "+"),
    ("down arrow", "↓", "-"),
    ("ellipsis", "…", ".."),
    ("chevron", "›", ">"),
    ("bullet", "·", "-"),
    ("degree", "°", ""),
)

font = terminalio.FONT

print("terminalio.FONT glyph availability")
print("%-14s %-10s %-12s %s" % ("NAME", "CODEPOINT", "STATUS", "ASCII FALLBACK"))
print("-" * 60)
for name, char, fallback in CANDIDATES:
    try:
        glyph = font.get_glyph(ord(char))
        status = "AVAILABLE" if glyph is not None else "MISSING"
    except Exception as exc:  # noqa: BLE001 - diagnostic, report anything
        status = "ERROR %s" % exc
    print("%-14s U+%04X    %-12s %r" % (name, ord(char), status, fallback))
print("-" * 60)

# Sanity check that plain ASCII really is present.
missing_ascii = [chr(c) for c in range(0x20, 0x7F) if font.get_glyph(c) is None]
print("ASCII 0x20-0x7E missing:", missing_ascii or "none")

while True:
    time.sleep(10)

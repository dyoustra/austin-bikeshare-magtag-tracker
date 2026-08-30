"""NeoPixel ambient glow with NVM-persisted brightness.

Brightness lives in microcontroller.nvm rather than a file: writing to
CIRCUITPY from the entry point requires storage.remount, which flips the
drive read-only to the host Mac and breaks sync.sh. NVM is writable at
runtime and invisible to the filesystem.

The pure helpers here are host-testable; the Glow class needs hardware.
"""

import math

BRIGHTNESS_LEVELS = (0.0, 0.10, 0.35, 1.0)
DEFAULT_LEVEL = 1
MAGIC = 0xB1

PIXEL_COUNT = 4

# Whether hardware pixel 0 is the leftmost one when facing the display.
# It is NOT: verified on the board by lighting pixel 0 green and pixel 3
# red -- green appeared on the right. Adafruit's pinout page documents the
# pixels as "#0 to #3 along the top" but never states the direction.
# So the bar fills from hardware index 3 downwards to appear left-to-right.
LEFT_TO_RIGHT = False


def lit_mask(lit, count=PIXEL_COUNT, left_to_right=LEFT_TO_RIGHT):
    """Hardware pixel indices to light, filling from the left."""
    on = set(range(max(0, min(lit, count))))
    if left_to_right:
        return on
    return {count - 1 - i for i in on}


def next_level(i):
    return (i + 1) % len(BRIGHTNESS_LEVELS)


def read_level(nvm):
    if not nvm or len(nvm) < 2 or nvm[0] != MAGIC:
        return DEFAULT_LEVEL
    value = nvm[1]
    return value if 0 <= value < len(BRIGHTNESS_LEVELS) else DEFAULT_LEVEL


def write_level(nvm, i):
    if nvm is None or len(nvm) < 2:
        return
    nvm[0:2] = bytes((MAGIC, i))


def motion_scale(motion, t):
    """Brightness multiplier for the animation at time `t` seconds."""
    if motion == "pulse":
        return 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 1.2))
    if motion == "breathe":
        return 0.25 + 0.45 * (0.5 + 0.5 * math.sin(t * 0.5))
    return 1.0


class Glow:
    """Drives the four NeoPixels. Requires hardware."""

    def __init__(self, peripherals, nvm):
        self.p = peripherals
        self.nvm = nvm
        self.level = read_level(nvm)
        self.rgb = (0, 0, 0)
        self.motion = "steady"
        self.lit = PIXEL_COUNT
        self.p.neopixel_disable = False
        self._apply(1.0)

    def _apply(self, scale):
        base = BRIGHTNESS_LEVELS[self.level] * scale
        pixels = self.p.neopixels
        pixels.brightness = max(0.0, min(1.0, base))
        on = lit_mask(self.lit)
        # Written per-pixel rather than fill(), so the lit count doubles as
        # a bar graph of how many bikes are there.
        for i in range(PIXEL_COUNT):
            pixels[i] = self.rgb if i in on else (0, 0, 0)

    def set_state(self, name, rgb, motion, lit=PIXEL_COUNT):
        self.rgb = rgb
        self.motion = motion
        self.lit = lit
        self._apply(1.0)

    def cycle_brightness(self):
        self.level = next_level(self.level)
        write_level(self.nvm, self.level)
        if BRIGHTNESS_LEVELS[self.level] == 0.0:
            # Acknowledge the press before going dark, or the button feels
            # dead -- the panel is far too slow to confirm it.
            self.p.neopixels.brightness = 0.08
            self.p.neopixels.fill(self.rgb)
        self._apply(1.0)
        return self.level

    def ack(self):
        """Go white to acknowledge a press that starts a blocking fetch.

        Deliberately has no sleep: the ~3.4s fetch itself provides the
        duration, and apply_glow() restores the real state afterwards. So
        white means "working" for exactly as long as the work takes, and
        the device never looks frozen.
        """
        if BRIGHTNESS_LEVELS[self.level] == 0.0:
            return
        # All four, unlike the state display: "working" is not a quantity,
        # and a full bar is unmistakably different from the count that
        # follows it.
        self.p.neopixels.brightness = min(1.0, BRIGHTNESS_LEVELS[self.level] * 1.5)
        self.p.neopixels.fill((255, 255, 255))

    def tick(self, now):
        if self.motion != "steady" and BRIGHTNESS_LEVELS[self.level] > 0:
            self._apply(motion_scale(self.motion, now))

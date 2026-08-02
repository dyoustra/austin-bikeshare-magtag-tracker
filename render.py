"""displayio backend: turns a layout display list into panel pixels.

The host counterpart is tools/preview.py. Both consume the same display
list, so anything verified as a PNG renders identically here.
"""

import displayio
import terminalio
import vectorio
from adafruit_display_text import label

# 2-bit greyscale palette, index 0..3 = white -> black.
_LEVELS = (0xFFFFFF, 0xBBBBBB, 0x777777, 0x000000)

WIDTH = 296
HEIGHT = 128


class Renderer:
    def __init__(self, display):
        self.display = display
        self._palette = displayio.Palette(4)
        for i, colour in enumerate(_LEVELS):
            self._palette[i] = colour
        self._root = displayio.Group()
        display.root_group = self._root

    def _clear(self):
        while len(self._root):
            self._root.pop()

    def _rect(self, x, y, w, h, gray):
        self._root.append(vectorio.Rectangle(
            pixel_shader=self._palette, width=w, height=h,
            x=x, y=y, color_index=gray,
        ))

    def draw(self, cmds):
        """Rebuild the whole scene.

        E-ink redraws fully anyway, so there is no benefit to diffing
        groups -- and a fresh group avoids leaking TileGrids across screen
        changes.
        """
        self._clear()
        self._rect(0, 0, WIDTH, HEIGHT, 0)

        for c in cmds:
            kind = c[0]
            if kind == "rect":
                _, x, y, w, h, g = c
                if w > 0 and h > 0:
                    self._rect(x, y, w, h, g)
            elif kind == "frame":
                _, x, y, w, h, g = c
                if w > 0 and h > 0:
                    self._rect(x, y, w, 1, g)
                    self._rect(x, y + h - 1, w, 1, g)
                    self._rect(x, y, 1, h, g)
                    self._rect(x + w - 1, y, 1, h, g)
            elif kind == "line":
                # vectorio has no line primitive. These are only ever the
                # short diagonal slash through a broken dock, so stepping
                # 1px squares along the longer axis is cheap and exact.
                _, x0, y0, x1, y1, g = c
                steps = max(abs(x1 - x0), abs(y1 - y0)) or 1
                dx = (x1 - x0) / steps
                dy = (y1 - y0) / steps
                for i in range(steps + 1):
                    self._rect(int(x0 + dx * i), int(y0 + dy * i), 1, 1, g)
            elif kind == "text":
                _, x, y, s, scale, g = c
                if not s:
                    continue
                self._root.append(label.Label(
                    terminalio.FONT, text=s, scale=scale,
                    color=_LEVELS[g],
                    anchor_point=(0, 0), anchored_position=(x, y),
                ))

    def refresh(self):
        """Refresh the panel.

        Caller must check display.time_to_refresh first; refreshing inside
        the ~180s cooldown raises RuntimeError.
        """
        self.display.refresh()

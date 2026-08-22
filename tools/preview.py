"""Render layout display lists to PNG on the host.

The MagTag is often unplugged, and e-ink is slow to iterate on. This is a
second backend for the SAME display list render.py consumes, so previews
cannot drift from the panel.

Usage:  python3 tools/preview.py            # every screen, every fixture
        python3 tools/preview.py busy       # one fixture
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import layout  # noqa: E402
import model  # noqa: E402

# 2-bit panel: index 0..3 maps white -> black.
GRAYS = ((255, 255, 255), (190, 190, 190), (120, 120, 120), (0, 0, 0))

FIXTURES = ("outage", "busy", "full", "broken_docks", "single_bike",
            "partial_recovery", "broken_bike", "live_capture")

_FONT_CACHE = {}


def _font(scale):
    if scale in _FONT_CACHE:
        return _FONT_CACHE[scale]
    font = None
    for path in (
        "/System/Library/Fonts/Supplemental/DejaVuSansMono.ttf",
        "/Library/Fonts/DejaVuSansMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ):
        if os.path.exists(path):
            try:
                font = ImageFont.truetype(path, 9 * scale)
                break
            except OSError:
                continue
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[scale] = font
    return font


def _draw_text(d, x, y, s, scale, colour):
    """Draw one character per fixed cell, matching terminalio exactly.

    terminalio.FONT is a fixed 6x14 cell, so on the device advance is always
    6*scale per character. A proportional host font would render the same
    string narrower or wider and make an overflowing layout look fine in the
    PNG -- the preview must be no more forgiving than the panel.
    """
    font = _font(scale)
    for i, ch in enumerate(s):
        d.text((x + i * layout.CHAR_W * scale, y), ch, font=font, fill=colour)


def render_png(cmds, path):
    img = Image.new("RGB", (layout.WIDTH, layout.HEIGHT), GRAYS[0])
    d = ImageDraw.Draw(img)
    for c in cmds:
        kind = c[0]
        if kind == "rect":
            _, x, y, w, h, g = c
            if w > 0 and h > 0:
                d.rectangle([x, y, x + w - 1, y + h - 1], fill=GRAYS[g])
        elif kind == "frame":
            _, x, y, w, h, g = c
            d.rectangle([x, y, x + w - 1, y + h - 1], outline=GRAYS[g])
        elif kind == "line":
            _, x0, y0, x1, y1, g = c
            d.line([x0, y0, x1, y1], fill=GRAYS[g])
        elif kind == "text":
            _, x, y, s, scale, g = c
            _draw_text(d, x, y, s, scale, GRAYS[g])
    img.save(path)
    return path


def screens_for(fixture):
    with open("fixtures/%s.json" % fixture) as f:
        recs = model.index_records(json.load(f))
    sysvm = model.system_vm(recs)
    home = model.station_vm("14", recs.get("14"))
    nb = model.station_vm("44", recs.get("44"))
    near = model.nearest_with_bikes(recs, 3)
    return {
        "a1_glance": layout.screen_glance(home, sysvm, (2, 20), "7:31pm", "A again >", False),
        "a2_detail": layout.screen_detail(home, (2, 20), "7:31pm", False),
        "b1_glance": layout.screen_glance(nb, sysvm, None, "7:31pm", "B again >", False),
        "d1_nearest": layout.screen_nearest(near, sysvm, "7:31pm", False),
        "d2_health": layout.screen_health(sysvm, "7:31pm", False),
        "d3_map": layout.screen_map(recs, sysvm, "7:31pm", False),
    }


def render_all(outdir="preview", fixtures=FIXTURES):
    os.makedirs(outdir, exist_ok=True)
    written = []
    for name in fixtures:
        for key, cmds in screens_for(name).items():
            written.append(render_png(cmds, os.path.join(outdir, "%s_%s.png" % (name, key))))
    return written


def contact_sheet(outdir="preview", fixture="busy"):
    """All six screens of one fixture stacked into a single labelled image."""
    screens = screens_for(fixture)
    pad = 18
    sheet = Image.new(
        "RGB",
        (layout.WIDTH, (layout.HEIGHT + pad) * len(screens)),
        (235, 235, 235),
    )
    d = ImageDraw.Draw(sheet)
    for i, (key, cmds) in enumerate(screens.items()):
        tmp = os.path.join(outdir, "_tmp.png")
        render_png(cmds, tmp)
        sheet.paste(Image.open(tmp), (0, i * (layout.HEIGHT + pad) + pad))
        _draw_text(d, 4, i * (layout.HEIGHT + pad) + 3,
                   "%s / %s" % (fixture, key), 1, (0, 0, 0))
    os.remove(os.path.join(outdir, "_tmp.png"))
    out = os.path.join(outdir, "_sheet_%s.png" % fixture)
    sheet.save(out)
    return out


if __name__ == "__main__":
    picked = (sys.argv[1],) if len(sys.argv) > 1 else FIXTURES
    for p in render_all(fixtures=picked):
        print(p)
    for f in picked:
        print(contact_sheet(fixture=f))

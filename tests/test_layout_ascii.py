"""Guard: every string that reaches the panel must be ASCII.

terminalio.FONT returns None from get_glyph() for codepoints it lacks, so a
non-ASCII character renders as a blank on the device. The host preview font
DOES have those glyphs, which means a Unicode string looks perfect in a PNG
and silently vanishes on hardware -- the preview is more capable than the
real backend, so it cannot catch this class of bug on its own.

This walks the actual display lists rather than checking a list of constants,
so a stray glyph introduced anywhere in layout.py is caught.
"""

import json

import layout
import model

FIXTURES = ("outage", "busy", "full", "broken_docks", "single_bike",
            "partial_recovery", "broken_bike", "live_capture")


def all_screens(fixture):
    with open("fixtures/%s.json" % fixture) as f:
        recs = model.index_records(json.load(f))
    sysvm = model.system_vm(recs)
    home = model.station_vm("14", recs.get("14"))
    nb = model.station_vm("44", recs.get("44"))
    near = model.nearest_with_bikes(recs, 3)
    return (
        layout.screen_glance(home, sysvm, (2, 20), "7:31pm", "A again >", False),
        layout.screen_glance(home, sysvm, (-3, 15), "7:31pm", "", 12),
        layout.screen_detail(home, (2, 20), "7:31pm", False),
        layout.screen_detail(nb, None, "7:31pm", 7),
        layout.screen_nearest(near, sysvm, "7:31pm", False),
        layout.screen_nearest([], sysvm, "7:31pm", False),
        layout.screen_health(sysvm, "7:31pm", False),
        layout.screen_map(recs, sysvm, "7:31pm", False),
    )


def test_every_rendered_string_is_ascii():
    offenders = []
    for fixture in FIXTURES:
        for cmds in all_screens(fixture):
            for c in cmds:
                if c[0] == "text" and not c[3].isascii():
                    offenders.append((fixture, c[3]))
    assert not offenders, "non-ASCII reaches the panel: %r" % offenders


def test_long_station_names_stay_ascii_after_truncation():
    # The ellipsis is inserted by truncate(), so it must be ASCII too.
    long_name = "E 12th/San Jacinto @ State Capitol Visitors G"
    for limit in (layout.TITLE_CHARS, layout.LIST_CHARS, layout.SIDEBAR_CHARS):
        assert model.truncate(long_name, limit).isascii()

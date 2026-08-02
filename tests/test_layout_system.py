import json

import layout
import model
from tests.test_layout_primitives import in_bounds


def load(f):
    recs = model.index_records(json.load(open("fixtures/%s.json" % f)))
    return recs, model.system_vm(recs)


def texts(cmds):
    return " | ".join(c[3] for c in cmds if c[0] == "text")


def test_nearest_lists_stations_with_distance():
    recs, sysvm = load("partial_recovery")
    near = model.nearest_with_bikes(recs, 3)
    t = texts(layout.screen_nearest(near, sysvm, "7:31pm", False))
    assert "NEAREST BIKE" in t
    assert " m" in t
    assert near[0]["name"][:8] in t


def test_nearest_shows_empty_message_during_outage():
    recs, sysvm = load("outage")
    t = texts(layout.screen_nearest([], sysvm, "7:31pm", False))
    assert "no bikes anywhere in the system" in t


def test_nearest_handles_fewer_than_three():
    recs, sysvm = load("partial_recovery")
    near = model.nearest_with_bikes(recs, 3)[:1]
    assert in_bounds(layout.screen_nearest(near, sysvm, "7:31pm", False))


def test_nearest_truncates_long_names():
    recs, sysvm = load("partial_recovery")
    near = [{
        "id": "1", "name": "E 12th/San Jacinto @ State Capitol Visitors G",
        "dist_m": 900, "bikes": 3, "ebikes": 1,
    }]
    cmds = layout.screen_nearest(near, sysvm, "7:31pm", False)
    assert in_bounds(cmds)
    assert model.ELLIPSIS in texts(cmds)


def test_health_shows_totals_and_bar():
    recs, sysvm = load("partial_recovery")
    cmds = layout.screen_health(sysvm, "7:31pm", False)
    t = texts(cmds)
    assert "bikes out" in t
    assert "renting" in t
    assert "broken docks" in t
    assert any(c[0] in ("rect", "frame") for c in cmds)
    assert in_bounds(cmds)


def test_health_bar_is_zero_width_during_outage():
    recs, sysvm = load("outage")
    cmds = layout.screen_health(sysvm, "7:31pm", False)
    bars = [c for c in cmds if c[0] == "rect" and c[5] == layout.BLACK]
    assert all(c[3] == 0 for c in bars) or not bars
    assert in_bounds(cmds)


def test_both_system_screens_in_bounds_for_all_fixtures():
    for f in ("outage", "busy", "partial_recovery", "full"):
        recs, sysvm = load(f)
        near = model.nearest_with_bikes(recs, 3)
        assert in_bounds(layout.screen_nearest(near, sysvm, "7:31pm", 9))
        assert in_bounds(layout.screen_health(sysvm, "7:31pm", 9))

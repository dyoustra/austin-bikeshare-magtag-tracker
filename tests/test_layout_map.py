import json

import layout
import model
import stations
from tests.test_layout_primitives import in_bounds


def load(f):
    recs = model.index_records(json.load(open("fixtures/%s.json" % f)))
    return recs, model.system_vm(recs)


def texts(cmds):
    return " | ".join(c[3] for c in cmds if c[0] == "text")


def test_map_draws_a_marker_for_each_nearby_station():
    recs, sysvm = load("partial_recovery")
    cmds = layout.screen_map(recs, sysvm, "7:31pm", False, count=16)
    shapes = [c for c in cmds if c[0] in ("rect", "frame")]
    assert len(shapes) >= 16


def test_map_marks_home_with_a_frame():
    recs, sysvm = load("busy")
    cmds = layout.screen_map(recs, sysvm, "7:31pm", False)
    assert any(c[0] == "frame" for c in cmds)


def test_map_has_a_sidebar_listing_stations():
    recs, sysvm = load("partial_recovery")
    t = texts(layout.screen_map(recs, sysvm, "7:31pm", False))
    assert "WITHIN" in t


def test_map_markers_stay_left_of_the_sidebar():
    recs, sysvm = load("partial_recovery")
    cmds = layout.screen_map(recs, sysvm, "7:31pm", False)
    for c in cmds:
        if c[0] in ("rect", "frame") and c[2] < 110:
            assert c[1] + c[3] <= layout.MAP_W + 2


def test_map_in_bounds_for_all_fixtures():
    for f in ("outage", "busy", "partial_recovery", "full"):
        recs, sysvm = load(f)
        assert in_bounds(layout.screen_map(recs, sysvm, "7:31pm", 3))


def test_map_handles_missing_records():
    recs, sysvm = load("busy")
    assert in_bounds(layout.screen_map({}, sysvm, "7:31pm", False))


def test_map_projection_spans_the_region():
    # The 16 nearest stations sit within ~1.4km, so projected markers
    # should use most of the map area rather than clustering in a corner.
    recs, sysvm = load("busy")
    cmds = layout.screen_map(recs, sysvm, "7:31pm", False)
    xs = [c[1] for c in cmds if c[0] in ("rect", "frame") and c[1] < layout.MAP_W]
    assert max(xs) - min(xs) > layout.MAP_W * 0.5

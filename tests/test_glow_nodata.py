"""'No data' must not look like 'station closed'.

Both once produced a blue breathing glow: with no records fetched, every
station reads OFFLINE, which is not-lending, which is blue. One means the
bike station is shut; the other means the device cannot reach the feed.
They call for completely different responses from a human.
"""

import json

import model


def test_no_data_has_its_own_glow_state():
    home = model.station_vm("14", None)
    sysvm = model.system_vm({})
    name, rgb, motion = model.glow_state(home, sysvm, stale=True, have_data=False)
    assert name == model.GLOW_NODATA
    assert name != model.GLOW_CLOSED


def test_no_data_is_visually_distinct_from_closed():
    sysvm = model.system_vm({})
    nodata = model.glow_state(
        model.station_vm("14", None), sysvm, stale=True, have_data=False)
    closed = model.glow_state(
        {"status": model.STATUS_CLOSED, "bikes": 0, "ebikes": 0},
        {"outage": False}, stale=False, have_data=True)
    assert nodata[1] != closed[1], "no-data and closed share a colour"


def test_no_data_outranks_everything_including_outage():
    # Without data we cannot know there is an outage; claiming one would be
    # asserting something we did not observe.
    home = model.station_vm("14", None)
    fake_outage = {"outage": True, "station_count": 0}
    name, _, _ = model.glow_state(home, fake_outage, stale=True, have_data=False)
    assert name == model.GLOW_NODATA


def test_no_data_lights_all_four():
    assert model.lit_pixels(model.station_vm("14", None), {}, have_data=False) == 4


def test_have_data_defaults_to_true_for_existing_callers():
    with open("fixtures/busy.json") as f:
        recs = model.index_records(json.load(f))
    home = model.station_vm("14", recs["14"])
    sysvm = model.system_vm(recs)
    assert model.glow_state(home, sysvm, stale=False)[0] == model.GLOW_EBIKE


def test_real_closed_station_is_still_blue_once_data_exists():
    with open("fixtures/busy.json") as f:
        recs = model.index_records(json.load(f))
    home = model.station_vm("14", recs["14"])
    home["status"] = model.STATUS_RETURNS_ONLY
    sysvm = model.system_vm(recs)
    name, _, _ = model.glow_state(home, sysvm, stale=False, have_data=True)
    assert name == model.GLOW_CLOSED


# --------------------------------------------------- the display, too

def texts(cmds):
    return " | ".join(c[3] for c in cmds if c[0] == "text")


def test_glance_says_no_data_rather_than_showing_a_fake_zero():
    import layout
    home = model.station_vm("14", None)
    sysvm = model.system_vm({})
    t = texts(layout.screen_glance(
        home, sysvm, None, "--:--", "", False, have_data=False))
    assert "no data" in t.lower()
    # "0 / 13" would be a confident claim about a station we never read.
    assert "0 / 13" not in t


def test_glance_with_data_is_unchanged():
    import json

    import layout
    with open("fixtures/busy.json") as f:
        recs = model.index_records(json.load(f))
    home = model.station_vm("14", recs["14"])
    sysvm = model.system_vm(recs)
    t = texts(layout.screen_glance(home, sysvm, None, "7:31pm", "", False))
    assert "3 / 13" in t


def test_no_data_screen_stays_in_bounds_and_ascii():
    import layout
    from tests.test_layout_primitives import in_bounds
    cmds = layout.screen_glance(
        model.station_vm("14", None), model.system_vm({}),
        None, "--:--", "A again >", 4, have_data=False)
    assert in_bounds(cmds)
    assert all(c[3].isascii() for c in cmds if c[0] == "text")

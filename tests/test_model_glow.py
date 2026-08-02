import json

import model


def load(name):
    with open("fixtures/%s.json" % name) as f:
        return json.load(f)


def vm(fixture, sid="14"):
    recs = model.index_records(load(fixture))
    return model.station_vm(sid, recs.get(sid)), model.system_vm(recs)


def test_nearest_is_empty_during_outage():
    recs = model.index_records(load("outage"))
    assert model.nearest_with_bikes(recs) == []


def test_nearest_returns_sorted_by_distance():
    recs = model.index_records(load("partial_recovery"))
    near = model.nearest_with_bikes(recs, limit=3)
    assert 0 < len(near) <= 3
    dists = [n["dist_m"] for n in near]
    assert dists == sorted(dists)
    assert all(n["bikes"] > 0 for n in near)


def test_nearest_respects_limit():
    recs = model.index_records(load("partial_recovery"))
    assert len(model.nearest_with_bikes(recs, limit=2)) <= 2


def test_glow_outage_wins_over_everything():
    home, sysvm = vm("outage")
    name, rgb, motion = model.glow_state(home, sysvm, stale=False)
    assert name == model.GLOW_OUTAGE
    assert motion == model.MOTION_PULSE


def test_glow_closed_station_is_distinct_from_empty():
    home, sysvm = vm("partial_recovery")
    home["bikes"] = 0
    home["status"] = model.STATUS_RETURNS_ONLY
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_CLOSED


def test_glow_empty_when_open_but_no_bikes():
    home, sysvm = vm("partial_recovery")
    home["bikes"] = 0
    home["status"] = model.STATUS_OPEN
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_EMPTY


def test_glow_ebike_outranks_last_bike_warning():
    home, sysvm = vm("partial_recovery")
    home.update(bikes=1, ebikes=1, classics=0, status=model.STATUS_OPEN)
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_EBIKE


def test_glow_last_classic_bike_is_amber():
    home, sysvm = vm("single_bike")
    home["status"] = model.STATUS_OPEN
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_LAST


def test_glow_multiple_classics_is_white():
    home, sysvm = vm("partial_recovery")
    home.update(bikes=4, ebikes=0, classics=4, status=model.STATUS_OPEN)
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_CLASSIC


def test_stale_keeps_colour_but_changes_motion():
    home, sysvm = vm("busy")
    fresh = model.glow_state(home, sysvm, stale=False)
    stale = model.glow_state(home, sysvm, stale=True)
    assert stale[1] == fresh[1]
    assert stale[2] == model.MOTION_BREATHE

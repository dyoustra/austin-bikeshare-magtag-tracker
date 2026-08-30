"""The glow is a bar graph: lit pixels = rentable bikes, capped at four."""

import json

import glow
import model


def vms(fixture, sid="14"):
    with open("fixtures/%s.json" % fixture) as f:
        recs = model.index_records(json.load(f))
    return model.station_vm(sid, recs.get(sid)), model.system_vm(recs)


def home_with(bikes, ebikes=None, status=model.STATUS_OPEN):
    home, sysvm = vms("busy")
    home.update(
        bikes=bikes,
        ebikes=bikes if ebikes is None else ebikes,
        classics=0 if ebikes is None else bikes - ebikes,
        status=status,
    )
    return home, sysvm


# ------------------------------------------------------------- count

def test_four_or_more_bikes_lights_all_four():
    for n in (4, 5, 13):
        home, sysvm = home_with(n)
        assert model.lit_pixels(home, sysvm) == 4


def test_three_bikes_lights_three():
    home, sysvm = home_with(3)
    assert model.lit_pixels(home, sysvm) == 3


def test_two_bikes_lights_two():
    home, sysvm = home_with(2)
    assert model.lit_pixels(home, sysvm) == 2


def test_one_bike_lights_one():
    home, sysvm = home_with(1)
    assert model.lit_pixels(home, sysvm) == 1


def test_empty_station_still_shows_one_light():
    # Zero lit would be indistinguishable from the device being off or
    # unplugged. The red colour carries "empty"; one pixel carries "alive".
    home, sysvm = home_with(0)
    assert home["bikes"] == 0
    assert model.lit_pixels(home, sysvm) == 1


def test_broken_bikes_do_not_count_as_available():
    home, sysvm = home_with(1)
    home["broken_bikes"] = 3
    assert model.lit_pixels(home, sysvm) == 1


# ------------------------------------------- system states are not counts

def test_outage_lights_all_four():
    # A system-wide outage is a state, not a count of anything.
    home, sysvm = vms("outage")
    assert sysvm["outage"] is True
    assert model.lit_pixels(home, sysvm) == 4


def test_closed_station_lights_all_four():
    home, sysvm = home_with(0, status=model.STATUS_RETURNS_ONLY)
    assert model.lit_pixels(home, sysvm) == 4


# --------------------------------------------------------- pixel mapping

def test_mask_fills_from_the_left():
    assert glow.lit_mask(3, count=4, left_to_right=True) == {0, 1, 2}
    assert glow.lit_mask(1, count=4, left_to_right=True) == {0}


def test_mask_flips_when_pixel_zero_is_on_the_right():
    assert glow.lit_mask(3, count=4, left_to_right=False) == {3, 2, 1}
    assert glow.lit_mask(1, count=4, left_to_right=False) == {3}


def test_mask_clamps_and_handles_zero():
    assert glow.lit_mask(9, count=4, left_to_right=True) == {0, 1, 2, 3}
    assert glow.lit_mask(0, count=4, left_to_right=True) == set()


def test_default_direction_matches_the_hardware():
    # Verified on the board: pixel 0 is the RIGHTMOST, so filling "from the
    # left" means lighting the highest hardware indices first.
    assert glow.LEFT_TO_RIGHT is False
    assert glow.lit_mask(1) == {3}          # leftmost pixel only
    assert glow.lit_mask(2) == {3, 2}
    assert glow.lit_mask(3) == {3, 2, 1}
    assert glow.lit_mask(4) == {0, 1, 2, 3}


def test_the_dark_pixel_at_three_bikes_is_the_rightmost():
    assert 0 not in glow.lit_mask(3)        # hardware 0 == rightmost

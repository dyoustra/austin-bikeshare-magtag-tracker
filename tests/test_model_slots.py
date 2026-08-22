import model


def test_slots_pack_bikes_left_then_open():
    s = model.slot_states(13, ebikes=2, classics=1, broken_docks=0)
    assert len(s) == 13
    assert s[:3] == [model.SLOT_EBIKE, model.SLOT_EBIKE, model.SLOT_CLASSIC]
    assert set(s[3:]) == {model.SLOT_OPEN}


def test_broken_docks_occupy_the_tail():
    s = model.slot_states(13, ebikes=2, classics=1, broken_docks=2)
    assert s.count(model.SLOT_BROKEN) == 2
    assert s[-2:] == [model.SLOT_BROKEN, model.SLOT_BROKEN]
    assert s.count(model.SLOT_OPEN) == 8


def test_full_station_has_no_open_slots():
    s = model.slot_states(13, ebikes=5, classics=8, broken_docks=0)
    assert model.SLOT_OPEN not in s
    assert len(s) == 13


def test_empty_station_is_all_open():
    s = model.slot_states(13, ebikes=0, classics=0, broken_docks=0)
    assert s == [model.SLOT_OPEN] * 13


def test_over_capacity_feed_truncates_rather_than_overflowing():
    # A feed inconsistency must never produce a row wider than the panel.
    s = model.slot_states(5, ebikes=4, classics=4, broken_docks=4)
    assert len(s) == 5


def test_geometry_for_home_capacity():
    pitch, pill, x0 = model.slot_geometry(13)
    assert (pitch, pill) == (21, 16)
    assert x0 >= 8


def test_geometry_for_neighbour_capacity():
    pitch, pill, x0 = model.slot_geometry(19)
    assert (pitch, pill) == (14, 10)


def test_geometry_clamps_absurd_pills_at_low_capacity():
    pitch, pill, x0 = model.slot_geometry(5)
    assert pill == 24
    assert pitch == 29


def test_geometry_row_always_fits_the_panel():
    for cap in range(5, 26):
        pitch, pill, x0 = model.slot_geometry(cap)
        row_w = (cap - 1) * pitch + pill
        assert x0 >= 8
        assert x0 + row_w <= 288, "capacity %d overflows" % cap


def test_geometry_row_is_centred():
    pitch, pill, x0 = model.slot_geometry(13)
    row_w = 12 * pitch + pill
    assert abs((x0 - 8) - (280 - row_w - (x0 - 8))) <= 1


def test_broken_bikes_occupy_docks():
    # GBFS identity, verified across all 86 live stations:
    #   available + disabled + docks_open + docks_disabled == capacity
    # A disabled bike is PRESENT and occupies a dock, so it must not render
    # as an open one.
    s = model.slot_states(13, ebikes=1, classics=0, broken_docks=0, broken_bikes=1)
    assert len(s) == 13
    assert s.count(model.SLOT_EBIKE) == 1
    assert s.count(model.SLOT_BROKEN_BIKE) == 1
    assert s.count(model.SLOT_OPEN) == 11  # not 12


def test_broken_bike_is_distinct_from_broken_dock():
    s = model.slot_states(10, ebikes=0, classics=0, broken_docks=2, broken_bikes=3)
    assert s.count(model.SLOT_BROKEN_BIKE) == 3
    assert s.count(model.SLOT_BROKEN_DOCK) == 2
    assert s.count(model.SLOT_OPEN) == 5
    assert model.SLOT_BROKEN_BIKE != model.SLOT_BROKEN_DOCK


def test_broken_bikes_default_to_zero_for_back_compat():
    assert model.slot_states(5, 1, 1, 0) == model.slot_states(5, 1, 1, 0, 0)


def test_row_matches_the_gbfs_capacity_identity():
    # Whatever the feed reports, the row must have exactly `capacity` slots
    # and never invent an open dock.
    for avail, disabled, bad_docks, cap in (
        (1, 1, 0, 13), (0, 1, 0, 13), (2, 1, 0, 11), (1, 1, 0, 15), (5, 2, 3, 20),
    ):
        s = model.slot_states(cap, avail, 0, bad_docks, disabled)
        assert len(s) == cap
        expected_open = cap - avail - disabled - bad_docks
        assert s.count(model.SLOT_OPEN) == expected_open

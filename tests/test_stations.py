import stations


def test_total_capacity_matches_the_table():
    # Asserted against the table itself, not a snapshot: CapMetro added two
    # stations (84 -> 86) as the fleet returned, and a hardcoded count turns
    # every real-world change into a spurious test failure.
    assert stations.TOTAL_CAPACITY == sum(
        s[stations.S_CAP] for s in stations.STATIONS.values()
    )


def test_station_table_is_a_plausible_size():
    assert 50 < len(stations.STATIONS) < 200


def test_stations_are_sorted_nearest_first():
    # nearest_with_bikes relies on this to stop early instead of sorting.
    dists = [s[stations.S_DIST] for s in stations.STATIONS.values()]
    assert dists == sorted(dists)


def test_home_station_fields():
    s = stations.STATIONS[stations.HOME_ID]
    assert stations.HOME_ID == "14"
    assert s[stations.S_NAME] == "W 26th/Nueces"
    assert s[stations.S_CAP] == 13
    assert s[stations.S_ADDR] == "2600 Nueces Street"
    assert s[stations.S_DIST] == 0


def test_neighbor_station_fields():
    s = stations.STATIONS[stations.NEIGHBOR_ID]
    assert stations.NEIGHBOR_ID == "44"
    assert s[stations.S_NAME] == "Dean Keeton/Whitis"
    assert s[stations.S_CAP] == 19
    assert 250 <= s[stations.S_DIST] <= 265


def test_distances_are_precomputed_ints():
    assert all(isinstance(s[stations.S_DIST], int) for s in stations.STATIONS.values())


def test_vehicle_type_sets():
    assert stations.EBIKE_TYPES == frozenset(("ASTRO", "BOOST", "COSMO", "EFIT"))
    assert "CHLOE" not in stations.EBIKE_TYPES
    assert "CHLOE" not in stations.CLASSIC_TYPES


def test_no_hardware_imports():
    src = open("stations.py").read()
    for banned in ("displayio", "import board", "neopixel", "import wifi"):
        assert banned not in src

import json
import os

FIXTURES = [
    "outage", "busy", "full", "broken_docks",
    "partial_recovery", "single_bike", "malformed",
]


def load(name):
    with open(os.path.join("fixtures", name + ".json")) as f:
        return json.load(f)


def test_all_fixtures_exist_and_parse():
    for name in FIXTURES:
        d = load(name)
        assert "data" in d and "stations" in d["data"]
        assert "last_updated" in d


def test_outage_has_no_bikes_anywhere():
    sts = load("outage")["data"]["stations"]
    assert len(sts) == 84
    assert all(s["num_vehicles_available"] == 0 for s in sts)
    assert all(not s["is_renting"] for s in sts)


def test_busy_home_station_has_mixed_types():
    home = next(s for s in load("busy")["data"]["stations"] if s["station_id"] == "14")
    assert home["num_vehicles_available"] == 3
    kinds = {v["vehicle_type_id"]: v["count"] for v in home["vehicle_types_available"]}
    assert kinds["EFIT"] == 2
    assert kinds["FIT"] == 1
    assert home["is_renting"] is True


def test_full_station_has_no_open_docks():
    home = next(s for s in load("full")["data"]["stations"] if s["station_id"] == "14")
    assert home["num_docks_available"] == 0
    assert home["num_vehicles_available"] == 13


def test_broken_docks_fixture():
    home = next(
        s for s in load("broken_docks")["data"]["stations"] if s["station_id"] == "14"
    )
    assert home["num_docks_disabled"] == 3
    assert home["num_vehicles_disabled"] == 2


def test_single_bike_is_one_classic():
    home = next(
        s for s in load("single_bike")["data"]["stations"] if s["station_id"] == "14"
    )
    assert home["num_vehicles_available"] == 1
    kinds = {v["vehicle_type_id"]: v["count"] for v in home["vehicle_types_available"]}
    assert kinds.get("FIT") == 1
    assert kinds.get("EFIT", 0) == 0


def test_partial_recovery_has_some_bikes():
    sts = load("partial_recovery")["data"]["stations"]
    total = sum(s["num_vehicles_available"] for s in sts)
    assert total > 0
    assert any(s["is_renting"] for s in sts)
    assert any(not s["is_renting"] for s in sts)


def test_malformed_is_still_valid_json_but_has_bad_records():
    sts = load("malformed")["data"]["stations"]
    assert any("num_vehicles_available" not in s for s in sts)

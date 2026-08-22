import json

import model
import stations


def load(name):
    with open("fixtures/%s.json" % name) as f:
        return json.load(f)


def test_station_vm_from_busy_fixture():
    recs = model.index_records(load("busy"))
    vm = model.station_vm("14", recs["14"])
    assert vm["name"] == "W 26th/Nueces"
    assert vm["address"] == "2600 Nueces Street"
    assert vm["capacity"] == 13
    assert vm["bikes"] == 3
    assert vm["ebikes"] == 2
    assert vm["classics"] == 1
    assert vm["docks_broken"] == 1
    assert vm["status"] == model.STATUS_OPEN
    assert len(vm["slots"]) == 13


def test_station_vm_address_omitted_when_same_as_name():
    recs = model.index_records(load("busy"))
    vm = model.station_vm("44", recs["44"])
    assert vm["name"] == "Dean Keeton/Whitis"
    assert vm["address"] == ""


def test_station_vm_from_outage_fixture():
    recs = model.index_records(load("outage"))
    vm = model.station_vm("14", recs["14"])
    assert vm["bikes"] == 0
    assert vm["status"] == model.STATUS_RETURNS_ONLY
    assert set(vm["slots"]) == {model.SLOT_OPEN}


def test_station_vm_tolerates_missing_fields():
    vm = model.station_vm("14", {"station_id": "14"})
    assert vm["bikes"] == 0
    assert vm["capacity"] == 13
    assert vm["status"] == model.STATUS_OFFLINE


def test_system_vm_detects_outage():
    sysvm = model.system_vm(model.index_records(load("outage")))
    assert sysvm["outage"] is True
    assert sysvm["total_bikes"] == 0
    assert sysvm["renting_count"] == 0
    assert sysvm["station_count"] == len(model.index_records(load("outage")))
    assert sysvm["total_capacity"] == stations.TOTAL_CAPACITY


def test_system_vm_no_outage_during_partial_recovery():
    sysvm = model.system_vm(model.index_records(load("partial_recovery")))
    assert sysvm["outage"] is False
    assert sysvm["total_bikes"] > 0
    assert 0 < sysvm["renting_count"] < sysvm["station_count"]


def test_system_vm_counts_broken_docks():
    sysvm = model.system_vm(model.index_records(load("broken_docks")))
    assert sysvm["broken_docks"] >= 3


def test_malformed_records_are_skipped_not_fatal():
    recs = model.index_records(load("malformed"))
    sysvm = model.system_vm(recs)
    assert sysvm["station_count"] == len(recs)
    assert isinstance(sysvm["total_bikes"], int)


def test_vm_exposes_bikes_present_separately_from_rentable():
    # Station 14 on 2026-08-22: 0 rentable, 1 broken, 12 open, capacity 13.
    vm = model.station_vm("14", {
        "station_id": "14",
        "num_vehicles_available": 0,
        "num_vehicles_disabled": 1,
        "num_docks_available": 12,
        "num_docks_disabled": 0,
        "is_installed": True, "is_renting": True, "is_returning": True,
        "vehicle_types_available": [],
    })
    assert vm["bikes"] == 0           # rentable
    assert vm["broken_bikes"] == 1
    assert vm["bikes_present"] == 1   # physically in the rack
    assert vm["slots"].count(model.SLOT_BROKEN_BIKE) == 1
    assert vm["slots"].count(model.SLOT_OPEN) == 12


def test_one_rentable_ebike_plus_one_broken_is_two_bikes():
    vm = model.station_vm("14", {
        "station_id": "14",
        "num_vehicles_available": 1,
        "num_vehicles_disabled": 1,
        "num_docks_available": 11,
        "num_docks_disabled": 0,
        "is_installed": True, "is_renting": True, "is_returning": True,
        "vehicle_types_available": [{"vehicle_type_id": "EFIT", "count": 1}],
    })
    assert (vm["ebikes"], vm["broken_bikes"], vm["bikes_present"]) == (1, 1, 2)

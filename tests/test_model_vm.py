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
    assert sysvm["station_count"] == 84
    assert sysvm["total_capacity"] == stations.TOTAL_CAPACITY


def test_system_vm_no_outage_during_partial_recovery():
    sysvm = model.system_vm(model.index_records(load("partial_recovery")))
    assert sysvm["outage"] is False
    assert sysvm["total_bikes"] > 0
    assert 0 < sysvm["renting_count"] < 84


def test_system_vm_counts_broken_docks():
    sysvm = model.system_vm(model.index_records(load("broken_docks")))
    assert sysvm["broken_docks"] >= 3


def test_malformed_records_are_skipped_not_fatal():
    sysvm = model.system_vm(model.index_records(load("malformed")))
    assert sysvm["station_count"] == 84
    assert isinstance(sysvm["total_bikes"], int)

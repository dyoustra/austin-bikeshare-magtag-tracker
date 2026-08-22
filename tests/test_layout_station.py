import json

import layout
import model
from tests.test_layout_primitives import in_bounds


def vms(fixture="busy", sid="14"):
    recs = model.index_records(json.load(open("fixtures/%s.json" % fixture)))
    return model.station_vm(sid, recs.get(sid)), model.system_vm(recs)


def texts(cmds):
    return " | ".join(c[3] for c in cmds if c[0] == "text")


def test_glance_shows_name_count_and_ebikes():
    vm, sysvm = vms()
    cmds = layout.screen_glance(vm, sysvm, (2, 20), "7:31pm", "A again ›", False)
    t = texts(cmds)
    assert "W 26th/Nueces" in t
    assert "3 / 13" in t
    assert "2 e-bike" in t
    assert "7:31pm" in t
    assert in_bounds(cmds)


def test_glance_omits_delta_when_none():
    vm, sysvm = vms()
    assert "in 20m" not in texts(
        layout.screen_glance(vm, sysvm, None, "7:31pm", "", False)
    )


def test_glance_renders_up_and_down_deltas():
    vm, sysvm = vms()
    assert "%s2 in 20m" % layout.UP in texts(
        layout.screen_glance(vm, sysvm, (2, 20), "7:31pm", "", False)
    )
    assert "%s3 in 15m" % layout.DOWN in texts(
        layout.screen_glance(vm, sysvm, (-3, 15), "7:31pm", "", False)
    )


def test_glance_shows_derived_outage_banner():
    vm, sysvm = vms("outage")
    t = texts(layout.screen_glance(vm, sysvm, None, "7:31pm", "", False))
    assert "0 bikes at all %d stations" % sysvm["station_count"] in t
    assert "system-wide outage" in t


def test_glance_shows_offline_marker():
    vm, sysvm = vms()
    assert "offline 12m" in texts(
        layout.screen_glance(vm, sysvm, None, "7:31pm", "", 12)
    )


def test_glance_truncates_a_long_station_name():
    vm, sysvm = vms()
    vm["name"] = "E 12th/San Jacinto @ State Capitol Visitors G"
    cmds = layout.screen_glance(vm, sysvm, None, "7:31pm", "", False)
    assert in_bounds(cmds)
    assert model.ELLIPSIS in texts(cmds)


def test_detail_shows_every_field():
    vm, sysvm = vms("broken_docks")
    t = texts(layout.screen_detail(vm, (2, 20), "7:31pm", False))
    assert "1 e-bike" in t
    assert "3 classic" in t
    assert "2 broken bike" in t
    assert "3 broken docks" in t
    assert "4 docks open" in t
    assert "%s2 in 20m" % layout.UP in t


def test_detail_omits_open_status_word():
    # OPEN is the unremarkable default and is deliberately not printed.
    vm, sysvm = vms("busy")
    assert vm["status"] == model.STATUS_OPEN
    cmds = layout.screen_detail(vm, None, "7:31pm", False)
    assert "OPEN" not in texts(cmds)
    assert in_bounds(cmds)


def test_detail_shows_non_open_status_word():
    vm, sysvm = vms("outage")
    assert vm["status"] == model.STATUS_RETURNS_ONLY
    assert "RETURNS ONLY" in texts(layout.screen_detail(vm, None, "7:31pm", False))


def test_detail_omits_address_when_blank():
    vm, sysvm = vms("busy", sid="44")
    assert vm["address"] == ""
    assert in_bounds(layout.screen_detail(vm, None, "7:31pm", False))


def test_both_screens_stay_in_bounds_for_every_fixture():
    for f in ("outage", "busy", "full", "broken_docks", "single_bike"):
        vm, sysvm = vms(f)
        assert in_bounds(layout.screen_glance(vm, sysvm, (2, 20), "7:31pm", "x", 5))
        assert in_bounds(layout.screen_detail(vm, (2, 20), "7:31pm", 5))


def test_pluralisation_puts_the_noun_last():
    # "dock broken" would pluralise to "0 dock brokens".
    vm, sysvm = vms("broken_docks")
    t = texts(layout.screen_detail(vm, None, "7:31pm", False))
    assert "brokens" not in t
    assert "3 broken docks" in t


def test_singular_forms():
    vm, sysvm = vms("busy")
    vm.update(docks_broken=1, broken_bikes=1, ebikes=1, classics=0, bikes=1)
    t = texts(layout.screen_detail(vm, None, "7:31pm", False))
    assert "1 e-bike" in t and "1 e-bikes" not in t
    assert "1 broken dock" in t and "1 broken docks" not in t


def test_glance_shows_both_types_when_mixed():
    vm, sysvm = vms("busy")
    t = texts(layout.screen_glance(vm, sysvm, None, "7:31pm", "", False))
    assert "2 e-bikes + 1 classic" in t


def test_outage_glance_still_shows_freshness():
    # Without this, "system is down" and "this device stopped fetching" look
    # identical -- and the outage screen is what shows for months.
    vm, sysvm = vms("outage")
    assert "7:31pm" in texts(
        layout.screen_glance(vm, sysvm, None, "7:31pm", "", False)
    )


def test_outage_glance_shows_offline_marker():
    vm, sysvm = vms("outage")
    assert "offline 14m" in texts(
        layout.screen_glance(vm, sysvm, None, "7:31pm", "", 14)
    )

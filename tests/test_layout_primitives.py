import json

import layout
import model


def home_vm(fixture="busy"):
    recs = model.index_records(json.load(open("fixtures/%s.json" % fixture)))
    return model.station_vm("14", recs["14"])


def in_bounds(cmds):
    for c in cmds:
        if c[0] in ("rect", "frame"):
            _, x, y, w, h, _ = c
            assert x >= 0 and y >= 0, c
            assert x + w <= layout.WIDTH, c
            assert y + h <= layout.HEIGHT, c
        elif c[0] == "text":
            _, x, y, s, scale, _ = c
            assert x >= 0 and y >= 0, c
            assert x + layout.text_width(s, scale) <= layout.WIDTH, c
        elif c[0] == "line":
            _, x0, y0, x1, y1, _ = c
            assert 0 <= x0 <= layout.WIDTH and 0 <= x1 <= layout.WIDTH, c
            assert 0 <= y0 <= layout.HEIGHT and 0 <= y1 <= layout.HEIGHT, c
    return True


def test_text_width_is_six_px_per_char_per_scale():
    assert layout.text_width("abc", 1) == 18
    assert layout.text_width("abc", 3) == 54
    assert layout.text_width("", 2) == 0


def test_slot_row_emits_one_shape_per_slot():
    vm = home_vm()
    cmds = layout.slot_row(vm, y=40, height=28)
    shapes = [c for c in cmds if c[0] in ("rect", "frame")]
    assert len(shapes) >= vm["capacity"]


def test_slot_row_uses_distinct_greys_for_ebike_and_classic():
    vm = home_vm()
    cmds = layout.slot_row(vm, y=40, height=28)
    fills = [c[5] for c in cmds if c[0] == "rect"]
    assert layout.BLACK in fills   # e-bike
    assert layout.MID in fills     # classic


def test_broken_dock_draws_a_slash():
    vm = home_vm("broken_docks")
    cmds = layout.slot_row(vm, y=40, height=28)
    assert any(c[0] == "line" for c in cmds)


def test_empty_station_row_has_no_filled_pills():
    vm = home_vm("outage")
    cmds = layout.slot_row(vm, y=40, height=28)
    assert not [c for c in cmds if c[0] == "rect" and c[5] in (layout.BLACK, layout.MID)]
    assert len([c for c in cmds if c[0] == "frame"]) == 13


def test_slot_row_stays_in_bounds_for_every_capacity():
    import stations
    for sid, meta in stations.STATIONS.items():
        cap = meta[stations.S_CAP]
        vm = {"capacity": cap, "slots": model.slot_states(cap, 1, 1, 1)}
        assert in_bounds(layout.slot_row(vm, y=40, height=28))


def test_footer_places_right_text_flush_right():
    cmds = layout.footer("left", "right", y=118)
    texts = [c for c in cmds if c[0] == "text"]
    assert len(texts) == 2
    right = [c for c in texts if c[3] == "right"][0]
    assert right[1] + layout.text_width("right", right[4]) <= layout.WIDTH - 4

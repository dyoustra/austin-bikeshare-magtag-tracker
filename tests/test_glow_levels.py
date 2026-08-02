import glow


def test_four_brightness_levels():
    assert glow.BRIGHTNESS_LEVELS == (0.0, 0.10, 0.35, 1.0)


def test_next_level_wraps():
    assert glow.next_level(0) == 1
    assert glow.next_level(2) == 3
    assert glow.next_level(3) == 0


def test_read_level_defaults_when_magic_absent():
    assert glow.read_level(bytearray([0x00, 0x02])) == 1
    assert glow.read_level(bytearray([0xFF, 0xFF])) == 1


def test_read_level_honours_stored_value():
    assert glow.read_level(bytearray([glow.MAGIC, 3])) == 3


def test_read_level_rejects_out_of_range():
    assert glow.read_level(bytearray([glow.MAGIC, 9])) == 1


def test_write_then_read_round_trips():
    nvm = bytearray(8)
    glow.write_level(nvm, 2)
    assert glow.read_level(nvm) == 2


def test_read_level_handles_missing_nvm():
    assert glow.read_level(None) == 1


def test_pulse_scale_oscillates_within_range():
    vals = [glow.motion_scale("pulse", t) for t in range(0, 10)]
    assert all(0.0 <= v <= 1.0 for v in vals)
    assert max(vals) - min(vals) > 0.2


def test_steady_scale_is_always_one():
    assert all(glow.motion_scale("steady", t) == 1.0 for t in range(5))


def test_every_glow_state_has_a_colour():
    import model
    for name in (model.GLOW_OUTAGE, model.GLOW_CLOSED, model.GLOW_EMPTY,
                 model.GLOW_EBIKE, model.GLOW_LAST, model.GLOW_CLASSIC):
        rgb = model.GLOW_COLORS[name]
        assert len(rgb) == 3
        assert all(0 <= v <= 255 for v in rgb)

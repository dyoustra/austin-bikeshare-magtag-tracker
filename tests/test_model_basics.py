import model


def test_classify_splits_ebikes_from_classics():
    types = [
        {"vehicle_type_id": "EFIT", "count": 2},
        {"vehicle_type_id": "BOOST", "count": 1},
        {"vehicle_type_id": "FIT", "count": 3},
    ]
    assert model.classify_vehicles(types) == (3, 3)


def test_classify_excludes_scooters():
    types = [
        {"vehicle_type_id": "FIT", "count": 2},
        {"vehicle_type_id": "CHLOE", "count": 5},
    ]
    assert model.classify_vehicles(types) == (0, 2)


def test_unknown_vehicle_type_degrades_to_classic():
    types = [{"vehicle_type_id": "WHATEVER_2027", "count": 4}]
    assert model.classify_vehicles(types) == (0, 4)


def test_classify_handles_empty_and_missing():
    assert model.classify_vehicles([]) == (0, 0)
    assert model.classify_vehicles(None) == (0, 0)


def test_status_word_all_combinations():
    assert model.status_word(True, True, True) == model.STATUS_OPEN
    assert model.status_word(True, False, True) == model.STATUS_RETURNS_ONLY
    assert model.status_word(True, True, False) == model.STATUS_RENTALS_ONLY
    assert model.status_word(True, False, False) == model.STATUS_CLOSED
    assert model.status_word(False, True, True) == model.STATUS_OFFLINE
    assert model.status_word(False, False, False) == model.STATUS_OFFLINE


def test_is_lending():
    assert model.is_lending(model.STATUS_OPEN)
    assert model.is_lending(model.STATUS_RENTALS_ONLY)
    assert not model.is_lending(model.STATUS_RETURNS_ONLY)
    assert not model.is_lending(model.STATUS_CLOSED)
    assert not model.is_lending(model.STATUS_OFFLINE)


def test_truncate_shortens_with_ellipsis():
    name = "E 12th/San Jacinto @ State Capitol Visitors G"
    assert model.truncate(name, 24) == "E 12th/San Jacinto @ S.."
    assert len(model.truncate(name, 24)) == 24


def test_all_display_strings_are_ascii():
    # terminalio.FONT has no glyph for most non-ASCII codepoints and renders
    # them as blanks. The host preview font DOES have them, so a non-ASCII
    # string looks fine in a PNG and disappears on the panel.
    import layout
    for value in (model.ELLIPSIS, layout.EBIKE_MARK, layout.UP, layout.DOWN,
                  layout.CHEVRON):
        assert value.isascii(), repr(value)


def test_truncate_leaves_short_text_alone():
    assert model.truncate("W 26th/Nueces", 24) == "W 26th/Nueces"


def test_truncate_at_exact_limit_is_unchanged():
    assert model.truncate("x" * 24, 24) == "x" * 24


def test_truncate_handles_empty():
    assert model.truncate("", 10) == ""

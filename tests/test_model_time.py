import model


def test_parse_iso_variants():
    assert model.parse_iso_utc("2026-08-02T00:56:36Z") == (2026, 8, 2, 0, 56, 36)
    assert model.parse_iso_utc("2026-08-02T00:54:16.035Z") == (2026, 8, 2, 0, 54, 16)


def test_dst_summer_and_winter():
    assert model.is_us_dst(2026, 8, 2, 0) is True
    assert model.is_us_dst(2026, 1, 15, 12) is False


def test_dst_spring_forward_boundary():
    # 2026: DST starts Sunday 8 March.
    assert model.is_us_dst(2026, 3, 7, 12) is False
    assert model.is_us_dst(2026, 3, 9, 12) is True


def test_dst_fall_back_boundary():
    # 2026: DST ends Sunday 1 November.
    assert model.is_us_dst(2026, 10, 31, 12) is True
    assert model.is_us_dst(2026, 11, 2, 12) is False


def test_format_converts_utc_to_central_summer():
    # 00:56 UTC on 2 Aug is 19:56 CDT on 1 Aug (UTC-5).
    assert model.format_local_time("2026-08-02T00:56:36Z") == "7:56pm"


def test_format_converts_utc_to_central_winter():
    # 18:05 UTC in January is 12:05 CST (UTC-6).
    assert model.format_local_time("2026-01-15T18:05:00Z") == "12:05pm"


def test_format_midnight_and_noon():
    assert model.format_local_time("2026-08-02T05:00:00Z") == "12:00am"
    assert model.format_local_time("2026-08-02T17:00:00Z") == "12:00pm"


def test_format_handles_garbage():
    assert model.format_local_time("not-a-time") == "--:--"
    assert model.format_local_time(None) == "--:--"

import model


def test_no_delta_without_enough_history():
    t = model.DeltaTracker()
    t.record("14", 1, now=0)
    t.record("14", 3, now=60)
    assert t.delta("14", now=60) is None


def test_delta_after_minimum_history():
    t = model.DeltaTracker()
    t.record("14", 1, now=0)
    t.record("14", 3, now=600)
    assert t.delta("14", now=600) == (2, 10)


def test_negative_delta():
    t = model.DeltaTracker()
    t.record("14", 5, now=0)
    t.record("14", 2, now=900)
    assert t.delta("14", now=900) == (-3, 15)


def test_zero_delta_is_suppressed():
    t = model.DeltaTracker()
    t.record("14", 4, now=0)
    t.record("14", 4, now=900)
    assert t.delta("14", now=900) is None


def test_samples_outside_window_are_dropped():
    t = model.DeltaTracker(window_s=1800)
    t.record("14", 1, now=0)
    t.record("14", 9, now=1500)
    t.record("14", 9, now=3600)
    # The now=0 sample has aged out; oldest in window is now=1500.
    assert t.delta("14", now=3600) is None


def test_unknown_station_returns_none():
    assert model.DeltaTracker().delta("99", now=0) is None


def test_stations_are_tracked_independently():
    t = model.DeltaTracker()
    t.record("14", 1, now=0)
    t.record("44", 8, now=0)
    t.record("14", 4, now=600)
    t.record("44", 6, now=600)
    assert t.delta("14", now=600) == (3, 10)
    assert t.delta("44", now=600) == (-2, 10)

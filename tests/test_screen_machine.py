import model


def test_starts_on_home_glance():
    m = model.ScreenMachine()
    assert m.current == ("A", 0)


def test_second_press_of_same_button_goes_to_detail():
    m = model.ScreenMachine()
    m.press("A", now=1)
    assert m.current == ("A", 1)


def test_third_press_returns_to_glance():
    m = model.ScreenMachine()
    m.press("A", now=1)
    m.press("A", now=2)
    assert m.current == ("A", 0)


def test_switching_button_resets_depth():
    m = model.ScreenMachine()
    m.press("A", now=1)
    m.press("B", now=2)
    assert m.current == ("B", 0)


def test_d_cycles_three_screens():
    m = model.ScreenMachine()
    m.press("D", now=1)
    assert m.current == ("D", 0)
    m.press("D", now=2)
    assert m.current == ("D", 1)
    m.press("D", now=3)
    assert m.current == ("D", 2)
    m.press("D", now=4)
    assert m.current == ("D", 0)


def test_c_never_changes_the_screen():
    m = model.ScreenMachine()
    m.press("D", now=1)
    before = m.current
    assert m.press("C", now=2) is False
    assert m.current == before


def test_idle_returns_home_after_ten_minutes():
    m = model.ScreenMachine()
    m.press("D", now=100)
    assert m.tick(now=100 + 599) is False
    assert m.current == ("D", 0)
    assert m.tick(now=100 + 601) is True
    assert m.current == ("A", 0)


def test_idle_does_not_fire_when_already_home():
    m = model.ScreenMachine()
    assert m.tick(now=10_000) is False

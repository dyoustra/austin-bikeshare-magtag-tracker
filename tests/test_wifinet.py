import wifinet


def env(mapping):
    return lambda key: mapping.get(key)


class FakeNetwork:
    def __init__(self, ssid):
        self.ssid = ssid


class FakeRadio:
    """Stands in for wifi.radio. Records what was attempted."""

    def __init__(self, joinable=(), visible=None, scan_raises=False,
                 connect_raises=None):
        self.joinable = set(joinable)
        self.visible = visible
        self.scan_raises = scan_raises
        self.connect_raises = connect_raises
        self.connected = False
        self.attempts = []
        self.scans = 0
        self.stopped = 0

    def start_scanning_networks(self):
        self.scans += 1
        if self.scan_raises:
            raise RuntimeError("scan failed")
        return [FakeNetwork(s) for s in (self.visible or ())]

    def stop_scanning_networks(self):
        self.stopped += 1

    def connect(self, ssid, password, timeout=None):
        self.attempts.append(ssid)
        if self.connect_raises:
            raise self.connect_raises
        if ssid in self.joinable:
            self.connected = True
        else:
            raise ConnectionError("cannot connect to %s" % ssid)


# ---------------------------------------------------------------- config

def test_reads_the_primary_network():
    nets = wifinet.configured_networks(env({
        "CIRCUITPY_WIFI_SSID": "Home",
        "CIRCUITPY_WIFI_PASSWORD": "pw1",
    }))
    assert nets == [("Home", "pw1")]


def test_reads_additional_networks_in_order():
    nets = wifinet.configured_networks(env({
        "CIRCUITPY_WIFI_SSID": "Home",
        "CIRCUITPY_WIFI_PASSWORD": "pw1",
        "WIFI_SSID_2": "Apartment",
        "WIFI_PASSWORD_2": "pw2",
        "WIFI_SSID_3": "Hotspot",
        "WIFI_PASSWORD_3": "pw3",
    }))
    assert nets == [("Home", "pw1"), ("Apartment", "pw2"), ("Hotspot", "pw3")]


def test_skips_gaps_in_the_numbering():
    nets = wifinet.configured_networks(env({
        "CIRCUITPY_WIFI_SSID": "Home",
        "CIRCUITPY_WIFI_PASSWORD": "pw1",
        "WIFI_SSID_4": "Fourth",
        "WIFI_PASSWORD_4": "pw4",
    }))
    assert nets == [("Home", "pw1"), ("Fourth", "pw4")]


def test_open_network_needs_no_password():
    nets = wifinet.configured_networks(env({"WIFI_SSID_2": "Library"}))
    assert nets == [("Library", "")]


def test_no_configuration_yields_nothing():
    assert wifinet.configured_networks(env({})) == []


# ------------------------------------------------------------ prioritise

def test_prioritise_keeps_only_networks_in_range():
    configured = [("Home", "a"), ("Apartment", "b"), ("Hotspot", "c")]
    assert wifinet.prioritise(configured, ["Apartment", "Neighbour"]) == [
        ("Apartment", "b")
    ]


def test_prioritise_preserves_configured_order_not_scan_order():
    configured = [("Home", "a"), ("Apartment", "b")]
    assert wifinet.prioritise(configured, ["Apartment", "Home"]) == configured


def test_prioritise_falls_back_when_scan_is_empty():
    # An empty scan means the scan failed, not that the air is silent.
    # Trying everything beats refusing to connect.
    configured = [("Home", "a"), ("Apartment", "b")]
    assert wifinet.prioritise(configured, []) == configured


def test_prioritise_falls_back_when_nothing_configured_is_visible():
    configured = [("Home", "a")]
    assert wifinet.prioritise(configured, ["SomeoneElse"]) == configured


# --------------------------------------------------------------- connect

def test_connects_to_the_first_reachable_network():
    radio = FakeRadio(joinable={"Apartment"}, visible=["Apartment"])
    got = wifinet.ensure_connected(
        radio, [("Home", "a"), ("Apartment", "b")]
    )
    assert got == "Apartment"
    assert radio.connected


def test_skips_out_of_range_networks_without_attempting_them():
    # Each blind attempt costs a multi-second timeout.
    radio = FakeRadio(joinable={"Hotspot"}, visible=["Hotspot"])
    wifinet.ensure_connected(
        radio, [("Home", "a"), ("Apartment", "b"), ("Hotspot", "c")]
    )
    assert radio.attempts == ["Hotspot"]


def test_tries_the_next_network_when_one_fails():
    radio = FakeRadio(joinable={"Apartment"}, visible=["Home", "Apartment"])
    got = wifinet.ensure_connected(
        radio, [("Home", "wrong-pw"), ("Apartment", "b")]
    )
    assert got == "Apartment"
    assert radio.attempts == ["Home", "Apartment"]


def test_returns_none_when_nothing_connects():
    radio = FakeRadio(joinable=set(), visible=["Home"])
    assert wifinet.ensure_connected(radio, [("Home", "a")]) is None


def test_already_connected_is_a_no_op():
    radio = FakeRadio()
    radio.connected = True
    assert wifinet.ensure_connected(radio, [("Home", "a")]) == wifinet.ALREADY
    assert radio.attempts == []
    assert radio.scans == 0


def test_survives_a_failing_scan():
    radio = FakeRadio(joinable={"Home"}, scan_raises=True)
    assert wifinet.ensure_connected(radio, [("Home", "a")]) == "Home"


def test_scan_is_always_stopped_even_when_it_raises():
    radio = FakeRadio(scan_raises=True)
    wifinet.scan_ssids(radio)
    assert radio.stopped == 1


def test_no_exception_escapes_ensure_connected():
    for exc in (OSError("x"), RuntimeError("x"), MemoryError("x"),
                Exception("future library error")):
        radio = FakeRadio(visible=["Home"], connect_raises=exc)
        assert wifinet.ensure_connected(radio, [("Home", "a")]) is None


def test_empty_config_returns_none_without_touching_the_radio():
    radio = FakeRadio()
    assert wifinet.ensure_connected(radio, []) is None
    assert radio.scans == 0

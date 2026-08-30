"""Multi-network WiFi selection and reconnection.

CircuitPython's settings.toml holds exactly ONE network -- it reads
CIRCUITPY_WIFI_SSID / CIRCUITPY_WIFI_PASSWORD at boot and connects before
main.py runs. There is no list form. But os.getenv() can read arbitrary
custom keys from the same file, so extra networks live under
WIFI_SSID_2..N and are joined from code when the primary is unreachable.

The radio is passed in rather than imported, so every path here is
host-testable with a fake. Nothing in this module imports `wifi`.
"""

MAX_NETWORKS = 5
CONNECT_TIMEOUT = 10

# Distinguishes "already had a connection" from "just joined <ssid>", so the
# caller can log a join without logging every idle check.
ALREADY = True


def configured_networks(getenv):
    """Read [(ssid, password)] from settings.toml, in priority order.

    The primary pair keeps CircuitPython's own key names so the boot-time
    auto-connect still works untouched -- this module only takes over when
    that connection is absent or lost.
    """
    out = []
    primary = getenv("CIRCUITPY_WIFI_SSID")
    if primary:
        out.append((primary, getenv("CIRCUITPY_WIFI_PASSWORD") or ""))
    for i in range(2, MAX_NETWORKS + 1):
        ssid = getenv("WIFI_SSID_%d" % i)
        if ssid:
            out.append((ssid, getenv("WIFI_PASSWORD_%d" % i) or ""))
    return out


def scan_ssids(radio):
    """Visible SSIDs, or [] if scanning fails. Never raises."""
    found = []
    try:
        for net in radio.start_scanning_networks():
            found.append(net.ssid)
    except Exception:
        return []
    finally:
        try:
            radio.stop_scanning_networks()
        except Exception:
            pass
    return found


def prioritise(configured, visible):
    """Configured networks that are actually in range, in configured order.

    Attempting an absent SSID costs a full connect timeout each, so a scan
    first makes recovery seconds rather than a minute. An empty scan means
    the scan itself failed, not that the air is silent -- fall back to
    trying everything rather than refusing to connect.
    """
    if not visible:
        return list(configured)
    in_range = set(visible)
    matches = [n for n in configured if n[0] in in_range]
    return matches or list(configured)


def ensure_connected(radio, networks, timeout=CONNECT_TIMEOUT, log=None):
    """Join the first reachable configured network.

    Returns ALREADY if the radio was already up, the SSID on a fresh join,
    or None if nothing worked. Never raises -- this runs on an unattended
    device, where an exception means a blank screen until someone notices.
    """
    try:
        if radio.connected:
            return ALREADY
    except Exception:
        pass

    if not networks:
        return None

    for ssid, password in prioritise(networks, scan_ssids(radio)):
        try:
            radio.connect(ssid, password, timeout=timeout)
            if radio.connected:
                if log:
                    log("wifi: joined %s" % ssid)
                return ssid
        except Exception as exc:
            if log:
                log("wifi: %s failed (%s)" % (ssid, exc))
    return None

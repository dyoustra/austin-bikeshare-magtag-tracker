"""Pure decision logic for the bikeshare display.

MUST NOT import displayio, board, neopixel, wifi, or microcontroller --
everything here runs unmodified on the host so it can be unit-tested.
"""

import stations

# --------------------------------------------------------------------------
# Station status
# --------------------------------------------------------------------------

STATUS_OPEN = "OPEN"
STATUS_RETURNS_ONLY = "RETURNS ONLY"
STATUS_RENTALS_ONLY = "RENTALS ONLY"
STATUS_CLOSED = "CLOSED"
STATUS_OFFLINE = "OFFLINE"

_LENDING = (STATUS_OPEN, STATUS_RENTALS_ONLY)


def classify_vehicles(types_available):
    """Split a vehicle_types_available list into (ebikes, classics).

    Unknown type IDs count as classic rather than raising, so a new bike
    model appearing in the feed degrades gracefully instead of crashing
    a device sitting on a shelf.
    """
    ebikes = classics = 0
    for entry in types_available or ():
        tid = entry.get("vehicle_type_id")
        count = entry.get("count") or 0
        if tid in stations.EBIKE_TYPES:
            ebikes += count
        elif tid in stations.CLASSIC_TYPES:
            classics += count
        elif tid == "CHLOE":
            continue  # scooter, not a bike
        else:
            classics += count
    return ebikes, classics


def status_word(is_installed, is_renting, is_returning):
    if not is_installed:
        return STATUS_OFFLINE
    if is_renting and is_returning:
        return STATUS_OPEN
    if is_renting:
        return STATUS_RENTALS_ONLY
    if is_returning:
        return STATUS_RETURNS_ONLY
    return STATUS_CLOSED


def is_lending(status):
    return status in _LENDING


# ASCII only. terminalio.FONT returns None from get_glyph() for codepoints it
# lacks, so a missing glyph renders as a blank rather than an error. Keeping
# every string ASCII means the panel always shows what the tests assert.
ELLIPSIS = ".."


def truncate(text, limit):
    """Shorten to `limit` characters total, ellipsis included.

    E-ink cannot scroll, so anything too wide must be cut at layout time.
    """
    if not text or len(text) <= limit:
        return text
    return text[: limit - len(ELLIPSIS)] + ELLIPSIS


# --------------------------------------------------------------------------
# Slot row
# --------------------------------------------------------------------------

SLOT_EBIKE, SLOT_CLASSIC, SLOT_OPEN, SLOT_BROKEN = 0, 1, 2, 3
SLOT_BROKEN_BIKE = 4

# Kept for readability at call sites; SLOT_BROKEN means a broken *dock*.
SLOT_BROKEN_DOCK = SLOT_BROKEN

_USABLE = 280
_MARGIN = 8
_MAX_PILL = 24


def slot_states(capacity, ebikes, classics, broken_docks, broken_bikes=0):
    """Build the slot row. Returns one state per physical dock.

    GBFS guarantees, verified across all 86 stations:

        available + disabled + docks_open + docks_disabled == capacity

    so `num_vehicles_disabled` counts bikes that are PRESENT but unrentable,
    each occupying a dock. Omitting them (as this once did) both overstates
    the free docks and hides the broken bike entirely -- the row claimed a
    dock was empty when a dead bike was sitting in it.

    Bike positions are NOT real; GBFS reports counts only. Broken docks are
    a fixed physical property, so they pin to the tail and hold a stable
    place across refreshes instead of shuffling.

    Truncates at `capacity` so an inconsistent feed cannot draw off-panel.
    """
    row = []
    row.extend([SLOT_EBIKE] * ebikes)
    row.extend([SLOT_CLASSIC] * classics)
    row.extend([SLOT_BROKEN_BIKE] * broken_bikes)
    broken = [SLOT_BROKEN_DOCK] * broken_docks
    open_count = capacity - len(row) - len(broken)
    if open_count > 0:
        row.extend([SLOT_OPEN] * open_count)
    row.extend(broken)
    return row[:capacity]


def slot_geometry(capacity):
    """Return (pitch, pill_width, x0) for a centred row of `capacity` slots.

    Without the pill clamp, capacity 5 would yield 51px pills. After
    clamping, pitch is re-tightened so the row stays coherent rather than
    five tiny pills strewn across the panel.
    """
    pitch = _USABLE // capacity
    gap = 5 if pitch >= 18 else 4 if pitch >= 13 else 3
    pill = min(_MAX_PILL, max(6, pitch - gap))
    pitch = min(pitch, pill + gap)
    row_w = (capacity - 1) * pitch + pill
    x0 = _MARGIN + (_USABLE - row_w) // 2
    return pitch, pill, x0


# --------------------------------------------------------------------------
# Time
# --------------------------------------------------------------------------

_DAYS_IN_MONTH = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def parse_iso_utc(s):
    """Parse '2026-08-02T00:56:36Z' or '...T00:54:16.035Z' into a tuple.

    CircuitPython has no datetime module, so this is hand-rolled. The feed
    is always UTC with a trailing Z, so no offset handling is needed.
    """
    return (
        int(s[0:4]), int(s[5:7]), int(s[8:10]),
        int(s[11:13]), int(s[14:16]), int(s[17:19]),
    )


def _weekday(y, m, d):
    """Sakamoto's algorithm. 0 = Sunday."""
    t = (0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4)
    if m < 3:
        y -= 1
    return (y + y // 4 - y // 100 + y // 400 + t[m - 1] + d) % 7


def is_us_dst(y, mon, day, hour):
    """US DST: 02:00 on the 2nd Sunday of March to 02:00 on the 1st Sunday
    of November. Evaluated in local standard time, which is close enough --
    the only error window is one hour, twice a year, on the timestamp label.
    """
    if mon < 3 or mon > 11:
        return False
    if 3 < mon < 11:
        return True
    if mon == 3:
        second_sunday = 1
        while _weekday(y, 3, second_sunday) != 0:
            second_sunday += 1
        second_sunday += 7
        return (day, hour) >= (second_sunday, 2)
    first_sunday = 1
    while _weekday(y, 11, first_sunday) != 0:
        first_sunday += 1
    return (day, hour) < (first_sunday, 2)


def format_local_time(iso):
    """Render a UTC ISO timestamp as America/Chicago wall time, e.g. '7:56pm'.

    The feed's own timestamp is the clock source, so no NTP is needed.
    """
    if not iso:
        return "--:--"
    try:
        y, mon, day, h, mi, _ = parse_iso_utc(iso)
    except (ValueError, TypeError, IndexError):
        return "--:--"
    offset = 5 if is_us_dst(y, mon, day, h) else 6
    h -= offset
    if h < 0:
        h += 24
        day -= 1
        if day < 1:
            mon -= 1
            if mon < 1:
                mon = 12
                y -= 1
            day = _DAYS_IN_MONTH[mon - 1]
            if mon == 2 and (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)):
                day = 29
    suffix = "am" if h < 12 else "pm"
    display = h % 12
    if display == 0:
        display = 12
    return "%d:%02d%s" % (display, mi, suffix)


# --------------------------------------------------------------------------
# Deltas
# --------------------------------------------------------------------------


class DeltaTracker:
    """Rolling bike-count history, used for the 'up 2 in the last 20m' line.

    Lives in RAM only and is cleared on reboot: the line is a nicety, not
    state worth protecting. A delta of zero, or a window shorter than
    min_history_s, is reported as None so the display omits the line
    rather than showing noise.
    """

    def __init__(self, window_s=1800, min_history_s=300):
        self.window_s = window_s
        self.min_history_s = min_history_s
        self._samples = {}

    def record(self, station_id, count, now):
        series = self._samples.setdefault(station_id, [])
        series.append((now, count))
        cutoff = now - self.window_s
        while len(series) > 1 and series[0][0] < cutoff:
            series.pop(0)

    def delta(self, station_id, now):
        series = self._samples.get(station_id)
        if not series or len(series) < 2:
            return None
        oldest_t, oldest_c = series[0]
        elapsed = now - oldest_t
        if elapsed < self.min_history_s:
            return None
        change = series[-1][1] - oldest_c
        if change == 0:
            return None
        return change, int(elapsed // 60)


# --------------------------------------------------------------------------
# View-models
# --------------------------------------------------------------------------


def index_records(doc):
    """Turn a station_status document into {station_id: record}."""
    out = {}
    for rec in doc.get("data", {}).get("stations", ()):
        sid = rec.get("station_id")
        if sid:
            out[sid] = rec
    return out


def _int(rec, key):
    """Feed values are occasionally null; treat anything non-numeric as 0."""
    v = rec.get(key)
    return v if isinstance(v, int) else 0


def station_vm(station_id, record):
    meta = stations.STATIONS.get(station_id)
    name = meta[stations.S_NAME] if meta else station_id
    address = meta[stations.S_ADDR] if meta else ""
    capacity = meta[stations.S_CAP] if meta else 0
    record = record or {}

    bikes = _int(record, "num_vehicles_available")
    ebikes, classics = classify_vehicles(record.get("vehicle_types_available"))
    # The type breakdown can disagree with the headline count; trust the count.
    if ebikes + classics != bikes:
        classics = max(0, bikes - ebikes)

    docks_broken = _int(record, "num_docks_disabled")
    broken_bikes = _int(record, "num_vehicles_disabled")
    return {
        "id": station_id,
        "name": name,
        # Station 44's address field duplicates its name; don't print it twice.
        "address": "" if address == name else address,
        "capacity": capacity,
        "bikes": bikes,
        "ebikes": ebikes,
        "classics": classics,
        "docks_open": _int(record, "num_docks_available"),
        "docks_broken": docks_broken,
        "broken_bikes": broken_bikes,
        # Bikes physically in the rack: rentable plus broken. The headline
        # "1 / 13" counts only rentable ones, so this is what makes "1 e-bike
        # and 1 broken bike" legible as two separate bikes.
        "bikes_present": bikes + broken_bikes,
        "status": status_word(
            record.get("is_installed", False),
            record.get("is_renting", False),
            record.get("is_returning", False),
        ),
        "slots": slot_states(capacity, ebikes, classics, docks_broken, broken_bikes),
        "last_reported": record.get("last_reported"),
    }


def system_vm(records):
    total_bikes = total_ebikes = total_classics = 0
    renting = broken_docks = 0
    for rec in records.values():
        bikes = _int(rec, "num_vehicles_available")
        total_bikes += bikes
        e, c = classify_vehicles(rec.get("vehicle_types_available"))
        total_ebikes += e
        total_classics += c
        broken_docks += _int(rec, "num_docks_disabled")
        if rec.get("is_renting"):
            renting += 1
    return {
        "total_bikes": total_bikes,
        "total_ebikes": total_ebikes,
        "total_classics": total_classics,
        "renting_count": renting,
        "station_count": len(records),
        "broken_docks": broken_docks,
        # Derived, never hardcoded -- clears itself as the fleet returns.
        "outage": total_bikes == 0 and len(records) > 0,
        "total_capacity": stations.TOTAL_CAPACITY,
    }


# --------------------------------------------------------------------------
# Nearest bike and glow
# --------------------------------------------------------------------------

GLOW_NODATA = "nodata"
GLOW_OUTAGE = "outage"
GLOW_CLOSED = "closed"
GLOW_EMPTY = "empty"
GLOW_EBIKE = "ebike"
GLOW_LAST = "last"
GLOW_CLASSIC = "classic"

MOTION_STEADY = "steady"
MOTION_PULSE = "pulse"
MOTION_BREATHE = "breathe"

GLOW_COLORS = {
    # Yellow, not blue: with no data every station reads OFFLINE, which is
    # not-lending, which was blue -- so "cannot reach the feed" looked
    # exactly like "the station is shut". Those need different reactions.
    GLOW_NODATA: (255, 200, 0),
    GLOW_OUTAGE: (120, 0, 160),
    GLOW_CLOSED: (0, 80, 255),
    GLOW_EMPTY: (200, 0, 0),
    GLOW_EBIKE: (0, 200, 0),
    GLOW_LAST: (255, 140, 0),
    GLOW_CLASSIC: (160, 160, 160),
}


def nearest_with_bikes(records, limit=3):
    """Closest stations that actually have a bike, nearest first.

    stations.STATIONS is generated in nearest-first order, so iterating it
    and stopping early avoids sorting 84 entries on the microcontroller.
    """
    out = []
    for sid, meta in stations.STATIONS.items():
        rec = records.get(sid)
        if not rec:
            continue
        bikes = _int(rec, "num_vehicles_available")
        if bikes <= 0 or not rec.get("is_renting"):
            continue
        ebikes, _ = classify_vehicles(rec.get("vehicle_types_available"))
        out.append({
            "id": sid,
            "name": meta[stations.S_NAME],
            "dist_m": meta[stations.S_DIST],
            "bikes": bikes,
            "ebikes": ebikes,
        })
        if len(out) >= limit:
            break
    return out


PIXEL_COUNT = 4


def lit_pixels(home_vm, sys_vm, have_data=True):
    """How many NeoPixels to light: a bar graph of rentable bikes.

    One pixel per bike, capped at PIXEL_COUNT, so a glance from across the
    room gives a rough count rather than a bare yes/no.

    Two states deliberately ignore the count and light every pixel, because
    a count is meaningless for them and a full bar reads as "status" rather
    than "quantity": a system-wide outage, and a station that is not lending.

    An empty station keeps ONE pixel lit. Zero would be indistinguishable
    from the device being off or unplugged -- the red colour carries
    "empty", the single pixel carries "still alive".
    """
    if not have_data or sys_vm.get("outage") or not is_lending(home_vm["status"]):
        return PIXEL_COUNT
    bikes = home_vm["bikes"]
    if bikes <= 0:
        return 1
    return min(bikes, PIXEL_COUNT)


def glow_state(home_vm, sys_vm, stale, have_data=True):
    """Pick the NeoPixel state for the home station. First match wins.

    The closed-vs-empty split matters: both would otherwise show red, but
    'the station is shut' and 'the station is empty' call for different
    actions.

    have_data=False outranks everything, including outage. With no records
    the outage check ("zero bikes at every station") is trivially true of an
    empty dict, so reporting an outage would assert something never
    observed -- and every station reads OFFLINE, which is not-lending, which
    made "cannot reach the feed" indistinguishable from "station closed".
    """
    if not have_data:
        return GLOW_NODATA, GLOW_COLORS[GLOW_NODATA], MOTION_BREATHE
    if sys_vm.get("outage"):
        name = GLOW_OUTAGE
        motion = MOTION_PULSE
    else:
        motion = MOTION_STEADY
        if not is_lending(home_vm["status"]):
            name = GLOW_CLOSED
        elif home_vm["bikes"] == 0:
            name = GLOW_EMPTY
        elif home_vm["ebikes"] > 0:
            name = GLOW_EBIKE
        elif home_vm["bikes"] == 1:
            name = GLOW_LAST
        else:
            name = GLOW_CLASSIC
    if stale:
        motion = MOTION_BREATHE
    return name, GLOW_COLORS[name], motion


# --------------------------------------------------------------------------
# Screen navigation
# --------------------------------------------------------------------------

IDLE_RETURN = 600

_DEPTHS = {"A": 2, "B": 2, "D": 3}


def should_refetch(now, last_poll, fresh_enough):
    """Should a button press pull fresh data before drawing?

    A press means "tell me what's true now", so it fetches -- but a fetch
    blocks for ~3.4s (TLS handshake dominates), and refetching on every
    press would stall rapid browsing (A, A, B, D) once per screen. Data
    that is only seconds old is already the answer.

    Treats a missing or future `last_poll` as stale: time.monotonic()
    restarts at 0 on reboot, and a negative age must not wedge the device
    into never fetching again.
    """
    if last_poll is None:
        return True
    age = now - last_poll
    return age >= fresh_enough or age < 0


class ScreenMachine:
    """Which screen is showing, and how presses move between them.

    Pure so the whole navigation model is testable without hardware.
    Button C controls brightness only and never changes the screen.
    """

    def __init__(self):
        self.button = "A"
        self.depth = 0
        self.last_press = 0

    @property
    def current(self):
        return self.button, self.depth

    def press(self, button, now):
        """Returns True when the screen changed and a redraw is needed."""
        self.last_press = now
        if button == "C":
            return False
        if button == self.button:
            self.depth = (self.depth + 1) % _DEPTHS[button]
        else:
            self.button = button
            self.depth = 0
        return True

    def tick(self, now):
        """Returns True when the idle timeout has moved us back home."""
        if self.button == "A" and self.depth == 0:
            return False
        if now - self.last_press < IDLE_RETURN:
            return False
        self.button = "A"
        self.depth = 0
        return True

# MagTag Bikeshare Tracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an always-on MagTag display showing live CapMetro Bikeshare availability at W 26th/Nueces, with six screens across four buttons and an ambient NeoPixel glow.

**Architecture:** Pure logic (`model.py`) and pure layout (`layout.py`) contain every decision and are fully unit-tested on the host. Two thin backends consume `layout.py`'s display list: `render.py` (displayio, on device) and `tools/preview.py` (Pillow → PNG, on host). Static station data is generated into `stations.py` at build time; only the 37 KB `station_status` feed is fetched at runtime.

**Tech Stack:** CircuitPython 10.2.1, `adafruit_magtag`, `displayio`, `adafruit_requests`, GBFS v3.0. Host tooling: Python 3.13, pytest 9, Pillow 12.

## Global Constraints

- **Never** import `displayio`, `board`, `neopixel`, `wifi`, or `microcontroller` in `model.py`, `layout.py`, or `stations.py`. These must import cleanly on the host.
- Panel is **296 × 128 px**, 2-bit. `gray` values are `0..3` (0 = white, 3 = black).
- `terminalio.FONT` is a fixed **6 × 14 px** cell. Text width is exactly `6 * scale * len(text)`.
- Home station: `station_id "14"`, W 26th/Nueces, capacity 13. Neighbor: `station_id "44"`, Dean Keeton/Whitis, capacity 19, 258 m away.
- E-bike types: `ASTRO`, `BOOST`, `COSMO`, `EFIT`. Classic: `FIT`, `ICONIC`, `METRO`, `METRO_CONNECTED`. Excluded scooter: `CHLOE`.
- Feed URL: `https://austin.publicbikesystem.net/customer/gbfs/v3.0/station_status`
- `adafruit_requests` drains the response stream on first access — capture `r.content` once, then `json.loads()` the bytes. Never call `r.json()` after reading `r.content`.
- Total system capacity is **1142** across **84** stations.
- **The entry point is `main.py`, never `code.py`.** CircuitPython accepts either, but
  `code.py` shadows the CPython stdlib `code` module — and `pdb` imports it, so any
  `code.py` on `sys.path` turns pytest failures into `INTERNALERROR`. CircuitPython
  prioritises `code.py` over `main.py`, so `sync.sh` must delete a stale `code.py`
  from the device or it will silently shadow `main.py`.
- All commits use `git commit -m`. Commit at the end of every task.

---

### Task 1: Test harness and generated station table

**Files:**
- Create: `tools/gen_stations.py`
- Create: `stations.py` (generated output, committed)
- Create: `tests/conftest.py`
- Create: `pytest.ini`
- Test: `tests/test_stations.py`

**Interfaces:**
- Produces: `stations.STATIONS` (dict `station_id -> tuple`), `stations.HOME_ID`, `stations.NEIGHBOR_ID`, `stations.TOTAL_CAPACITY`, `stations.EBIKE_TYPES`, `stations.CLASSIC_TYPES`, field index constants `S_NAME, S_LAT, S_LON, S_CAP, S_ADDR, S_DIST`.

- [ ] **Step 1: Create pytest config, package marker, and conftest**

`pytest.ini`:
```ini
[pytest]
testpaths = tests
python_files = test_*.py
```

`tests/__init__.py` — empty file. Required: later test modules do
`from tests.test_layout_primitives import in_bounds` to share the bounds-checking
helper, which needs `tests` to be a real package.

```bash
touch tests/__init__.py
```

`tests/conftest.py`:
```python
import sys
from pathlib import Path

# Device modules live at the repo root so they can be copied straight to CIRCUITPY.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
```

- [ ] **Step 2: Write the failing test**

`tests/test_stations.py`:
```python
import stations


def test_station_count_and_capacity():
    assert len(stations.STATIONS) == 84
    assert stations.TOTAL_CAPACITY == 1142


def test_home_station_fields():
    s = stations.STATIONS[stations.HOME_ID]
    assert stations.HOME_ID == "14"
    assert s[stations.S_NAME] == "W 26th/Nueces"
    assert s[stations.S_CAP] == 13
    assert s[stations.S_ADDR] == "2600 Nueces Street"
    assert s[stations.S_DIST] == 0


def test_neighbor_station_fields():
    s = stations.STATIONS[stations.NEIGHBOR_ID]
    assert stations.NEIGHBOR_ID == "44"
    assert s[stations.S_NAME] == "Dean Keeton/Whitis"
    assert s[stations.S_CAP] == 19
    assert 250 <= s[stations.S_DIST] <= 265


def test_distances_are_precomputed_ints():
    assert all(isinstance(s[stations.S_DIST], int) for s in stations.STATIONS.values())


def test_vehicle_type_sets():
    assert stations.EBIKE_TYPES == frozenset(("ASTRO", "BOOST", "COSMO", "EFIT"))
    assert "CHLOE" not in stations.EBIKE_TYPES
    assert "CHLOE" not in stations.CLASSIC_TYPES


def test_no_hardware_imports():
    src = open("stations.py").read()
    for banned in ("displayio", "import board", "neopixel", "import wifi"):
        assert banned not in src
```

- [ ] **Step 3: Run test to verify it fails**

Run: `python3 -m pytest tests/test_stations.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'stations'`

- [ ] **Step 4: Write the generator**

`tools/gen_stations.py`:
```python
"""Regenerate stations.py from the live GBFS feeds.

Run manually when the station network changes:  python3 tools/gen_stations.py
station_information is ~68KB and almost entirely static, so it is baked in at
build time rather than fetched on the device. Distances from the home station
are precomputed here so the device never runs a haversine.
"""

import json
import math
import urllib.request

BASE = "https://austin.publicbikesystem.net/customer/gbfs/v3.0/"
HOME_ID = "14"
NEIGHBOR_ID = "44"
OUT = "stations.py"


def fetch(name):
    with urllib.request.urlopen(BASE + name, timeout=30) as r:
        return json.loads(r.read())


def en(field):
    """GBFS v3 localises names as a list of {text, language} dicts."""
    if isinstance(field, list):
        for entry in field:
            if entry.get("language") == "en":
                return entry["text"]
        return field[0]["text"]
    return field


def main():
    info = fetch("station_information")["data"]["stations"]
    types = fetch("vehicle_types")["data"]["vehicle_types"]

    ebikes, classics = [], []
    for v in types:
        if v.get("form_factor") != "bicycle":
            continue
        (classics if v.get("propulsion_type") == "human" else ebikes).append(
            v["vehicle_type_id"]
        )

    home = next(s for s in info if s["station_id"] == HOME_ID)
    hlat, hlon = home["lat"], home["lon"]

    def dist_m(s):
        # Equirectangular approximation. Over a 7km city it is accurate to
        # well under a metre, and avoids trig on the microcontroller entirely.
        dy = (s["lat"] - hlat) * 111320.0
        dx = (s["lon"] - hlon) * 96486.0
        return round(math.hypot(dx, dy))

    rows = []
    for s in sorted(info, key=dist_m):
        rows.append(
            '    "%s": (%r, %r, %r, %d, %r, %d),'
            % (
                s["station_id"],
                en(s["name"]),
                s["lat"],
                s["lon"],
                s["capacity"],
                en(s.get("address") or ""),
                dist_m(s),
            )
        )

    total = sum(s["capacity"] for s in info)
    with open(OUT, "w") as f:
        f.write('"""Generated by tools/gen_stations.py -- do not edit by hand."""\n\n')
        f.write('HOME_ID = "%s"\nNEIGHBOR_ID = "%s"\n\n' % (HOME_ID, NEIGHBOR_ID))
        f.write("S_NAME, S_LAT, S_LON, S_CAP, S_ADDR, S_DIST = 0, 1, 2, 3, 4, 5\n\n")
        f.write("EBIKE_TYPES = frozenset(%r)\n" % (tuple(sorted(ebikes)),))
        f.write("CLASSIC_TYPES = frozenset(%r)\n\n" % (tuple(sorted(classics)),))
        f.write("TOTAL_CAPACITY = %d\n\n" % total)
        f.write("# station_id -> (name, lat, lon, capacity, address, metres_from_home)\n")
        f.write("STATIONS = {\n" + "\n".join(rows) + "\n}\n")

    print("wrote %s: %d stations, capacity %d" % (OUT, len(info), total))


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Generate and run tests**

Run: `python3 tools/gen_stations.py && python3 -m pytest tests/test_stations.py -v`
Expected: generator prints `wrote stations.py: 84 stations, capacity 1142`, all 6 tests PASS

- [ ] **Step 6: Commit**

```bash
git add pytest.ini tests/__init__.py tests/conftest.py tests/test_stations.py tools/gen_stations.py stations.py
git commit -m "Add generated station table and test harness

Bakes station_information into stations.py at build time with distances
from the home station precomputed, so the device never fetches the 68KB
feed or runs trig. Stations are sorted nearest-first, which makes the
nearest-bike and map screens a prefix scan rather than a sort."
```

---

### Task 2: Test fixtures

**Files:**
- Create: `tools/gen_fixtures.py`
- Create: `fixtures/outage.json`, `fixtures/busy.json`, `fixtures/full.json`, `fixtures/broken_docks.json`, `fixtures/partial_recovery.json`, `fixtures/single_bike.json`, `fixtures/malformed.json`
- Test: `tests/test_fixtures.py`

**Interfaces:**
- Produces: fixture JSON files with the same shape as a real `station_status` response — `{"last_updated": iso, "ttl": int, "data": {"stations": [...]}, "version": "3.0"}`.

- [ ] **Step 1: Write the failing test**

`tests/test_fixtures.py`:
```python
import json
import os

FIXTURES = [
    "outage", "busy", "full", "broken_docks",
    "partial_recovery", "single_bike", "malformed",
]


def load(name):
    with open(os.path.join("fixtures", name + ".json")) as f:
        return json.load(f)


def test_all_fixtures_exist_and_parse():
    for name in FIXTURES:
        d = load(name)
        assert "data" in d and "stations" in d["data"]
        assert "last_updated" in d


def test_outage_has_no_bikes_anywhere():
    sts = load("outage")["data"]["stations"]
    assert len(sts) == 84
    assert all(s["num_vehicles_available"] == 0 for s in sts)
    assert all(not s["is_renting"] for s in sts)


def test_busy_home_station_has_mixed_types():
    home = next(s for s in load("busy")["data"]["stations"] if s["station_id"] == "14")
    assert home["num_vehicles_available"] == 3
    kinds = {v["vehicle_type_id"]: v["count"] for v in home["vehicle_types_available"]}
    assert kinds["EFIT"] == 2
    assert kinds["FIT"] == 1
    assert home["is_renting"] is True


def test_full_station_has_no_open_docks():
    home = next(s for s in load("full")["data"]["stations"] if s["station_id"] == "14")
    assert home["num_docks_available"] == 0
    assert home["num_vehicles_available"] == 13


def test_broken_docks_fixture():
    home = next(
        s for s in load("broken_docks")["data"]["stations"] if s["station_id"] == "14"
    )
    assert home["num_docks_disabled"] == 3
    assert home["num_vehicles_disabled"] == 2


def test_single_bike_is_one_classic():
    home = next(
        s for s in load("single_bike")["data"]["stations"] if s["station_id"] == "14"
    )
    assert home["num_vehicles_available"] == 1
    kinds = {v["vehicle_type_id"]: v["count"] for v in home["vehicle_types_available"]}
    assert kinds.get("FIT") == 1
    assert kinds.get("EFIT", 0) == 0


def test_partial_recovery_has_some_bikes():
    sts = load("partial_recovery")["data"]["stations"]
    total = sum(s["num_vehicles_available"] for s in sts)
    assert total > 0
    assert any(s["is_renting"] for s in sts)
    assert any(not s["is_renting"] for s in sts)


def test_malformed_is_still_valid_json_but_has_bad_records():
    sts = load("malformed")["data"]["stations"]
    assert any("num_vehicles_available" not in s for s in sts)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_fixtures.py -v`
Expected: FAIL with `FileNotFoundError: fixtures/outage.json`

- [ ] **Step 3: Write the fixture generator**

`tools/gen_fixtures.py`:
```python
"""Build test fixtures from a live capture of station_status.

The real system has been fully suspended since a May 2026 fire, so every
station reports zero. Synthetic fixtures are the only way to exercise the
states the display will show once the fleet returns.
"""

import copy
import json
import os
import urllib.request

URL = "https://austin.publicbikesystem.net/customer/gbfs/v3.0/station_status"
OUT = "fixtures"
HOME = "14"


def blank(base):
    return copy.deepcopy(base)


def find(doc, sid):
    return next(s for s in doc["data"]["stations"] if s["station_id"] == sid)


def set_station(st, avail, docks_open, types, disabled=0, docks_bad=0, renting=True):
    st["num_vehicles_available"] = avail
    st["num_docks_available"] = docks_open
    st["num_vehicles_disabled"] = disabled
    st["num_docks_disabled"] = docks_bad
    st["is_renting"] = renting
    st["is_returning"] = docks_open > 0
    st["is_installed"] = True
    st["vehicle_types_available"] = [
        {"vehicle_type_id": k, "count": v} for k, v in types.items()
    ]


def main():
    os.makedirs(OUT, exist_ok=True)
    with urllib.request.urlopen(URL, timeout=30) as r:
        live = json.loads(r.read())

    def write(name, doc):
        with open(os.path.join(OUT, name + ".json"), "w") as f:
            json.dump(doc, f, separators=(",", ":"))
        print("wrote", name)

    # The live feed IS the outage case.
    write("outage", live)

    d = blank(live)
    set_station(find(d, HOME), 3, 9, {"EFIT": 2, "FIT": 1}, docks_bad=1)
    for s in d["data"]["stations"]:
        s["is_renting"] = True
    write("busy", d)

    d = blank(live)
    set_station(find(d, HOME), 13, 0, {"EFIT": 5, "FIT": 8})
    write("full", d)

    d = blank(live)
    set_station(find(d, HOME), 4, 4, {"EFIT": 1, "FIT": 3}, disabled=2, docks_bad=3)
    write("broken_docks", d)

    d = blank(live)
    set_station(find(d, HOME), 1, 12, {"FIT": 1})
    write("single_bike", d)

    # Roughly a third of stations back online, as expected after Aug 11.
    d = blank(live)
    for i, s in enumerate(d["data"]["stations"]):
        if i % 3 == 0:
            cap = s["num_docks_available"]
            avail = min(4, max(1, cap // 4))
            set_station(
                s, avail, cap - avail,
                {"EFIT": avail // 2, "FIT": avail - avail // 2},
            )
    write("partial_recovery", d)

    # Missing keys and a wrong-typed field, to exercise the error paths.
    d = blank(live)
    del d["data"]["stations"][5]["num_vehicles_available"]
    d["data"]["stations"][6]["num_docks_available"] = None
    d["data"]["stations"][7].pop("vehicle_types_available", None)
    write("malformed", d)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Generate fixtures and run tests**

Run: `python3 tools/gen_fixtures.py && python3 -m pytest tests/test_fixtures.py -v`
Expected: 7 files written, all 8 tests PASS

- [ ] **Step 5: Commit**

```bash
git add tools/gen_fixtures.py fixtures/ tests/test_fixtures.py
git commit -m "Add test fixtures for states the live feed cannot produce

The system has been suspended since the May 2026 fire, so every station
reports zero bikes. These synthetic fixtures cover the post-restoration
states -- mixed e-bike/classic, full, broken docks, single bike, partial
recovery -- plus a malformed capture for the error paths."
```

---

### Task 3: Vehicle classification, status words, truncation

**Files:**
- Create: `model.py`
- Test: `tests/test_model_basics.py`

**Interfaces:**
- Produces: `classify_vehicles(types) -> (ebikes, classics)`, `status_word(installed, renting, returning) -> str`, `is_lending(status) -> bool`, `truncate(text, limit) -> str`, and constants `STATUS_OPEN`, `STATUS_RETURNS_ONLY`, `STATUS_RENTALS_ONLY`, `STATUS_CLOSED`, `STATUS_OFFLINE`.

- [ ] **Step 1: Write the failing test**

`tests/test_model_basics.py`:
```python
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
    assert model.truncate(name, 24) == "E 12th/San Jacinto @ St…"
    assert len(model.truncate(name, 24)) == 24


def test_truncate_leaves_short_text_alone():
    assert model.truncate("W 26th/Nueces", 24) == "W 26th/Nueces"


def test_truncate_at_exact_limit_is_unchanged():
    assert model.truncate("x" * 24, 24) == "x" * 24


def test_truncate_handles_empty():
    assert model.truncate("", 10) == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_model_basics.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'model'`

- [ ] **Step 3: Write the implementation**

`model.py`:
```python
"""Pure decision logic for the bikeshare display.

MUST NOT import displayio, board, neopixel, wifi, or microcontroller --
everything here runs unmodified on the host so it can be unit-tested.
"""

import stations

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


def truncate(text, limit):
    """Shorten to `limit` characters total, ellipsis included.

    E-ink cannot scroll, so anything too wide must be cut at layout time.
    """
    if not text or len(text) <= limit:
        return text
    return text[: limit - 1] + "…"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_model_basics.py -v`
Expected: 10 tests PASS

- [ ] **Step 5: Commit**

```bash
git add model.py tests/test_model_basics.py
git commit -m "Add vehicle classification, status words, and truncation

Unknown vehicle type IDs count as classic rather than raising, so a new
bike model in the feed cannot crash a device sitting on a shelf.

The three GBFS booleans collapse into one plain-English status word;
'renting' is never shown to the user."
```

---

### Task 4: Slot states and row geometry

**Files:**
- Modify: `model.py`
- Test: `tests/test_model_slots.py`

**Interfaces:**
- Produces: `slot_states(capacity, ebikes, classics, broken_docks) -> list[int]`, `slot_geometry(capacity) -> (pitch, pill_width, x0)`, constants `SLOT_EBIKE=0`, `SLOT_CLASSIC=1`, `SLOT_OPEN=2`, `SLOT_BROKEN=3`.

- [ ] **Step 1: Write the failing test**

`tests/test_model_slots.py`:
```python
import model


def test_slots_pack_bikes_left_then_open():
    s = model.slot_states(13, ebikes=2, classics=1, broken_docks=0)
    assert len(s) == 13
    assert s[:3] == [model.SLOT_EBIKE, model.SLOT_EBIKE, model.SLOT_CLASSIC]
    assert set(s[3:]) == {model.SLOT_OPEN}


def test_broken_docks_occupy_the_tail():
    s = model.slot_states(13, ebikes=2, classics=1, broken_docks=2)
    assert s.count(model.SLOT_BROKEN) == 2
    assert s[-2:] == [model.SLOT_BROKEN, model.SLOT_BROKEN]
    assert s.count(model.SLOT_OPEN) == 8


def test_full_station_has_no_open_slots():
    s = model.slot_states(13, ebikes=5, classics=8, broken_docks=0)
    assert model.SLOT_OPEN not in s
    assert len(s) == 13


def test_empty_station_is_all_open():
    s = model.slot_states(13, ebikes=0, classics=0, broken_docks=0)
    assert s == [model.SLOT_OPEN] * 13


def test_over_capacity_feed_truncates_rather_than_overflowing():
    # A feed inconsistency must never produce a row wider than the panel.
    s = model.slot_states(5, ebikes=4, classics=4, broken_docks=4)
    assert len(s) == 5


def test_geometry_for_home_capacity():
    pitch, pill, x0 = model.slot_geometry(13)
    assert (pitch, pill) == (21, 16)
    assert x0 >= 8


def test_geometry_for_neighbour_capacity():
    pitch, pill, x0 = model.slot_geometry(19)
    assert (pitch, pill) == (14, 10)


def test_geometry_clamps_absurd_pills_at_low_capacity():
    pitch, pill, x0 = model.slot_geometry(5)
    assert pill == 24
    assert pitch == 29


def test_geometry_row_always_fits_the_panel():
    for cap in range(5, 26):
        pitch, pill, x0 = model.slot_geometry(cap)
        row_w = (cap - 1) * pitch + pill
        assert x0 >= 8
        assert x0 + row_w <= 288, "capacity %d overflows" % cap


def test_geometry_row_is_centred():
    pitch, pill, x0 = model.slot_geometry(13)
    row_w = 12 * pitch + pill
    assert abs((x0 - 8) - (280 - row_w - (x0 - 8))) <= 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_model_slots.py -v`
Expected: FAIL with `AttributeError: module 'model' has no attribute 'slot_states'`

- [ ] **Step 3: Append the implementation to `model.py`**

```python
SLOT_EBIKE, SLOT_CLASSIC, SLOT_OPEN, SLOT_BROKEN = 0, 1, 2, 3

_USABLE = 280
_MARGIN = 8
_MAX_PILL = 24


def slot_states(capacity, ebikes, classics, broken_docks):
    """Build the slot row: bikes packed left, broken docks pinned right.

    Bike positions are NOT real -- GBFS reports counts only. Broken docks
    are a fixed physical property of the station, so pinning them to the
    tail keeps them in a stable place across refreshes instead of shuffling.

    Truncates at `capacity` so an inconsistent feed cannot draw off-panel.
    """
    row = []
    row.extend([SLOT_EBIKE] * ebikes)
    row.extend([SLOT_CLASSIC] * classics)
    broken = [SLOT_BROKEN] * broken_docks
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_model_slots.py -v`
Expected: 10 tests PASS

- [ ] **Step 5: Commit**

```bash
git add model.py tests/test_model_slots.py
git commit -m "Add slot row states and geometry

Bikes pack left; broken docks pin to the tail so they hold a stable
position across refreshes. The row truncates at capacity so a feed
inconsistency cannot draw off-panel.

Pill width is clamped at 24px -- capacity 5 would otherwise produce 51px
pills -- and pitch is re-tightened after clamping so the row stays
coherent. A geometry test sweeps every real capacity, 5 through 25."
```

---

### Task 5: UTC to local time with DST

**Files:**
- Modify: `model.py`
- Test: `tests/test_model_time.py`

**Interfaces:**
- Produces: `parse_iso_utc(s) -> (y, mon, day, h, mi, sec)`, `is_us_dst(y, mon, day, h) -> bool`, `format_local_time(iso) -> str` (e.g. `"7:31pm"`).

- [ ] **Step 1: Write the failing test**

`tests/test_model_time.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_model_time.py -v`
Expected: FAIL with `AttributeError: module 'model' has no attribute 'parse_iso_utc'`

- [ ] **Step 3: Append the implementation to `model.py`**

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_model_time.py -v`
Expected: 8 tests PASS

- [ ] **Step 5: Commit**

```bash
git add model.py tests/test_model_time.py
git commit -m "Add UTC to America/Chicago conversion with DST

CircuitPython has no datetime module and there is no NTP dependency --
the feed's own last_updated timestamp is the clock source. DST uses
Sakamoto's algorithm to find the second Sunday of March and first Sunday
of November, and tests cover both 2026 boundaries."
```

---

### Task 6: Delta tracker

**Files:**
- Modify: `model.py`
- Test: `tests/test_model_delta.py`

**Interfaces:**
- Produces: `DeltaTracker(window_s=1800, min_history_s=300)` with `.record(station_id, count, now)` and `.delta(station_id, now) -> (change, minutes) | None`.

- [ ] **Step 1: Write the failing test**

`tests/test_model_delta.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_model_delta.py -v`
Expected: FAIL with `AttributeError: module 'model' has no attribute 'DeltaTracker'`

- [ ] **Step 3: Append the implementation to `model.py`**

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_model_delta.py -v`
Expected: 7 tests PASS

- [ ] **Step 5: Commit**

```bash
git add model.py tests/test_model_delta.py
git commit -m "Add rolling delta tracker

Returns None for a zero delta or under five minutes of history, so the
display omits the line rather than showing noise. Samples outside the
30-minute window age out, with one sample always retained so the series
never empties mid-comparison."
```

---

### Task 7: Station and system view-models

**Files:**
- Modify: `model.py`
- Test: `tests/test_model_vm.py`

**Interfaces:**
- Produces: `station_vm(station_id, record) -> dict` with keys `id, name, address, capacity, bikes, ebikes, classics, docks_open, docks_broken, broken_bikes, status, slots, last_reported`; `system_vm(records) -> dict` with keys `total_bikes, total_ebikes, total_classics, renting_count, station_count, broken_docks, outage, total_capacity`; `index_records(doc) -> dict`.

- [ ] **Step 1: Write the failing test**

`tests/test_model_vm.py`:
```python
import json

import model
import stations


def load(name):
    with open("fixtures/%s.json" % name) as f:
        return json.load(f)


def test_station_vm_from_busy_fixture():
    recs = model.index_records(load("busy"))
    vm = model.station_vm("14", recs["14"])
    assert vm["name"] == "W 26th/Nueces"
    assert vm["address"] == "2600 Nueces Street"
    assert vm["capacity"] == 13
    assert vm["bikes"] == 3
    assert vm["ebikes"] == 2
    assert vm["classics"] == 1
    assert vm["docks_broken"] == 1
    assert vm["status"] == model.STATUS_OPEN
    assert len(vm["slots"]) == 13


def test_station_vm_address_omitted_when_same_as_name():
    recs = model.index_records(load("busy"))
    vm = model.station_vm("44", recs["44"])
    assert vm["name"] == "Dean Keeton/Whitis"
    assert vm["address"] == ""


def test_station_vm_from_outage_fixture():
    recs = model.index_records(load("outage"))
    vm = model.station_vm("14", recs["14"])
    assert vm["bikes"] == 0
    assert vm["status"] == model.STATUS_RETURNS_ONLY
    assert set(vm["slots"]) == {model.SLOT_OPEN}


def test_station_vm_tolerates_missing_fields():
    vm = model.station_vm("14", {"station_id": "14"})
    assert vm["bikes"] == 0
    assert vm["capacity"] == 13
    assert vm["status"] == model.STATUS_OFFLINE


def test_system_vm_detects_outage():
    sysvm = model.system_vm(model.index_records(load("outage")))
    assert sysvm["outage"] is True
    assert sysvm["total_bikes"] == 0
    assert sysvm["renting_count"] == 0
    assert sysvm["station_count"] == 84
    assert sysvm["total_capacity"] == stations.TOTAL_CAPACITY


def test_system_vm_no_outage_during_partial_recovery():
    sysvm = model.system_vm(model.index_records(load("partial_recovery")))
    assert sysvm["outage"] is False
    assert sysvm["total_bikes"] > 0
    assert 0 < sysvm["renting_count"] < 84


def test_system_vm_counts_broken_docks():
    sysvm = model.system_vm(model.index_records(load("broken_docks")))
    assert sysvm["broken_docks"] >= 3


def test_malformed_records_are_skipped_not_fatal():
    sysvm = model.system_vm(model.index_records(load("malformed")))
    assert sysvm["station_count"] == 84
    assert isinstance(sysvm["total_bikes"], int)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_model_vm.py -v`
Expected: FAIL with `AttributeError: module 'model' has no attribute 'index_records'`

- [ ] **Step 3: Append the implementation to `model.py`**

```python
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
        "broken_bikes": _int(record, "num_vehicles_disabled"),
        "status": status_word(
            record.get("is_installed", False),
            record.get("is_renting", False),
            record.get("is_returning", False),
        ),
        "slots": slot_states(capacity, ebikes, classics, docks_broken),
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_model_vm.py -v`
Expected: 8 tests PASS

- [ ] **Step 5: Commit**

```bash
git add model.py tests/test_model_vm.py
git commit -m "Add station and system view-models

Merges live status with the baked-in station table. Missing or null feed
fields coerce to zero rather than raising, so one bad record cannot blank
a shelf-mounted display.

Outage state is derived from the live data (zero bikes everywhere) rather
than a hardcoded date, so it clears itself as the fleet returns."
```

---

### Task 8: Nearest-bike ranking and glow state

**Files:**
- Modify: `model.py`
- Test: `tests/test_model_glow.py`

**Interfaces:**
- Produces: `nearest_with_bikes(records, limit=3) -> list[dict]` (each `{id, name, dist_m, bikes, ebikes}`); `glow_state(home_vm, sys_vm, stale) -> (name, rgb, motion)`; constants `GLOW_OUTAGE, GLOW_CLOSED, GLOW_EMPTY, GLOW_EBIKE, GLOW_LAST, GLOW_CLASSIC`; `MOTION_STEADY, MOTION_PULSE, MOTION_BREATHE`.

- [ ] **Step 1: Write the failing test**

`tests/test_model_glow.py`:
```python
import json

import model


def load(name):
    with open("fixtures/%s.json" % name) as f:
        return json.load(f)


def vm(fixture, sid="14"):
    recs = model.index_records(load(fixture))
    return model.station_vm(sid, recs.get(sid)), model.system_vm(recs)


def test_nearest_is_empty_during_outage():
    recs = model.index_records(load("outage"))
    assert model.nearest_with_bikes(recs) == []


def test_nearest_returns_sorted_by_distance():
    recs = model.index_records(load("partial_recovery"))
    near = model.nearest_with_bikes(recs, limit=3)
    assert 0 < len(near) <= 3
    dists = [n["dist_m"] for n in near]
    assert dists == sorted(dists)
    assert all(n["bikes"] > 0 for n in near)


def test_nearest_respects_limit():
    recs = model.index_records(load("partial_recovery"))
    assert len(model.nearest_with_bikes(recs, limit=2)) <= 2


def test_glow_outage_wins_over_everything():
    home, sysvm = vm("outage")
    name, rgb, motion = model.glow_state(home, sysvm, stale=False)
    assert name == model.GLOW_OUTAGE
    assert motion == model.MOTION_PULSE


def test_glow_closed_station_is_distinct_from_empty():
    home, sysvm = vm("partial_recovery")
    home["bikes"] = 0
    home["status"] = model.STATUS_RETURNS_ONLY
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_CLOSED


def test_glow_empty_when_open_but_no_bikes():
    home, sysvm = vm("partial_recovery")
    home["bikes"] = 0
    home["status"] = model.STATUS_OPEN
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_EMPTY


def test_glow_ebike_outranks_last_bike_warning():
    home, sysvm = vm("partial_recovery")
    home.update(bikes=1, ebikes=1, classics=0, status=model.STATUS_OPEN)
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_EBIKE


def test_glow_last_classic_bike_is_amber():
    home, sysvm = vm("single_bike")
    home["status"] = model.STATUS_OPEN
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_LAST


def test_glow_multiple_classics_is_white():
    home, sysvm = vm("partial_recovery")
    home.update(bikes=4, ebikes=0, classics=4, status=model.STATUS_OPEN)
    assert model.glow_state(home, sysvm, False)[0] == model.GLOW_CLASSIC


def test_stale_keeps_colour_but_changes_motion():
    home, sysvm = vm("busy")
    fresh = model.glow_state(home, sysvm, stale=False)
    stale = model.glow_state(home, sysvm, stale=True)
    assert stale[1] == fresh[1]
    assert stale[2] == model.MOTION_BREATHE
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_model_glow.py -v`
Expected: FAIL with `AttributeError: module 'model' has no attribute 'nearest_with_bikes'`

- [ ] **Step 3: Append the implementation to `model.py`**

```python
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


def glow_state(home_vm, sys_vm, stale):
    """Pick the NeoPixel state for the home station. First match wins.

    The closed-vs-empty split matters: both would otherwise show red, but
    'the station is shut' and 'the station is empty' call for different
    actions.
    """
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_model_glow.py -v`
Expected: 10 tests PASS

- [ ] **Step 5: Run the whole suite**

Run: `python3 -m pytest -v`
Expected: all tests from Tasks 1–8 PASS

- [ ] **Step 6: Commit**

```bash
git add model.py tests/test_model_glow.py
git commit -m "Add nearest-bike ranking and glow state precedence

nearest_with_bikes walks the pre-sorted station table and stops early
rather than sorting 84 entries on the microcontroller.

Glow precedence puts 'station closed' above 'station empty' -- both would
otherwise be red, but they call for different actions. Stale data keeps
its colour and switches motion, so a frozen display is visibly distinct
from a real state."
```

---

### Task 9: Feed client

**Files:**
- Create: `bikeshare.py`
- Test: `tests/test_bikeshare.py`

**Interfaces:**
- Produces: `load_fixture(name) -> dict`, `FeedClient(session=None, fixture=None)` with `.fetch() -> dict | None`, `.last_success` (monotonic float or `None`), `.failures` (int), `.backoff_s` (int).

- [ ] **Step 1: Write the failing test**

`tests/test_bikeshare.py`:
```python
import bikeshare
import model


class FakeResponse:
    def __init__(self, payload, raise_on_get=False):
        self.content = payload
        self.closed = False

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = 0

    def get(self, url, timeout=None):
        self.calls += 1
        if self.error:
            raise self.error
        return FakeResponse(self.payload)


def test_load_fixture_returns_parsed_document():
    doc = bikeshare.load_fixture("busy")
    assert "data" in doc
    assert len(doc["data"]["stations"]) == 84


def test_fixture_client_never_touches_the_network():
    c = bikeshare.FeedClient(session=None, fixture="busy")
    doc = c.fetch(now=0)
    assert model.index_records(doc)["14"]["num_vehicles_available"] == 3
    assert c.failures == 0
    assert c.last_success == 0


def test_live_client_parses_bytes_and_closes_response():
    payload = b'{"data":{"stations":[{"station_id":"14"}]},"last_updated":"x"}'
    s = FakeSession(payload)
    c = bikeshare.FeedClient(session=s)
    doc = c.fetch(now=10)
    assert doc["data"]["stations"][0]["station_id"] == "14"
    assert c.failures == 0
    assert c.last_success == 10


def test_failure_returns_none_and_increments_backoff():
    c = bikeshare.FeedClient(session=FakeSession(error=OSError("boom")))
    assert c.fetch(now=5) is None
    assert c.failures == 1
    assert c.backoff_s == 60
    assert c.fetch(now=70) is None
    assert c.backoff_s == 120
    assert c.fetch(now=200) is None
    assert c.backoff_s == 300
    assert c.fetch(now=600) is None
    assert c.backoff_s == 300  # capped


def test_success_resets_backoff():
    s = FakeSession(error=OSError("boom"))
    c = bikeshare.FeedClient(session=s)
    c.fetch(now=0)
    assert c.failures == 1
    s.error = None
    s.payload = b'{"data":{"stations":[]}}'
    c.fetch(now=100)
    assert c.failures == 0
    assert c.backoff_s == 0


def test_is_stale_only_after_threshold():
    c = bikeshare.FeedClient(session=None, fixture="busy")
    c.fetch(now=0)
    assert c.is_stale(now=300) is False
    assert c.is_stale(now=601) is True


def test_is_stale_before_any_success():
    c = bikeshare.FeedClient(session=None, fixture="busy")
    assert c.is_stale(now=0) is True


def test_malformed_payload_counts_as_failure():
    c = bikeshare.FeedClient(session=FakeSession(b"not json at all"))
    assert c.fetch(now=0) is None
    assert c.failures == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_bikeshare.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bikeshare'`

- [ ] **Step 3: Write the implementation**

`bikeshare.py`:
```python
"""GBFS station_status client with fixture support and failure backoff."""

import json

URL = "https://austin.publicbikesystem.net/customer/gbfs/v3.0/station_status"

STALE_AFTER = 600
_BACKOFF = (60, 120, 300)


def load_fixture(name):
    with open("fixtures/%s.json" % name) as f:
        return json.load(f)


class FeedClient:
    """Fetches station_status, or replays a fixture when one is named.

    Measured on hardware: 37KB payload, ~3.4s fetch (TLS handshake
    dominates), 0.16s parse, 168KB peak of a 2.0MB heap.
    """

    def __init__(self, session=None, fixture=None, url=URL):
        self.session = session
        self.fixture = fixture
        self.url = url
        self.last_success = None
        self.failures = 0
        self.backoff_s = 0

    def _win(self, now):
        self.failures = 0
        self.backoff_s = 0
        self.last_success = now

    def _lose(self):
        self.failures += 1
        self.backoff_s = _BACKOFF[min(self.failures - 1, len(_BACKOFF) - 1)]

    def fetch(self, now):
        if self.fixture:
            try:
                doc = load_fixture(self.fixture)
            except (OSError, ValueError):
                self._lose()
                return None
            self._win(now)
            return doc

        response = None
        try:
            response = self.session.get(self.url, timeout=20)
            # adafruit_requests drains the stream on first access: read
            # .content once, then parse the bytes. Calling .json() after
            # this would fail on an already-consumed socket.
            raw = response.content
            doc = json.loads(raw)
        except (OSError, ValueError, RuntimeError, AttributeError):
            self._lose()
            return None
        finally:
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
        self._win(now)
        return doc

    def is_stale(self, now):
        if self.last_success is None:
            return True
        return (now - self.last_success) > STALE_AFTER

    def stale_minutes(self, now):
        if self.last_success is None:
            return 0
        return int((now - self.last_success) // 60)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_bikeshare.py -v`
Expected: 8 tests PASS

- [ ] **Step 5: Commit**

```bash
git add bikeshare.py tests/test_bikeshare.py
git commit -m "Add feed client with fixture replay and failure backoff

Reads r.content once then json.loads the bytes -- adafruit_requests
drains the stream on first access, so calling r.json() afterwards fails
on a consumed socket. Verified against the live feed on hardware.

Failures back off 60/120/300s and never raise; the caller keeps its last
good data so the panel is never blanked by a transient network error."
```

---

### Task 10: Layout primitives and shared chrome

**Files:**
- Create: `layout.py`
- Test: `tests/test_layout_primitives.py`

**Interfaces:**
- Produces: `WHITE=0, LIGHT=1, MID=2, BLACK=3`, `WIDTH=296`, `HEIGHT=128`, `text_width(s, scale) -> int`, `slot_row(vm, y, height) -> list`, `footer(left, right, y) -> list`.
- Display list primitives: `("rect", x, y, w, h, gray)`, `("frame", x, y, w, h, gray)`, `("line", x0, y0, x1, y1, gray)`, `("text", x, y, string, scale, gray)`.

- [ ] **Step 1: Write the failing test**

`tests/test_layout_primitives.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_layout_primitives.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'layout'`

- [ ] **Step 3: Write the implementation**

`layout.py`:
```python
"""Pure screen layout: view-models in, display list out.

MUST NOT import displayio, board, or neopixel. Two backends consume the
display list -- render.py on the device and tools/preview.py on the host --
so a PNG preview can never drift from what the panel shows.

Primitives:
    ("rect",  x, y, w, h, gray)          filled rectangle
    ("frame", x, y, w, h, gray)          1px outlined rectangle
    ("line",  x0, y0, x1, y1, gray)      line
    ("text",  x, y, string, scale, gray) top-left anchored text
"""

import model
import stations

WIDTH = 296
HEIGHT = 128

WHITE, LIGHT, MID, BLACK = 0, 1, 2, 3

CHAR_W = 6
CHAR_H = 14
MARGIN = 8


def text_width(s, scale):
    return CHAR_W * scale * len(s or "")


def text_height(scale):
    return CHAR_H * scale


def right_text(s, y, scale=1, gray=BLACK, edge=MARGIN):
    return ("text", WIDTH - edge - text_width(s, scale), y, s, scale, gray)


def slot_row(vm, y, height):
    """Draw the capacity row. Returns a display list."""
    capacity = vm["capacity"]
    if capacity <= 0:
        return []
    pitch, pill, x0 = model.slot_geometry(capacity)
    cmds = []
    for i, state in enumerate(vm["slots"]):
        x = x0 + i * pitch
        if state == model.SLOT_EBIKE:
            cmds.append(("rect", x, y, pill, height, BLACK))
        elif state == model.SLOT_CLASSIC:
            cmds.append(("rect", x, y, pill, height, MID))
        elif state == model.SLOT_OPEN:
            cmds.append(("frame", x, y, pill, height, LIGHT))
        else:  # SLOT_BROKEN -- hollow with a slash, legible at any pill width
            cmds.append(("frame", x, y, pill, height, BLACK))
            cmds.append(("line", x, y + height - 1, x + pill - 1, y, BLACK))
    return cmds


def footer(left, right, y):
    cmds = []
    if left:
        cmds.append(("text", MARGIN, y, left, 1, MID))
    if right:
        cmds.append(right_text(right, y, 1, MID))
    return cmds
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_layout_primitives.py -v`
Expected: 7 tests PASS

- [ ] **Step 5: Commit**

```bash
git add layout.py tests/test_layout_primitives.py
git commit -m "Add layout primitives and slot row rendering

layout.py emits a display list rather than drawing, so the same layout
feeds displayio on device and Pillow on the host with no chance of the
preview drifting from the panel.

Broken docks draw as a hollow pill with a diagonal slash rather than
cross-hatching -- at 10px wide on the 19-dock station, hatching turns to
mush and collides visually with the mid-grey classic-bike fill.

A bounds test sweeps every real station capacity."
```

---

### Task 11: Glance and detail screens

**Files:**
- Modify: `layout.py`
- Test: `tests/test_layout_station.py`

**Interfaces:**
- Produces: `screen_glance(vm, sys_vm, delta, updated, hint, offline) -> list`, `screen_detail(vm, delta, updated, offline) -> list`.

- [ ] **Step 1: Write the failing test**

`tests/test_layout_station.py`:
```python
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
    assert "↑2 in 20m" in texts(
        layout.screen_glance(vm, sysvm, (2, 20), "7:31pm", "", False)
    )
    assert "↓3 in 15m" in texts(
        layout.screen_glance(vm, sysvm, (-3, 15), "7:31pm", "", False)
    )


def test_glance_shows_derived_outage_banner():
    vm, sysvm = vms("outage")
    t = texts(layout.screen_glance(vm, sysvm, None, "7:31pm", "", False))
    assert "0 bikes at all 84 stations" in t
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
    assert "…" in texts(cmds)


def test_detail_shows_every_field():
    vm, sysvm = vms("broken_docks")
    t = texts(layout.screen_detail(vm, (2, 20), "7:31pm", False))
    assert "1 e-bike" in t
    assert "3 classic" in t
    assert "2 broken bike" in t
    assert "3 dock" in t and "broken" in t
    assert "4 docks open" in t
    assert "↑2 in 20m" in t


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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_layout_station.py -v`
Expected: FAIL with `AttributeError: module 'layout' has no attribute 'screen_glance'`

- [ ] **Step 3: Append the implementation to `layout.py`**

```python
TITLE_CHARS = 24
LIST_CHARS = 28
SIDEBAR_CHARS = 18


def _delta_text(delta):
    if not delta:
        return ""
    change, minutes = delta
    arrow = "↑" if change > 0 else "↓"
    return "%s%d in %dm" % (arrow, abs(change), minutes)


def _plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def screen_glance(vm, sys_vm, delta, updated, hint, offline):
    cmds = [("text", MARGIN, 6, model.truncate(vm["name"], TITLE_CHARS), 2, BLACK)]

    if sys_vm.get("outage"):
        cmds.append(("text", MARGIN, 34, "0 / %d" % vm["capacity"], 3, BLACK))
        cmds.extend(slot_row(vm, y=80, height=20))
        cmds.append((
            "text", MARGIN, 104,
            "0 bikes at all %d stations" % sys_vm["station_count"], 1, BLACK,
        ))
        cmds.append(("text", MARGIN, 116, "system-wide outage", 1, MID))
        return cmds

    cmds.append(("text", MARGIN, 34, "%d / %d" % (vm["bikes"], vm["capacity"]), 3, BLACK))
    cmds.extend(slot_row(vm, y=78, height=22))

    if vm["ebikes"]:
        ready = "⚡%s ready" % _plural(vm["ebikes"], "e-bike")
    elif vm["bikes"]:
        ready = "%s ready" % _plural(vm["classics"], "classic")
    else:
        ready = "no bikes"
    cmds.append(("text", MARGIN, 106, ready, 1, BLACK))

    d = _delta_text(delta)
    if d:
        cmds.append(right_text(d, 106, 1, MID))

    left = "offline %dm" % offline if offline else ""
    cmds.extend(footer(left, "%s%s" % (updated, "  " + hint if hint else ""), 118))
    return cmds


def screen_detail(vm, delta, updated, offline):
    cmds = [("text", MARGIN, 4, model.truncate(vm["name"], TITLE_CHARS), 2, BLACK)]
    if vm["status"] != model.STATUS_OPEN:
        cmds.append(right_text(vm["status"], 8, 1, BLACK))

    cmds.extend(slot_row(vm, y=34, height=18))

    col2 = 150
    rows = (
        ("⚡" + _plural(vm["ebikes"], "e-bike"), "%d docks open" % vm["docks_open"]),
        (_plural(vm["classics"], "classic"), _plural(vm["docks_broken"], "dock broken")),
        (_plural(vm["broken_bikes"], "broken bike"), _delta_text(delta)),
    )
    y = 60
    for left, right in rows:
        if left:
            cmds.append(("text", MARGIN, y, model.truncate(left, 22), 1, BLACK))
        if right:
            cmds.append(("text", col2, y, model.truncate(right, 24), 1, BLACK))
        y += 14

    left = "offline %dm" % offline if offline else model.truncate(vm["address"], 22)
    cmds.extend(footer(left, "last updated %s" % updated, 116))
    return cmds
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_layout_station.py -v`
Expected: 11 tests PASS

- [ ] **Step 5: Commit**

```bash
git add layout.py tests/test_layout_station.py
git commit -m "Add glance and detail station screens

The outage banner is built from the live station count rather than a
hardcoded date, so it clears itself as the fleet returns.

Every screen is bounds-checked against all five fixtures, including a
45-character station name, since e-ink cannot scroll and overflow would
silently clip."
```

---

### Task 12: System screens

**Files:**
- Modify: `layout.py`
- Test: `tests/test_layout_system.py`

**Interfaces:**
- Produces: `screen_nearest(near, sys_vm, updated, offline) -> list`, `screen_health(sys_vm, updated, offline) -> list`.

- [ ] **Step 1: Write the failing test**

`tests/test_layout_system.py`:
```python
import json

import layout
import model
from tests.test_layout_primitives import in_bounds


def load(f):
    recs = model.index_records(json.load(open("fixtures/%s.json" % f)))
    return recs, model.system_vm(recs)


def texts(cmds):
    return " | ".join(c[3] for c in cmds if c[0] == "text")


def test_nearest_lists_stations_with_distance():
    recs, sysvm = load("partial_recovery")
    near = model.nearest_with_bikes(recs, 3)
    t = texts(layout.screen_nearest(near, sysvm, "7:31pm", False))
    assert "NEAREST BIKE" in t
    assert " m" in t
    assert near[0]["name"][:8] in t


def test_nearest_shows_empty_message_during_outage():
    recs, sysvm = load("outage")
    t = texts(layout.screen_nearest([], sysvm, "7:31pm", False))
    assert "no bikes anywhere in the system" in t


def test_nearest_handles_fewer_than_three():
    recs, sysvm = load("partial_recovery")
    near = model.nearest_with_bikes(recs, 3)[:1]
    assert in_bounds(layout.screen_nearest(near, sysvm, "7:31pm", False))


def test_nearest_truncates_long_names():
    recs, sysvm = load("partial_recovery")
    near = [{
        "id": "1", "name": "E 12th/San Jacinto @ State Capitol Visitors G",
        "dist_m": 900, "bikes": 3, "ebikes": 1,
    }]
    cmds = layout.screen_nearest(near, sysvm, "7:31pm", False)
    assert in_bounds(cmds)
    assert "…" in texts(cmds)


def test_health_shows_totals_and_bar():
    recs, sysvm = load("partial_recovery")
    cmds = layout.screen_health(sysvm, "7:31pm", False)
    t = texts(cmds)
    assert "bikes out" in t
    assert "renting" in t
    assert "broken docks" in t
    assert any(c[0] in ("rect", "frame") for c in cmds)
    assert in_bounds(cmds)


def test_health_bar_is_zero_width_during_outage():
    recs, sysvm = load("outage")
    cmds = layout.screen_health(sysvm, "7:31pm", False)
    bars = [c for c in cmds if c[0] == "rect" and c[5] == layout.BLACK]
    assert all(c[3] == 0 for c in bars) or not bars
    assert in_bounds(cmds)


def test_both_system_screens_in_bounds_for_all_fixtures():
    for f in ("outage", "busy", "partial_recovery", "full"):
        recs, sysvm = load(f)
        near = model.nearest_with_bikes(recs, 3)
        assert in_bounds(layout.screen_nearest(near, sysvm, "7:31pm", 9))
        assert in_bounds(layout.screen_health(sysvm, "7:31pm", 9))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_layout_system.py -v`
Expected: FAIL with `AttributeError: module 'layout' has no attribute 'screen_nearest'`

- [ ] **Step 3: Append the implementation to `layout.py`**

```python
def screen_nearest(near, sys_vm, updated, offline):
    cmds = [("text", MARGIN, 6, "NEAREST BIKE", 2, BLACK)]
    if not near:
        cmds.append(("text", MARGIN, 46, "no bikes anywhere in the system", 1, BLACK))
    else:
        y = 36
        for entry in near:
            tag = "⚡%d" % entry["ebikes"] if entry["ebikes"] else " %d" % entry["bikes"]
            cmds.append(("text", MARGIN, y, tag, 1, BLACK))
            cmds.append((
                "text", MARGIN + 30, y,
                model.truncate(entry["name"], LIST_CHARS), 1, BLACK,
            ))
            cmds.append(right_text("%d m" % entry["dist_m"], y, 1, MID))
            y += 22
    cmds.extend(footer(
        "%d bikes system-wide" % sys_vm["total_bikes"],
        "offline %dm" % offline if offline else updated,
        116,
    ))
    return cmds


def screen_health(sys_vm, updated, offline):
    cmds = [("text", MARGIN, 6, "CAPMETRO BIKESHARE", 2, BLACK)]
    col2 = 160
    pairs = (
        ("bikes out    %d" % sys_vm["total_bikes"],
         "e-bike   %d" % sys_vm["total_ebikes"]),
        ("renting      %d / %d" % (sys_vm["renting_count"], sys_vm["station_count"]),
         "classic  %d" % sys_vm["total_classics"]),
        ("broken docks %d" % sys_vm["broken_docks"],
         "capacity %d" % sys_vm["total_capacity"]),
    )
    y = 34
    for left, right in pairs:
        cmds.append(("text", MARGIN, y, left, 1, BLACK))
        cmds.append(("text", col2, y, right, 1, BLACK))
        y += 14

    bar_x, bar_y, bar_w, bar_h = MARGIN, 82, WIDTH - 2 * MARGIN, 12
    cmds.append(("frame", bar_x, bar_y, bar_w, bar_h, MID))
    cap = sys_vm["total_capacity"] or 1
    filled = int(bar_w * sys_vm["total_bikes"] / cap)
    if filled > 0:
        cmds.append(("rect", bar_x, bar_y, min(filled, bar_w), bar_h, BLACK))
    pct = int(100 * sys_vm["total_bikes"] / cap)
    cmds.append(("text", MARGIN, 100, "fleet %d%% of capacity" % pct, 1, MID))

    cmds.extend(footer("", "offline %dm" % offline if offline else updated, 116))
    return cmds
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_layout_system.py -v`
Expected: 7 tests PASS

- [ ] **Step 5: Commit**

```bash
git add layout.py tests/test_layout_system.py
git commit -m "Add nearest-bike and system health screens

Both handle the current reality of an empty system: the nearest list
degrades to an explanatory message rather than rendering blank, and the
fleet bar collapses to zero width."
```

---

### Task 13: Local map screen

**Files:**
- Modify: `layout.py`
- Test: `tests/test_layout_map.py`

**Interfaces:**
- Produces: `screen_map(records, sys_vm, updated, offline, count=16) -> list`.

- [ ] **Step 1: Write the failing test**

`tests/test_layout_map.py`:
```python
import json

import layout
import model
import stations
from tests.test_layout_primitives import in_bounds


def load(f):
    recs = model.index_records(json.load(open("fixtures/%s.json" % f)))
    return recs, model.system_vm(recs)


def texts(cmds):
    return " | ".join(c[3] for c in cmds if c[0] == "text")


def test_map_draws_a_marker_for_each_nearby_station():
    recs, sysvm = load("partial_recovery")
    cmds = layout.screen_map(recs, sysvm, "7:31pm", False, count=16)
    shapes = [c for c in cmds if c[0] in ("rect", "frame")]
    assert len(shapes) >= 16


def test_map_marks_home_with_a_frame():
    recs, sysvm = load("busy")
    cmds = layout.screen_map(recs, sysvm, "7:31pm", False)
    assert any(c[0] == "frame" for c in cmds)


def test_map_has_a_sidebar_listing_stations():
    recs, sysvm = load("partial_recovery")
    t = texts(layout.screen_map(recs, sysvm, "7:31pm", False))
    assert "WITHIN" in t


def test_map_markers_stay_left_of_the_sidebar():
    recs, sysvm = load("partial_recovery")
    cmds = layout.screen_map(recs, sysvm, "7:31pm", False)
    for c in cmds:
        if c[0] in ("rect", "frame") and c[2] < 110:
            assert c[1] + c[3] <= layout.MAP_W + 2


def test_map_in_bounds_for_all_fixtures():
    for f in ("outage", "busy", "partial_recovery", "full"):
        recs, sysvm = load(f)
        assert in_bounds(layout.screen_map(recs, sysvm, "7:31pm", 3))


def test_map_handles_missing_records():
    recs, sysvm = load("busy")
    assert in_bounds(layout.screen_map({}, sysvm, "7:31pm", False))


def test_map_projection_spans_the_region():
    # The 16 nearest stations sit within ~1.4km, so projected markers
    # should use most of the map area rather than clustering in a corner.
    recs, sysvm = load("busy")
    cmds = layout.screen_map(recs, sysvm, "7:31pm", False)
    xs = [c[1] for c in cmds if c[0] in ("rect", "frame") and c[1] < layout.MAP_W]
    assert max(xs) - min(xs) > layout.MAP_W * 0.5
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_layout_map.py -v`
Expected: FAIL with `AttributeError: module 'layout' has no attribute 'screen_map'`

- [ ] **Step 3: Append the implementation to `layout.py`**

`stations` is already imported at the top of `layout.py` from Task 10 — do not add
a second import here.

```python
MAP_W = 128
MAP_TOP = 26
MAP_BOTTOM = 112
DOT = 5


def screen_map(records, sys_vm, updated, offline, count=16):
    """Local map of the nearest `count` stations plus a ranked sidebar.

    The station network is nearly square (7.2 x 7.7 km) while the panel is
    2.31:1, so a map fills only the left third -- which conveniently leaves
    a sidebar rather than wasted space. The local view is used instead of
    all 84 stations because at a legible dot pitch the full network has ten
    overlapping pairs; the nearest 16 have none.
    """
    nearby = list(stations.STATIONS.items())[:count]
    lats = [m[stations.S_LAT] for _, m in nearby]
    lons = [m[stations.S_LON] for _, m in nearby]
    min_la, max_la = min(lats), max(lats)
    min_lo, max_lo = min(lons), max(lons)
    span_la = (max_la - min_la) or 1e-6
    span_lo = (max_lo - min_lo) or 1e-6

    inner_w = MAP_W - 2 * MARGIN - DOT
    inner_h = MAP_BOTTOM - MAP_TOP - DOT

    cmds = [("text", MARGIN, 6, "WITHIN 1.4 km", 2, BLACK)]
    cmds.append(("line", MAP_W + 4, MAP_TOP, MAP_W + 4, MAP_BOTTOM, LIGHT))

    ranked = []
    for sid, meta in nearby:
        x = MARGIN + int((meta[stations.S_LON] - min_lo) / span_lo * inner_w)
        y = MAP_TOP + int((1 - (meta[stations.S_LAT] - min_la) / span_la) * inner_h)
        rec = records.get(sid) or {}
        bikes = rec.get("num_vehicles_available")
        bikes = bikes if isinstance(bikes, int) else 0
        if sid == stations.HOME_ID:
            cmds.append(("frame", x, y, DOT + 2, DOT + 2, BLACK))
        elif bikes > 0:
            cmds.append(("rect", x, y, DOT, DOT, BLACK))
            ranked.append((bikes, meta[stations.S_NAME], meta[stations.S_DIST]))
        else:
            cmds.append(("rect", x + 1, y + 1, 2, 2, MID))

    sx = MAP_W + 12
    y = MAP_TOP + 4
    ranked.sort(reverse=True)
    if ranked:
        for bikes, name, dist in ranked[:3]:
            cmds.append(("text", sx, y, model.truncate(name, SIDEBAR_CHARS), 1, BLACK))
            cmds.append(("text", sx, y + 12, "%d bikes   %d m" % (bikes, dist), 1, MID))
            y += 30
    else:
        cmds.append(("text", sx, y, "no bikes nearby", 1, BLACK))

    cmds.extend(footer("", "offline %dm" % offline if offline else updated, 116))
    return cmds
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_layout_map.py -v`
Expected: 7 tests PASS

- [ ] **Step 5: Commit**

```bash
git add layout.py tests/test_layout_map.py
git commit -m "Add local map screen

Shows the 16 nearest stations, all within 1.4km. The full 84-station map
was rejected because at a legible 4px dot pitch it has ten overlapping
pairs and West Campus becomes a blob; the local view has none.

The near-square network against a 2.31:1 panel leaves room for a ranked
sidebar rather than wasted space."
```

---

### Task 14: PNG preview backend

**Files:**
- Create: `tools/preview.py`
- Test: `tests/test_preview.py`

**Interfaces:**
- Consumes: `layout.screen_*` display lists.
- Produces: `render_png(cmds, path)`; CLI `python3 tools/preview.py [fixture]` writing `preview/*.png`.

- [ ] **Step 1: Write the failing test**

`tests/test_preview.py`:
```python
import os

from tools import preview


def test_render_png_writes_a_correctly_sized_image(tmp_path):
    from PIL import Image
    cmds = [
        ("rect", 10, 10, 20, 20, 3),
        ("frame", 40, 10, 20, 20, 1),
        ("line", 0, 0, 100, 50, 2),
        ("text", 5, 60, "hello", 2, 3),
    ]
    out = tmp_path / "t.png"
    preview.render_png(cmds, str(out))
    assert out.exists()
    img = Image.open(out)
    assert img.size == (296, 128)


def test_all_screens_render_for_every_fixture(tmp_path):
    written = preview.render_all(outdir=str(tmp_path))
    assert len(written) >= 20
    for p in written:
        assert os.path.getsize(p) > 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_preview.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools'`

- [ ] **Step 3: Write the implementation**

Create empty `tools/__init__.py`, then `tools/preview.py`:
```python
"""Render layout display lists to PNG on the host.

The MagTag is often unplugged, and e-ink is slow to iterate on. This is a
second backend for the SAME display list render.py consumes, so previews
cannot drift from the panel.

Usage:  python3 tools/preview.py            # every screen, every fixture
        python3 tools/preview.py busy       # one fixture
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import layout  # noqa: E402
import model  # noqa: E402

# 2-bit panel: index 0..3 maps white -> black.
GRAYS = ((255, 255, 255), (190, 190, 190), (120, 120, 120), (0, 0, 0))

FIXTURES = ("outage", "busy", "full", "broken_docks", "single_bike", "partial_recovery")


def _font(scale):
    # terminalio is a fixed 6x14 cell; DejaVuSansMono is the closest host
    # equivalent. Sizes are chosen so widths land near 6px per char per scale.
    for path in (
        "/System/Library/Fonts/Supplemental/DejaVuSansMono.ttf",
        "/Library/Fonts/DejaVuSansMono.ttf",
    ):
        if os.path.exists(path):
            return ImageFont.truetype(path, 11 * scale)
    return ImageFont.load_default()


def render_png(cmds, path):
    img = Image.new("RGB", (layout.WIDTH, layout.HEIGHT), GRAYS[0])
    d = ImageDraw.Draw(img)
    for c in cmds:
        kind = c[0]
        if kind == "rect":
            _, x, y, w, h, g = c
            if w > 0 and h > 0:
                d.rectangle([x, y, x + w - 1, y + h - 1], fill=GRAYS[g])
        elif kind == "frame":
            _, x, y, w, h, g = c
            d.rectangle([x, y, x + w - 1, y + h - 1], outline=GRAYS[g])
        elif kind == "line":
            _, x0, y0, x1, y1, g = c
            d.line([x0, y0, x1, y1], fill=GRAYS[g])
        elif kind == "text":
            _, x, y, s, scale, g = c
            d.text((x, y), s, font=_font(scale), fill=GRAYS[g])
    img.save(path)
    return path


def render_all(outdir="preview", fixtures=FIXTURES):
    os.makedirs(outdir, exist_ok=True)
    written = []
    for name in fixtures:
        with open("fixtures/%s.json" % name) as f:
            recs = model.index_records(json.load(f))
        sysvm = model.system_vm(recs)
        home = model.station_vm("14", recs.get("14"))
        nb = model.station_vm("44", recs.get("44"))
        near = model.nearest_with_bikes(recs, 3)
        screens = {
            "a1_glance": layout.screen_glance(home, sysvm, (2, 20), "7:31pm", "A again ›", False),
            "a2_detail": layout.screen_detail(home, (2, 20), "7:31pm", False),
            "b1_glance": layout.screen_glance(nb, sysvm, None, "7:31pm", "B again ›", False),
            "d1_nearest": layout.screen_nearest(near, sysvm, "7:31pm", False),
            "d2_health": layout.screen_health(sysvm, "7:31pm", False),
            "d3_map": layout.screen_map(recs, sysvm, "7:31pm", False),
        }
        for key, cmds in screens.items():
            written.append(render_png(cmds, os.path.join(outdir, "%s_%s.png" % (name, key))))
    return written


if __name__ == "__main__":
    picked = (sys.argv[1],) if len(sys.argv) > 1 else FIXTURES
    for p in render_all(fixtures=picked):
        print(p)
```

- [ ] **Step 4: Run tests and generate previews**

Run: `python3 -m pytest tests/test_preview.py -v && python3 tools/preview.py`
Expected: 2 tests PASS; 36 PNGs written to `preview/`

- [ ] **Step 5: Visually inspect the previews**

Open `preview/busy_a1_glance.png`, `preview/busy_a2_detail.png`, `preview/broken_docks_a1_glance.png`, `preview/partial_recovery_d3_map.png`. Confirm: no overlapping text, the slot row is centred, e-bike pills are visibly darker than classic, broken-dock slashes are legible, and nothing is clipped at the panel edge. Adjust `layout.py` constants and re-run if not.

- [ ] **Step 6: Commit**

```bash
git add tools/__init__.py tools/preview.py tests/test_preview.py preview/
git commit -m "Add PNG preview backend

Second backend for the same display list render.py consumes, so previews
cannot drift from the panel. Lets all six screens be verified against
every fixture with the MagTag unplugged, and turns a slow e-ink
iteration loop into an instant one."
```

---

### Task 15: displayio backend

**Files:**
- Create: `render.py`

**Interfaces:**
- Consumes: `layout.screen_*` display lists.
- Produces: `Renderer(display)` with `.draw(cmds)` and `.refresh()`.

*Cannot be unit-tested on the host — `displayio` exists only on the device. Verified in Task 18.*

- [ ] **Step 1: Write the implementation**

`render.py`:
```python
"""displayio backend: turns a layout display list into panel pixels.

The host counterpart is tools/preview.py. Both consume the same display
list, so anything verified as a PNG renders identically here.
"""

import displayio
import terminalio
import vectorio
from adafruit_display_text import label

# 2-bit greyscale palette, index 0..3 = white -> black.
_LEVELS = (0xFFFFFF, 0xBBBBBB, 0x777777, 0x000000)


class Renderer:
    def __init__(self, display):
        self.display = display
        self._palette = displayio.Palette(4)
        for i, colour in enumerate(_LEVELS):
            self._palette[i] = colour
        self._root = displayio.Group()
        display.root_group = self._root

    def _clear(self):
        while len(self._root):
            self._root.pop()

    def draw(self, cmds):
        """Rebuild the whole scene. E-ink redraws fully anyway, so there is
        no benefit to diffing groups -- and a fresh group avoids leaking
        TileGrids across screen changes."""
        self._clear()
        bg = vectorio.Rectangle(
            pixel_shader=self._palette, width=296, height=128, x=0, y=0, color_index=0
        )
        self._root.append(bg)

        for c in cmds:
            kind = c[0]
            if kind == "rect":
                _, x, y, w, h, g = c
                if w > 0 and h > 0:
                    self._root.append(vectorio.Rectangle(
                        pixel_shader=self._palette, width=w, height=h,
                        x=x, y=y, color_index=g,
                    ))
            elif kind == "frame":
                _, x, y, w, h, g = c
                if w > 0 and h > 0:
                    for rx, ry, rw, rh in (
                        (x, y, w, 1), (x, y + h - 1, w, 1),
                        (x, y, 1, h), (x + w - 1, y, 1, h),
                    ):
                        self._root.append(vectorio.Rectangle(
                            pixel_shader=self._palette, width=rw, height=rh,
                            x=rx, y=ry, color_index=g,
                        ))
            elif kind == "line":
                _, x0, y0, x1, y1, g = c
                self._root.append(vectorio.Polygon(
                    pixel_shader=self._palette,
                    points=[(x0, y0), (x1, y1), (x1, y1 + 1), (x0, y0 + 1)],
                    x=0, y=0, color_index=g,
                ))
            elif kind == "text":
                _, x, y, s, scale, g = c
                self._root.append(label.Label(
                    terminalio.FONT, text=s, scale=scale,
                    color=_LEVELS[g], anchor_point=(0, 0), anchored_position=(x, y),
                ))

    def refresh(self):
        """Refresh the panel. Caller must check display.time_to_refresh first;
        refreshing inside the ~180s cooldown raises RuntimeError."""
        self.display.refresh()
```

- [ ] **Step 2: Verify it imports cleanly as text**

Run: `python3 -c "import ast; ast.parse(open('render.py').read()); print('syntax OK')"`
Expected: `syntax OK` (a host import would fail on `displayio`, which is expected)

- [ ] **Step 3: Confirm the host modules stay hardware-free**

Run: `python3 -m pytest -v`
Expected: every test still passes — `render.py` is imported by nothing on the host

- [ ] **Step 4: Commit**

```bash
git add render.py
git commit -m "Add displayio backend

Rebuilds the whole scene per draw rather than diffing groups: e-ink
redraws fully regardless, and a fresh group avoids leaking TileGrids
across screen changes.

Cannot be unit-tested on the host -- displayio exists only on the
device. Behaviour is verified via the PNG backend, which consumes the
identical display list."
```

---

### Task 16: NeoPixel glow

**Files:**
- Create: `glow.py`
- Test: `tests/test_glow_levels.py`

**Interfaces:**
- Produces: `BRIGHTNESS_LEVELS = (0.0, 0.10, 0.35, 1.0)`, `next_level(i) -> int`, `read_level(nvm) -> int`, `write_level(nvm, i)`, `Glow(peripherals, nvm)` with `.set_state(name, rgb, motion)`, `.cycle_brightness()`, `.tick(now)`.

- [ ] **Step 1: Write the failing test**

`tests/test_glow_levels.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_glow_levels.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'glow'`

- [ ] **Step 3: Write the implementation**

`glow.py`:
```python
"""NeoPixel ambient glow with NVM-persisted brightness.

Brightness lives in microcontroller.nvm rather than a file: writing to
CIRCUITPY from code.py requires storage.remount, which flips the drive
read-only to the host Mac and breaks sync.sh. NVM is writable at runtime
and invisible to the filesystem.

The pure helpers here are host-testable; the Glow class needs hardware.
"""

import math

BRIGHTNESS_LEVELS = (0.0, 0.10, 0.35, 1.0)
DEFAULT_LEVEL = 1
MAGIC = 0xB1


def next_level(i):
    return (i + 1) % len(BRIGHTNESS_LEVELS)


def read_level(nvm):
    if not nvm or len(nvm) < 2 or nvm[0] != MAGIC:
        return DEFAULT_LEVEL
    value = nvm[1]
    return value if 0 <= value < len(BRIGHTNESS_LEVELS) else DEFAULT_LEVEL


def write_level(nvm, i):
    if nvm is None or len(nvm) < 2:
        return
    nvm[0:2] = bytes((MAGIC, i))


def motion_scale(motion, t):
    """Brightness multiplier for the animation at time `t` seconds."""
    if motion == "pulse":
        return 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 1.2))
    if motion == "breathe":
        return 0.25 + 0.45 * (0.5 + 0.5 * math.sin(t * 0.5))
    return 1.0


class Glow:
    """Drives the four NeoPixels. Requires hardware."""

    def __init__(self, peripherals, nvm):
        self.p = peripherals
        self.nvm = nvm
        self.level = read_level(nvm)
        self.rgb = (0, 0, 0)
        self.motion = "steady"
        self.p.neopixel_disable = False
        self._apply(1.0)

    def _apply(self, scale):
        base = BRIGHTNESS_LEVELS[self.level] * scale
        self.p.neopixels.brightness = max(0.0, min(1.0, base))
        self.p.neopixels.fill(self.rgb)

    def set_state(self, name, rgb, motion):
        self.rgb = rgb
        self.motion = motion
        self._apply(1.0)

    def cycle_brightness(self):
        self.level = next_level(self.level)
        write_level(self.nvm, self.level)
        if BRIGHTNESS_LEVELS[self.level] == 0.0:
            # Acknowledge the press before going dark, or the button feels dead.
            self.p.neopixels.brightness = 0.08
            self.p.neopixels.fill(self.rgb)
        self._apply(1.0)
        return self.level

    def tick(self, now):
        if self.motion != "steady" and BRIGHTNESS_LEVELS[self.level] > 0:
            self._apply(motion_scale(self.motion, now))
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_glow_levels.py -v`
Expected: 9 tests PASS

- [ ] **Step 5: Commit**

```bash
git add glow.py tests/test_glow_levels.py
git commit -m "Add NeoPixel glow with NVM-persisted brightness

Brightness lives in microcontroller.nvm, not a file: writing to CIRCUITPY
from code.py needs storage.remount, which flips the drive read-only to the
host and breaks sync.sh.

At the off step the pixels flash once dimly before going dark, so the
button never feels unresponsive."
```

---

### Task 17: Main loop

**Files:**
- Create: `main.py` (the entry point — **not** `code.py`, see Global Constraints)
- Delete: `archive/button_demo.py` stays archived; nothing at the repo root may be named `code.py`
- Test: `tests/test_screen_machine.py`

**Interfaces:**
- Produces: `ScreenMachine()` in `model.py` with `.press(button, now)`, `.tick(now)`, `.current` → `(button, depth)`; `code.py` wires it to hardware.

- [ ] **Step 1: Write the failing test**

`tests/test_screen_machine.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_screen_machine.py -v`
Expected: FAIL with `AttributeError: module 'model' has no attribute 'ScreenMachine'`

- [ ] **Step 3: Append `ScreenMachine` to `model.py`**

```python
IDLE_RETURN = 600

_DEPTHS = {"A": 2, "B": 2, "D": 3}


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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_screen_machine.py -v`
Expected: 8 tests PASS

- [ ] **Step 5: Write `main.py`**

```python
"""CapMetro Bikeshare tracker for the Adafruit MagTag.

A: W 26th/Nueces (glance / detail)   B: Dean Keeton/Whitis (glance / detail)
C: NeoPixel brightness               D: nearest bike / system health / map

Named main.py, not code.py: CircuitPython accepts either, but code.py
shadows the CPython stdlib `code` module and breaks the host test suite.

See BIKESHARE_SPEC.md. Pure logic lives in model.py and layout.py and is
unit-tested on the host; this file only wires it to hardware.
"""

import gc
import ssl
import time

import microcontroller
import socketpool
import wifi
from adafruit_magtag.magtag import MagTag
import adafruit_requests

import bikeshare
import glow as glow_mod
import layout
import model
import render
import stations

POLL_INTERVAL = 60
BUTTON_POLL = 0.05
USE_FIXTURE = None  # set to e.g. "busy" to run without a network

magtag = MagTag()
renderer = render.Renderer(magtag.display)
glow = glow_mod.Glow(magtag.peripherals, microcontroller.nvm)
machine = model.ScreenMachine()
deltas = model.DeltaTracker()

session = None
if USE_FIXTURE is None:
    pool = socketpool.SocketPool(wifi.radio)
    session = adafruit_requests.Session(pool, ssl.create_default_context())
client = bikeshare.FeedClient(session=session, fixture=USE_FIXTURE)

records = {}
sys_vm = model.system_vm({})
last_poll = -POLL_INTERVAL
last_signature = None
pending = None


def buttons_down():
    p = magtag.peripherals
    for name, is_down in (
        ("A", p.button_a_pressed), ("B", p.button_b_pressed),
        ("C", p.button_c_pressed), ("D", p.button_d_pressed),
    ):
        if is_down:
            return name
    return None


def build_screen(now):
    """Return (display_list, signature). The signature is hashed so the
    panel only refreshes when something visibly changed."""
    button, depth = machine.current
    offline = client.stale_minutes(now) if client.is_stale(now) else False
    updated = model.format_local_time(
        (records.get(stations.HOME_ID) or {}).get("last_reported")
    )
    if button in ("A", "B"):
        sid = stations.HOME_ID if button == "A" else stations.NEIGHBOR_ID
        vm = model.station_vm(sid, records.get(sid))
        delta = deltas.delta(sid, now)
        if depth == 0:
            cmds = layout.screen_glance(
                vm, sys_vm, delta, updated, "%s again ›" % button, offline
            )
        else:
            cmds = layout.screen_detail(vm, delta, updated, offline)
    elif depth == 0:
        cmds = layout.screen_nearest(
            model.nearest_with_bikes(records, 3), sys_vm, updated, offline
        )
    elif depth == 1:
        cmds = layout.screen_health(sys_vm, updated, offline)
    else:
        cmds = layout.screen_map(records, sys_vm, updated, offline)
    return cmds, (button, depth, offline, updated, str(cmds))


def poll(now):
    global records, sys_vm, last_poll
    if client.failures and now - last_poll < client.backoff_s:
        return
    last_poll = now
    doc = client.fetch(now)
    if doc is None:
        return
    records = model.index_records(doc)
    sys_vm = model.system_vm(records)
    for sid in (stations.HOME_ID, stations.NEIGHBOR_ID):
        rec = records.get(sid)
        if rec:
            deltas.record(sid, model._int(rec, "num_vehicles_available"), now)
    doc = None
    gc.collect()


def apply_glow(now):
    home = model.station_vm(stations.HOME_ID, records.get(stations.HOME_ID))
    name, rgb, motion = model.glow_state(home, sys_vm, client.is_stale(now))
    glow.set_state(name, rgb, motion)


def redraw(now):
    global last_signature, pending
    cmds, signature = build_screen(now)
    if signature == last_signature:
        pending = None
        return
    if magtag.display.time_to_refresh > 0:
        pending = signature  # queue; the cooldown has not expired
        return
    renderer.draw(cmds)
    renderer.refresh()
    last_signature = signature
    pending = None
    gc.collect()


poll(time.monotonic())
apply_glow(time.monotonic())
redraw(time.monotonic())

while True:
    now = time.monotonic()

    button = buttons_down()
    if button is not None:
        if button == "C":
            glow.cycle_brightness()
        elif machine.press(button, now):
            redraw(now)
        while buttons_down() is not None:
            time.sleep(0.02)

    if now - last_poll >= POLL_INTERVAL:
        poll(now)
        apply_glow(now)
        redraw(now)

    if machine.tick(now):
        redraw(now)

    if pending is not None and magtag.display.time_to_refresh == 0:
        redraw(now)

    glow.tick(now)
    time.sleep(BUTTON_POLL)
```

- [ ] **Step 6: Verify syntax and full suite**

Run: `python3 -c "import ast; ast.parse(open('main.py').read()); print('syntax OK')" && python3 -m pytest -v`
Expected: `syntax OK`; every test passes

- [ ] **Step 7: Commit**

```bash
git add main.py model.py tests/test_screen_machine.py
git commit -m "Add main loop and screen state machine

Navigation is a pure state machine in model.py so every transition --
second-press detail, D's three-way cycle, C never changing screens, the
10-minute idle return -- is unit-tested without hardware.

The panel refreshes only when the rendered content actually changed, and
presses landing inside the 180s e-ink cooldown are queued rather than
dropped."
```

---

### Task 18: Deployment, diagnostics, and hardware verification

**Files:**
- Modify: `sync.sh`
- Create: `tools/wifi_scan.py`
- Create: `README.md`

**REQUIRES HARDWARE.** Steps 1–4 can be done unplugged; steps 5–8 need the MagTag connected.

- [ ] **Step 1: Rewrite `sync.sh`**

```bash
#!/bin/bash
# Copy the project to the MagTag and flush it to disk.
# macOS buffers writes to CIRCUITPY; without the sync the board can reboot
# into a half-written file and land in the CircuitPython safe-mode REPL.
set -euo pipefail

VOLUME=/Volumes/CIRCUITPY
SRC="$(cd "$(dirname "$0")" && pwd)"

if [ ! -d "$VOLUME" ]; then
  echo "CIRCUITPY not mounted. Plug in the MagTag." >&2
  exit 1
fi

# CircuitPython prefers code.py over main.py, so a stale code.py from the
# factory demo would silently shadow everything we deploy.
rm -f "$VOLUME/code.py"

for f in main.py model.py layout.py render.py glow.py bikeshare.py stations.py; do
  cp "$SRC/$f" "$VOLUME/$f"
done

# Fixtures are only needed when main.py sets USE_FIXTURE.
if [ "${WITH_FIXTURES:-0}" = "1" ]; then
  mkdir -p "$VOLUME/fixtures"
  cp "$SRC"/fixtures/*.json "$VOLUME/fixtures/"
fi

sync
echo "Deployed to $VOLUME"
df -h "$VOLUME" | tail -1
```

- [ ] **Step 2: Write `tools/wifi_scan.py`**

```python
"""Diagnostic: list visible networks with auth mode and band.

Copy to CIRCUITPY as code.py when a network will not connect. CircuitPython
cannot join WPA2-Enterprise or captive-portal networks -- wifi.radio.connect
takes no identity or EAP parameters -- so this distinguishes "wrong password"
from "impossible network".

The ESP32-S2 is 2.4GHz only and cannot see 5GHz networks at all.
"""

import time

import wifi

print("MAC:", ":".join("%02X" % b for b in wifi.radio.mac_address))
print()
print("%-32s %-6s %-5s %s" % ("SSID", "RSSI", "CH", "AUTH"))
for net in wifi.radio.start_scanning_networks():
    auth = ", ".join(str(a).split(".")[-1] for a in net.authmode)
    print("%-32s %-6d %-5d %s" % (net.ssid[:32], net.rssi, net.channel, auth))
wifi.radio.stop_scanning_networks()
print()
print("ENTERPRISE => cannot connect. OPEN with a login page => cannot connect.")
print("WPA2/PSK => works. Register the MAC above if the network needs it.")

while True:
    time.sleep(10)
```

- [ ] **Step 3: Write `README.md`**

```markdown
# MagTag Bikeshare Tracker

Live CapMetro Bikeshare availability for **W 26th/Nueces** (station 14) on an
Adafruit MagTag.

| Button | Press 1 | Press 2 | Press 3 |
|---|---|---|---|
| A | W 26th/Nueces glance | detail | back to glance |
| B | Dean Keeton/Whitis glance | detail | back to glance |
| C | NeoPixel brightness: off → 10% → 35% → 100% | | |
| D | nearest bike | system health | local map |

Reverts to A after 10 idle minutes. The glow always reflects the home station.

## Develop

```bash
python3 -m pytest              # all host tests
python3 tools/preview.py       # render every screen to preview/*.png
./sync.sh                      # deploy to a mounted MagTag
WITH_FIXTURES=1 ./sync.sh      # also copy fixtures for offline mode
```

Set `USE_FIXTURE = "busy"` in `main.py` to run without a network.

The entry point is `main.py`, not `code.py`: CircuitPython accepts either, but
`code.py` shadows the CPython stdlib `code` module and breaks the host test suite.
`sync.sh` deletes any stale `code.py` from the device, since CircuitPython would
otherwise prefer it.

## Regenerate static data

```bash
python3 tools/gen_stations.py  # rebuild stations.py from the live feed
python3 tools/gen_fixtures.py  # recapture test fixtures
```

## Architecture

`model.py` and `layout.py` are pure and hardware-free — every decision and every
screen is unit-tested on the host. `layout.py` emits a display list consumed by two
backends: `render.py` (displayio, device) and `tools/preview.py` (Pillow, host).

## Network

Requires **2.4 GHz WPA2-Personal**. CircuitPython cannot join WPA2-Enterprise or
captive-portal networks. Put credentials in `settings.toml` on the device:

```toml
CIRCUITPY_WIFI_SSID = "..."
CIRCUITPY_WIFI_PASSWORD = "..."
```

If a network won't connect, deploy `tools/wifi_scan.py` as `code.py` to see each
network's auth mode. Board MAC: `0C:CA:FD:3F:C0:F4`.
```

- [ ] **Step 4: Commit the unplugged work**

```bash
chmod +x sync.sh
git add sync.sh tools/wifi_scan.py README.md
git commit -m "Add deployment script, WiFi diagnostic, and README

sync.sh copies all device modules and keeps the flush that stops a
half-written file from booting into safe mode. Fixtures are opt-in via
WITH_FIXTURES=1 so the device stays lean in normal use."
```

- [ ] **Step 5: Deploy to hardware**

Run: `./sync.sh`
Expected: files copied; free space reported comfortably above 300 KB

- [ ] **Step 6: Watch the first boot on serial**

Run:
```bash
python3 - <<'EOF'
import serial, time
s = serial.Serial('/dev/cu.usbmodemC7FD1A10E9051', 115200, timeout=1)
t0 = time.time()
while time.time() - t0 < 90:
    d = s.read(4000)
    if d:
        print(d.decode('utf-8', 'replace'), end='')
s.close()
EOF
```
Expected: no traceback. Any `MemoryError`, `ImportError`, or `RuntimeError` must be fixed before continuing.

- [ ] **Step 7: Verify each screen against its PNG**

Press A, A, B, B, D, D, D and compare each to the matching file in `preview/`. Confirm the slot row is centred, e-bike pills read darker than classic, broken-dock slashes are visible, and no text is clipped. Press C four times and confirm the pixels step off → dim → medium → full. Power-cycle and confirm the brightness level persisted.

- [ ] **Step 8: Commit any fixes and tag**

```bash
git add -A
git commit -m "Fix issues found in hardware verification"
git tag v1.0-hardware-verified
```

---

## Status as of 2026-08-01

**Tasks 1–17 complete and committed.** 135 host tests pass. All six screens rendered
to PNG and visually reviewed across six fixtures.

Four defects were found during execution that the plan had not anticipated:

1. `code.py` shadowed the CPython stdlib `code` module, turning pytest failures into
   `INTERNALERROR`. Entry point renamed to `main.py`.
2. Unicode glyphs (`⚡ ↑ … ›`) render in the Pillow preview but are missing from
   `terminalio.FONT`. Switched to ASCII, guarded by a test walking every screen.
3. The preview used a proportional host font, so overflowing layouts looked fine.
   Now draws character-by-character at exactly `6px * scale`.
4. The map sidebar excluded the home station and the outage screen omitted its
   timestamp — both fixed with regression tests.

**Remaining: Task 18 steps 5–8 only**, all hardware-gated.

## Deferred until the MagTag is reconnected

Tasks 1–17 and Task 18 steps 1–4 need no hardware. Task 18 steps 5–8 are the only
hardware-gated work: first-boot serial check, visual comparison of all six screens
against their PNGs, and the brightness-persistence power-cycle test.

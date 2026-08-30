# MagTag Bikeshare Tracker

Live CapMetro Bikeshare availability for **W 26th/Nueces** (station 14, 2600 Nueces
St, 13 docks) on an Adafruit MagTag 2.9" grayscale.

| Button | Press 1 | Press 2 | Press 3 |
|---|---|---|---|
| **A** | W 26th/Nueces glance | detail | back to glance |
| **B** | Dean Keeton/Whitis glance | detail | back to glance |
| **C** | NeoPixel brightness: off → 10% → 35% → 100% | | |
| **D** | nearest bike | system health | local map |

Reverts to A after 10 idle minutes. The glow always reflects the **home** station,
whatever is on screen.

### The slot row

Each pill is one dock, using all four of the panel's gray levels:

| | |
|---|---|
| solid black | e-bike (`EFIT`/`BOOST`/`COSMO`/`ASTRO`) |
| mid gray | classic bike (`FIT`/`ICONIC`/`METRO`) |
| light gray + slash | broken bike — present, occupying a dock, not rentable |
| hollow | open dock |
| hollow + slash | broken dock |

The grammar: **filled = a bike is here, hollow = no bike; a slash means broken.**

Bikes pack left — GBFS reports counts, not physical positions, so bike placement is
not real. Broken docks *are* a fixed physical property, so they pin to the tail and
hold a stable position across refreshes.

**"1 e-bike and 1 broken bike" means two bikes.** GBFS keeps
`num_vehicles_available` and `num_vehicles_disabled` disjoint, and a broken bike
occupies a dock — the identity `available + disabled + docks_open + docks_disabled
== capacity` holds at every station. The detail screen spells out the total
("2 bikes in the rack, 1 rentable") whenever a broken bike is present.

### The glow

First match wins:

The **colour** says what is going on; the **number lit** counts rentable bikes,
capped at four and filling from the left.

| Condition | Colour | Lit |
|---|---|---|
| no data ever fetched | yellow, breathing | 4 |
| system-wide outage | purple, slow pulse | 4 |
| home station not lending | blue | 4 |
| home station empty | red | 1 |
| e-bike available | green | 1-4 = bike count |
| last bike (classic) | amber | 1 |
| 2+ classic bikes | white | 2-4 = bike count |

So three green lights means three bikes. A **full** bar of purple, blue, or yellow is
a status rather than a count -- those states have no meaningful number.

An empty station keeps one red light rather than going dark, since zero lit would be
indistinguishable from the device being unplugged.

Stale data (no successful fetch in 10 min) keeps the colour and switches to a slow
breathe, so a frozen display is visibly distinct from a live one. Yellow is reserved
for "never fetched anything": without it, an unreachable feed looked identical to a
closed station, because with no records every station reads OFFLINE.

Hardware pixel 0 is the **rightmost** when facing the display (verified on the
board; Adafruit's pinout does not say). `glow.LEFT_TO_RIGHT` flips it.

## Develop

```bash
python3 -m pytest              # 133 host tests, no hardware needed
python3 tools/preview.py       # render every screen to preview/*.png
python3 tools/preview.py busy  # just one fixture
./sync.sh                      # deploy to a mounted MagTag
WITH_FIXTURE=busy ./sync.sh    # also copy one fixture for offline mode
```

Set `USE_FIXTURE = "busy"` in `main.py` to run with no network.

The entry point is `main.py`, **not** `code.py`. CircuitPython accepts either, but
`code.py` shadows the CPython stdlib `code` module (which `pdb` imports), turning
every pytest failure into `INTERNALERROR`. CircuitPython *prefers* `code.py` when
both exist, so `sync.sh` deletes any stale one from the device.

## Regenerate static data

```bash
python3 tools/gen_stations.py  # rebuild stations.py from the live feed
python3 tools/gen_fixtures.py  # recapture test fixtures
```

## Architecture

`model.py` and `layout.py` are pure and hardware-free — every decision and every
screen is unit-tested on the host. `layout.py` emits a **display list** of drawing
primitives consumed by two thin backends:

- `render.py` → displayio, on the device
- `tools/preview.py` → Pillow → PNG, on the host

Because both read the same list, PNG previews cannot drift from the panel.

One caveat that bit during development: the preview font has glyphs that
`terminalio.FONT` lacks, so it is *more* capable than the real backend. All display
text is therefore ASCII, enforced by `tests/test_layout_ascii.py`, which walks every
rendered screen. `tools/glyph_probe.py` checks on-device availability if you want to
re-enable the nicer characters.

`station_information` (68 KB) is baked into `stations.py` at build time with
distances precomputed; only the 37 KB `station_status` feed is fetched at runtime.
Measured on hardware: 3.4 s fetch (TLS dominates), 0.16 s parse, 168 KB peak of a
2.0 MB heap.

## Network

Requires **2.4 GHz WPA2-Personal**. CircuitPython cannot join WPA2-Enterprise or
captive-portal networks — `wifi.radio.connect()` takes no identity or EAP parameter.
Credentials go in `settings.toml` on the device (never committed):

```toml
CIRCUITPY_WIFI_SSID = "..."
CIRCUITPY_WIFI_PASSWORD = "..."
```

CircuitPython reads these at boot, before `main.py` runs, so there is no connection
code in this project.

If a network won't connect, deploy `tools/wifi_scan.py` as `main.py` to see every
visible network's auth mode and band. Board MAC: `0C:CA:FD:3F:C0:F4` — register it
if the network requires device registration.

## Current system state

A May 2026 fire at CapMetro's Ben White facility destroyed battery and charging
infrastructure; the whole system was suspended. Phased restoration began 2026-08-11,
with full restoration targeted for end of 2026.

No dates are hardcoded. The outage banner is derived from live data (zero bikes at
every station) and clears itself as the fleet returns.

# MagTag Bikeshare Station Tracker — Spec

**Date:** 2026-08-01
**Device:** Adafruit MagTag 2.9" grayscale (ESP32-S2), CircuitPython 10.2.1
**Target station:** CapMetro Bikeshare `station_id: "14"` — W 26th/Nueces, 2600 Nueces St, capacity 13

---

## 1. Purpose

An always-on desk/shelf display showing live bike availability at the user's home
bikeshare station, with one-button access to a neighboring station, a system-wide
overview, and a walkable local map. Ambient NeoPixel glow communicates home-station
state from across the room without reading the panel.

---

## 2. Data source

**Feed:** GBFS v3.0, PBSC platform.
Discovery: `https://austin.publicbikesystem.net/customer/gbfs/v3.0/gbfs.json`

| Endpoint | Size | Use |
|---|---|---|
| `station_information` | 68 KB | **Build time only** — baked into `stations.py` |
| `station_status` | 37 KB | **Runtime** — fetched every 60 s |

Feed TTL is 11–30 s. `system_alerts` is **not** published by this system.

### 2.1 Fields consumed

From `station_status` (per station):

| Field | Use |
|---|---|
| `num_vehicles_available` | Primary bike count |
| `num_vehicles_disabled` | "broken bikes" |
| `num_docks_available` | "docks open" |
| `num_docks_disabled` | "docks broken" — rendered as its own slot state |
| `vehicle_types_available[]` | e-bike vs classic split |
| `is_installed` / `is_renting` / `is_returning` | Collapsed into one status word (§5.3) |
| `last_reported` | Per-station staleness |

From `station_information` (baked into `stations.py`):
`station_id`, `name` (en), `lat`, `lon`, `capacity`, `address`.

### 2.2 Vehicle type classification

| `vehicle_type_id` | Class |
|---|---|
| `EFIT`, `BOOST`, `COSMO`, `ASTRO` | **e-bike** (`propulsion_type: electric_assist`) |
| `FIT`, `ICONIC`, `METRO`, `METRO_CONNECTED` | **classic** (`propulsion_type: human`) |
| `CHLOE` | scooter — **excluded** (`form_factor: scooter_standing`) |

Classification is derived from `vehicle_types` at build time and frozen into
`stations.py` as two sets, so a new vehicle ID appearing later degrades to
"classic" rather than crashing.

### 2.3 Not available — explicitly out of scope

- **Per-dock physical position.** GBFS reports counts only. The slot row therefore
  packs bikes left; it does not claim real positions. Broken docks are the sole
  exception (see §5.2).
- **Per-bike battery percentage.** No `vehicle_status` / `free_bike_status` feed
  exists for this system.

### 2.4 Current system state

A May 2026 fire at CapMetro's Ben White facility destroyed battery and charging
infrastructure. As of 2026-08-01 all 84 stations report `is_renting: false` and
0 vehicles. Phased restoration begins 2026-08-11; full restoration targeted end of
2026. **No dates are hardcoded** — the outage banner is derived from live data
(§5.5) and clears itself as the fleet returns.

---

## 3. Hardware constraints

| Constraint | Value | Consequence |
|---|---|---|
| Panel | 296 × 128 px, 2-bit (4 gray levels) | Enough tonal range for 4 distinct slot states |
| E-ink refresh floor | **5.1 s measured** | Presses inside cooldown must queue |
| Free flash | ~531 KB | No large font/sprite assets |
| WiFi | 2.4 GHz only, **WPA2-Personal only** | No WPA2-Enterprise, no captive portals |
| Filesystem | Read-only to CircuitPython by default | Settings persist in `microcontroller.nvm` |
| Power | USB (any 5 V source; no host required) | Always awake; NeoPixels always available |

**Filesystem note:** `storage.remount()` would let the entry point write files but
flips CIRCUITPY read-only to the host Mac, breaking `sync.sh`. Brightness therefore
lives in NVM, which is writable at runtime and invisible to the filesystem.

**Entry point is `main.py`, not `code.py`.** CircuitPython accepts either, but
`code.py` shadows the CPython stdlib `code` module — which `pdb` imports — so any
`code.py` on the host `sys.path` turns pytest failures into `INTERNALERROR`.
CircuitPython prefers `code.py` when both exist, so `sync.sh` deletes any stale one
from the device.

---

## 4. Module structure

| File | Location | Role | Unit-testable on Mac |
|---|---|---|---|
| `main.py` | device | Main loop, button dispatch, refresh policy | no |
| `bikeshare.py` | device | HTTP fetch + extraction from `station_status` | with fixtures |
| `model.py` | device | **Pure**: raw counts → view-models, status words, deltas, glow state | **yes** |
| `layout.py` | device | **Pure**: view-model → display list of drawing primitives | **yes** |
| `render.py` | device | Display list → `displayio` (thin backend) | no |
| `glow.py` | device | NeoPixel color, brightness, NVM persistence | no |
| `stations.py` | device | Generated static station table | yes |
| `tools/gen_stations.py` | Mac | Regenerates `stations.py` from live feed | yes |
| `tools/preview.py` | Mac | Display list → PNG via Pillow (thin backend) | — |
| `tools/wifi_scan.py` | device | Diagnostic: prints visible SSIDs + authmode + band | no |
| `tests/` | Mac | pytest suite against `model.py` and `layout.py` | — |
| `fixtures/*.json` | device | Test data for offline development | — |

**Hard rule:** `model.py` and `layout.py` must never import `displayio`, `board`,
`neopixel`, or `wifi`. Everything that decides *what to show* lives in `model.py`;
everything that decides *where pixels go* lives in `layout.py`. Only the two thin
backends touch a rendering API.

### 4.1 Display list

`layout.py` returns a list of primitive tuples rather than drawing anything:

| Primitive | Form |
|---|---|
| Filled rectangle | `("rect", x, y, w, h, gray)` |
| Outlined rectangle | `("frame", x, y, w, h, gray)` |
| Line | `("line", x0, y0, x1, y1, gray)` |
| Text | `("text", x, y, string, scale, gray)` |

`gray` is `0..3` (0 = white, 3 = black), matching the panel's 2-bit palette.

Two backends consume this list: `render.py` on the device and `tools/preview.py` on
the Mac. Because both read the same list, PNG previews cannot drift from what the
panel shows — and every screen is verifiable without hardware attached.

### 4.2 `stations.py` generated contents

Per station: `id`, `name`, `lat`, `lon`, `capacity`, `address`, and
**`dist_m`** — precomputed metres from home station 14. Precomputing distance means
the "nearest bike" screen is a sort over 84 floats rather than 84 haversines on a
microcontroller.

Regeneration is a manual step (`python3 tools/gen_stations.py`), not automatic.

---

## 5. Display

### 5.1 Screen map

| Button | Press 1 | Press 2 | Press 3 |
|---|---|---|---|
| **A** | W 26th/Nueces — glance | W 26th/Nueces — detail | → glance |
| **B** | Dean Keeton/Whitis — glance | Dean Keeton/Whitis — detail | → glance |
| **C** | brightness cycle (**no screen change**) | | |
| **D** | nearest bike | system health | local map |

Station B is `station_id: "44"`, Dean Keeton/Whitis, capacity 19, 256 m from home.

After **600 s** with no button press, any screen reverts to A-glance. The NeoPixel
glow always reflects the **home** station regardless of the screen shown.

### 5.2 Slot row

A row of `capacity` slots. Bikes pack left. Broken docks render **in their true
index position** — a broken dock is a fixed physical property, so that position is
real, unlike bike positions.

**The GBFS capacity identity** (verified across all 86 live stations):

```
num_vehicles_available + num_vehicles_disabled
    + num_docks_available + num_docks_disabled  ==  capacity
```

`num_vehicles_disabled` counts bikes that are **present but unrentable**, each
occupying a dock. They are disjoint from `num_vehicles_available`: "1 e-bike and
1 broken bike" means **two physical bikes**, one rentable. The row must show both,
or it invents a free dock that a dead bike is sitting in.

| State | Rendering |
|---|---|
| e-bike | solid black fill |
| classic | solid mid-gray fill |
| **broken bike** | **light-gray fill, black outline, black diagonal slash** |
| open dock | white fill, gray 1 px outline |
| broken dock | white fill, black outline, black diagonal slash |

The grammar is learnable: **filled = a bike is here, hollow = no bike; a slash means
broken.** So filled+slash is a dead bike occupying a dock, hollow+slash is a dock
that cannot be used.

A broken bike is filled *light* gray rather than mid gray so it cannot be mistaken
for a rentable classic. GBFS publishes no type breakdown for disabled vehicles, so
the rendering is deliberately type-agnostic.

Broken docks use a slash rather than a cross-hatch: at 9–16 px wide, hatching turns
to mush on e-ink, while a slash reads as "crossed out" at any size.

**Geometry** (296 px panel, 8 px margins → 280 px usable):

```
pitch      = 280 // capacity
gap        = 5 if pitch >= 18 else 4 if pitch >= 13 else 3
pill_width = min(24, max(6, pitch - gap))
pitch      = min(pitch, pill_width + gap)      # re-tighten if clamped
row_width  = (capacity - 1) * pitch + pill_width
x0         = 8 + (280 - row_width) // 2        # row is centred
```

The 24 px clamp exists because low-capacity stations would otherwise produce absurd
pills — capacity 5 yields a raw pitch of 56 px. After clamping, pitch is re-tightened
so the row stays visually coherent rather than sparse, then centred.

| Capacity | Pitch | Pill width |
|---|---|---|
| 5 (system min) | 29 | 24 (clamped) |
| 13 (home) | 21 | 16 |
| 19 (Dean Keeton) | 14 | 10 |
| 25 (system max) | 11 | 8 |

Row height: 28 px on glance screens, 20 px on detail screens.

If `bikes + docks_open + docks_broken > capacity` (feed inconsistency), the row
truncates at `capacity` and the surplus is ignored rather than overflowing.

### 5.3 Status word

The three GBFS booleans collapse to one plain-English word. `renting` is never shown.

| `is_installed` | `is_renting` | `is_returning` | Word |
|---|---|---|---|
| true | true | true | `OPEN` |
| true | false | true | `RETURNS ONLY` |
| true | true | false | `RENTALS ONLY` |
| true | false | false | `CLOSED` |
| false | — | — | `OFFLINE` |

`OPEN` is omitted from the glance screen (it is the unremarkable default) and shown
on the detail screen. All other words appear on both.

### 5.4 Screen layouts

**A/B glance:**
```
┌───────────────────────────────────────────┐
│ W 26th/Nueces                             │
│                                           │
│  3 / 13  ██ ██ ▒▒ ┆┆ ┆┆ ┆┆ ▓▓ ┆┆ ┆┆       │
│  ⚡2 e-bikes ready           ↑2 in 20m    │
│          last updated 7:31pm · A again ›  │
└───────────────────────────────────────────┘
```

**A/B detail:**
```
┌───────────────────────────────────────────┐
│ W 26th/Nueces          RETURNS ONLY       │
│ ██ ██ ▒▒ ┆┆ ┆┆ ┆┆ ┆┆ ┆┆ ┆┆ ▓▓ ┆┆ ┆┆      │
│ ⚡2 e-bikes        9 docks open           │
│  1 classic        1 dock broken           │
│  0 broken bikes   ↑2 in the last 20m      │
│ 2600 Nueces St    last updated 7:31pm     │
└───────────────────────────────────────────┘
```

**D1 — nearest bike:** up to three closest stations with `num_vehicles_available > 0`,
sorted by precomputed `dist_m`, each with bike count, e-bike flag, and distance.
Footer: system-wide bike total. If fewer than three qualify, only those are listed.
If none qualify, the list is replaced by `no bikes anywhere in the system`.

**D2 — system health:** total bikes out, e-bike/classic split, stations renting of
84, total broken docks, and a fleet-restoration bar showing bikes out relative to
total system capacity (the sum of every `capacity` in `stations.py`, computed at
build time and stored as a single constant).

**D3 — local map:** the 16 nearest stations (all within ~1.4 km). Map occupies a
square region on the left (~120 px); a sidebar on the right lists the top stations
by bike count. Home marked with a ring; other stations are dots shaded by bike count
(solid = has bikes, hollow = empty).

The station network spans 7.2 × 7.7 km — nearly square — against a 2.31:1 panel, so
a full-system map would use only the left third. The local view is used instead: at
a legible 4 px dot pitch the full 84-station map has 10 overlapping pairs, while the
16-station local map has none.

### 5.5 System-outage banner

When **every** station in the feed reports 0 vehicles available, the glance screen
replaces the secondary line with a derived banner:

```
0 bikes at all 84 stations
system-wide outage
```

Derived from live data, so it appears and clears on its own. No dates are hardcoded.

### 5.6 Typography

`terminalio.FONT` only, at scales 1–3. No BDF font files — this avoids consuming
flash and removes an asset dependency. The large `3 / 13` figure is scale 3.

`terminalio.FONT` is a fixed 6 × 14 px cell, so text width is exactly
`6 * scale * len(text)` — width is computable without measuring, which is why layout
can live in a pure module.

### 5.7 Text truncation

Station names reach **45 characters** (`E 12th/San Jacinto @ State Capitol Visitors G`),
far wider than the panel. E-ink cannot scroll, so all text is truncated to fit its
region, with a trailing `…` when shortened.

| Region | Scale | Budget |
|---|---|---|
| Screen title (glance/detail header) | 2 | 24 chars |
| Nearest-bike list entry | 1 | 28 chars |
| Map sidebar entry | 1 | 18 chars |

Truncation is a pure function in `model.py` and is unit-tested, including the case
where the name is exactly at the limit.

**Address line:** station 44's `address` field is `"Dean Keeton/Whitis"` — identical
to its name. When address equals name, the address line is omitted rather than
printed twice.

---

## 6. NeoPixel glow

Persistent (not momentary). Reflects the **home** station at all times.

**Precedence — first match wins:**

| # | Condition | Color | Motion |
|---|---|---|---|
| 1 | System-wide outage (0 bikes at all stations) | purple `(120,0,160)` | slow pulse |
| 2 | Home station not lending (status ≠ `OPEN`/`RENTALS ONLY`) | blue `(0,80,255)` | steady |
| 3 | Home station has 0 bikes | red `(200,0,0)` | steady |
| 4 | Home station has ≥1 e-bike | green `(0,200,0)` | steady |
| 5 | Home station has exactly 1 bike (classic) | amber `(255,140,0)` | steady |
| 6 | Otherwise (≥2 classic bikes) | white `(160,160,160)` | steady |

Rule 2 exists so that "the station is closed" is never mistaken for "the station is
empty" — both would otherwise show red, but they call for different actions.

E-bike presence outranks the last-bike warning: knowing an e-bike is there is more
actionable than knowing supply is low.

**Stale data:** if no successful fetch for >600 s, the color is retained but motion
changes to a slow breathe, so a frozen display is visibly distinct from a real state.

### 6.1 Brightness (button C)

Cycles `off → 10% → 35% → 100% → off`. The pixels themselves show the new level
immediately. At the `off` step, they flash once briefly at low brightness before
going dark, so the press is still acknowledged.

**Persistence — `microcontroller.nvm`:**

| Byte | Value |
|---|---|
| 0 | magic `0xB1` |
| 1 | brightness index `0..3` |

If the magic byte does not match, brightness defaults to index 1 (10%). Survives
reboot and power loss with no host attached.

---

## 7. Runtime behavior

### 7.1 Loop timing

| Constant | Value |
|---|---|
| `BUTTON_POLL` | 0.05 s |
| `POLL_INTERVAL` | 60 s |
| E-ink cooldown | 5.1 s measured, enforced via `display.time_to_refresh` |
| `IDLE_RETURN` | 600 s |
| `STALE_AFTER` | 600 s |

### 7.2 Refresh policy

Data is polled every 60 s, but the panel refreshes only when **the rendered content
actually changed** — the view-model is hashed and compared against what is currently
displayed. This avoids pointless e-ink flashing when counts are static.

Button presses force a screen change. A press landing inside the panel cooldown is
**queued** and applied when the cooldown expires; NeoPixel feedback is immediate, since
the panel is far too slow to acknowledge a press. Only the most recent queued press
is retained.

### 7.3 Delta tracking (`↑2 in 20m`)

An in-RAM ring buffer per tracked station holds `(monotonic_time, bike_count)` samples
over a 30-minute window. The delta compares the current count against the oldest
sample within the window, and is rendered as `↑N in Nm` / `↓N in Nm`.

The line is **omitted entirely** when the delta is 0, or when less than 5 minutes of
history exists — a delta of zero is noise, and a delta over a 40-second window is
misleading. Cleared on reboot; not persisted, since it is a nicety rather than state
worth protecting.

### 7.4 Time handling

No NTP dependency. The feed's `last_updated` field is an ISO-8601 UTC timestamp and
serves as the clock source. Converted to America/Chicago by applying the US DST rule
(UTC−5 between 02:00 on the 2nd Sunday of March and 02:00 on the 1st Sunday of
November; UTC−6 otherwise). Elapsed time between fetches is tracked with
`time.monotonic()`.

### 7.5 Error handling

The screen is **never** blanked on error.

| Situation | Behavior |
|---|---|
| Fetch fails | Retain last good data; increment failure count |
| Retry | Backoff 60 s → 120 s → 300 s (capped) |
| No success >600 s | Show `⚠ offline Nm` on all screens; glow switches to breathe |
| Malformed / missing station | Skip that station; keep aggregates from the rest |
| WiFi absent at boot | Render a "no network" screen; keep retrying |

---

## 8. Memory — RESOLVED BY MEASUREMENT

This was the project's primary technical risk. It was measured on the actual board
on 2026-08-01 and is **no longer a concern**.

| Measurement | Value |
|---|---|
| Free heap at start | 2,001,904 B (~2.0 MB — PSRAM is enabled for the CP heap) |
| `station_status` payload | 37,444 B |
| Fetch time (incl. TLS handshake) | 3.36 s |
| `json.loads()` time | 0.16 s |
| Parsed object graph | 96,160 B |
| **Peak cost (raw bytes + graph)** | **168,448 B — 8.4 % of heap** |
| Heap recovered after release | 1,928,416 B |

The straightforward path is therefore correct: fetch, `json.loads()`, extract, release.
No streaming parser, no incremental scanner, no proxy service. The earlier estimate of
a 300–500 KB object graph was pessimistic by 3–5×.

**Two API details this measurement surfaced:**

1. `adafruit_requests` **drains the response stream** on first access. Reading
   `r.content` and *then* calling `r.json()` fails, because the socket is already
   consumed. Capture `r.content` once, then `json.loads()` the bytes.
2. Fetch time is dominated by the TLS handshake (~3 s), not transfer. Irrelevant
   against a 60 s poll interval, but it means the fetch must not block button polling.

`station_information` is still never fetched at runtime, keeping 68 KB out of the
budget entirely — that decision stands on network cost, not memory.

---

## 9. Testing

### 9.1 Fixture-driven development

A `USE_FIXTURE` flag in `main.py` loads from `fixtures/` instead of the network,
so the full visual design can be verified on hardware before the fleet returns.

| Fixture | Purpose |
|---|---|
| `outage.json` | Real captured feed — 0 bikes, all 84 stations (current reality) |
| `busy.json` | Home station with mixed e-bikes and classics |
| `full.json` | Station at capacity, 0 docks open |
| `broken_docks.json` | Multiple broken docks, to verify slot positioning |
| `partial_recovery.json` | ~1/3 fleet restored, as expected after Aug 11 |
| `single_bike.json` | Exactly 1 classic bike — exercises the amber glow rule |
| `malformed.json` | Missing/garbage fields — exercises error paths |

### 9.2 Unit tests (Mac, pytest)

Against `model.py` only. Coverage:
- Vehicle-type classification, including an unknown type ID
- Status-word derivation for all five boolean combinations
- Slot-state assignment, including the over-capacity inconsistency case
- Glow-state precedence for all five rules
- Delta computation with empty, partial, and full history
- UTC → America/Chicago conversion across both DST boundaries
- Outage detection

### 9.3 Hardware verification

Each screen is checked on the physical panel via the serial console and visual
inspection. Text overflow at long station names and high capacities is checked
explicitly, since e-ink offers no scrolling.

---

## 10. Deployment

`sync.sh` is extended to copy all device modules and the `fixtures/` directory,
preserving its existing `sync` call (macOS buffers writes to CIRCUITPY; without the
flush the board can boot a half-written file into the safe-mode REPL).

`settings.toml` on the device must contain:

```toml
CIRCUITPY_WIFI_SSID = "..."
CIRCUITPY_WIFI_PASSWORD = "..."
```

CircuitPython 10 reads these keys automatically at boot, before `code.py` runs, so
the project contains no WiFi connection code. Credentials are stored in plaintext on
a drive that mounts on any computer — an accepted limitation of the platform.

**Network requirements:** 2.4 GHz, WPA2-Personal. WPA2-Enterprise and captive
portals cannot be used (`wifi.Radio.connect()` accepts no identity or EAP
parameters). Where only such networks exist, the options are MAC-address device
registration onto a PSK/MAC-auth SSID, or an intermediary travel router.
Board MAC: `0C:CA:FD:3F:C0:F4`. `tools/wifi_scan.py` reports each visible
network's auth mode and band to determine which case applies.

---

## 11. Out of scope

- Battery/deep-sleep operation (device is USB-powered)
- Trip planning, routing, or reservations
- Historical logging or charting beyond the 30-minute delta window
- Any station outside Austin's CapMetro system
- Automatic regeneration of `stations.py`

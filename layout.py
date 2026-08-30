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

TITLE_CHARS = 24
LIST_CHARS = 28
SIDEBAR_CHARS = 18

# ASCII only -- terminalio.FONT lacks glyphs for most non-ASCII codepoints and
# silently renders them blank. Swap these if a hardware glyph probe shows the
# Unicode forms are available; nothing else needs to change.
EBIKE_MARK = "*"
UP = "+"
DOWN = "-"
CHEVRON = ">"

MAP_W = 128
MAP_TOP = 26
MAP_BOTTOM = 112
DOT = 5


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
        # Visual grammar: filled = a bike is here, hollow = no bike;
        # a slash means broken. So a filled+slashed pill is a dead bike
        # occupying a dock, and hollow+slashed is a dock that cannot be used.
        if state == model.SLOT_EBIKE:
            cmds.append(("rect", x, y, pill, height, BLACK))
        elif state == model.SLOT_CLASSIC:
            cmds.append(("rect", x, y, pill, height, MID))
        elif state == model.SLOT_BROKEN_BIKE:
            # Light fill, not mid: a broken bike must not be mistaken for a
            # rentable classic. GBFS gives no type for disabled vehicles.
            cmds.append(("rect", x, y, pill, height, LIGHT))
            cmds.append(("frame", x, y, pill, height, BLACK))
            cmds.append(("line", x, y + height - 1, x + pill - 1, y, BLACK))
        elif state == model.SLOT_OPEN:
            cmds.append(("frame", x, y, pill, height, LIGHT))
        else:  # SLOT_BROKEN_DOCK -- hollow with a slash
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


def _delta_text(delta):
    if not delta:
        return ""
    change, minutes = delta
    arrow = UP if change > 0 else DOWN
    return "%s%d in %dm" % (arrow, abs(change), minutes)


def _plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def screen_glance(vm, sys_vm, delta, updated, hint, offline, have_data=True):
    cmds = [("text", MARGIN, 6, model.truncate(vm["name"], TITLE_CHARS), 2, BLACK)]

    if not have_data:
        # Nothing has ever been fetched. Drawing "0 / 13" here would be a
        # confident claim about a station that was never read -- and it is
        # indistinguishable from a genuinely empty station.
        cmds.append(("text", MARGIN, 40, "NO DATA", 3, BLACK))
        cmds.append(("text", MARGIN, 76, "cannot reach the bikeshare feed", 1, BLACK))
        cmds.append(("text", MARGIN, 90, "check wifi in settings.toml", 1, MID))
        cmds.extend(footer("", "retrying", 116))
        return cmds

    if sys_vm.get("outage"):
        cmds.append(("text", MARGIN, 34, "0 / %d" % vm["capacity"], 3, BLACK))
        cmds.extend(slot_row(vm, y=80, height=20))
        cmds.append((
            "text", MARGIN, 104,
            "0 bikes at all %d stations" % sys_vm["station_count"], 1, BLACK,
        ))
        # The outage screen still needs freshness. Without it there is no way
        # to tell "the system is down" from "this device stopped fetching" --
        # and during the recovery this is the screen shown for months.
        cmds.append(("text", MARGIN, 116, "system-wide outage", 1, MID))
        cmds.append(right_text(
            "offline %dm" % offline if offline else updated, 116, 1, MID
        ))
        return cmds

    cmds.append(("text", MARGIN, 34, "%d / %d" % (vm["bikes"], vm["capacity"]), 3, BLACK))
    cmds.extend(slot_row(vm, y=78, height=22))

    if vm["ebikes"] and vm["classics"]:
        ready = "%s + %d classic" % (_plural(vm["ebikes"], "e-bike"), vm["classics"])
    elif vm["ebikes"]:
        ready = "%s ready" % _plural(vm["ebikes"], "e-bike")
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
    # "broken dock", not "dock broken" -- _plural suffixes the last word, so
    # the noun has to come last or it produces "0 dock brokens".
    rows = (
        ("%s rentable" % _plural(vm["ebikes"], "e-bike"),
         "%d docks open" % vm["docks_open"]),
        ("%s rentable" % _plural(vm["classics"], "classic"),
         _plural(vm["docks_broken"], "broken dock")),
        (_plural(vm["broken_bikes"], "broken bike"), _delta_text(delta)),
    )
    y = 56
    for left, right in rows:
        if left:
            cmds.append(("text", MARGIN, y, model.truncate(left, 23), 1, BLACK))
        if right:
            cmds.append(("text", col2, y, model.truncate(right, 24), 1, BLACK))
        y += 13

    # A broken bike is a SEPARATE bike from the rentable ones, and the
    # headline count excludes it. Spelling out the total is what stops
    # "1 e-bike" plus "1 bike broken" reading as one confusing bike.
    if vm["broken_bikes"]:
        cmds.append((
            "text", MARGIN, y,
            "%s in the rack, %d rentable" % (
                _plural(vm["bikes_present"], "bike"), vm["bikes"]),
            1, BLACK,
        ))

    left = "offline %dm" % offline if offline else model.truncate(vm["address"], 22)
    cmds.extend(footer(left, "last updated %s" % updated, 116))
    return cmds


def screen_nearest(near, sys_vm, updated, offline):
    cmds = [("text", MARGIN, 6, "NEAREST BIKE", 2, BLACK)]
    if not near:
        cmds.append(("text", MARGIN, 46, "no bikes anywhere in the system", 1, BLACK))
    else:
        y = 36
        for entry in near:
            tag = (
                "%s%d" % (EBIKE_MARK, entry["ebikes"])
                if entry["ebikes"] else " %d" % entry["bikes"]
            )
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
        else:
            cmds.append(("rect", x + 1, y + 1, 3, 3, MID))
        # Home is ranked too: it is drawn differently, but excluding it made
        # the sidebar claim "no bikes nearby" while home had three.
        if bikes > 0:
            ranked.append((bikes, meta[stations.S_NAME], meta[stations.S_DIST]))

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

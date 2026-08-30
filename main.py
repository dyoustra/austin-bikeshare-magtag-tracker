"""CapMetro Bikeshare tracker for the Adafruit MagTag.

A: W 26th/Nueces (glance / detail)   B: Dean Keeton/Whitis (glance / detail)
C: NeoPixel brightness               D: nearest bike / system health / map

Named main.py, not code.py: CircuitPython accepts either, but code.py
shadows the CPython stdlib `code` module and breaks the host test suite.

See BIKESHARE_SPEC.md. Pure logic lives in model.py and layout.py and is
unit-tested on the host; this file only wires it to hardware.
"""

import gc
import os
import time

import microcontroller
from adafruit_magtag.magtag import MagTag

import bikeshare
import glow as glow_mod
import layout
import model
import render
import stations
import wifinet

# How often to pull fresh data from the feed, in seconds. The panel only
# redraws when the content actually changed, so lowering this costs network
# traffic rather than screen flashing.
POLL_INTERVAL = 60

# A button press also fetches, unless the data is younger than this. Without
# the threshold, browsing screens would stall ~3.4s per press for data that
# is already current.
FRESH_ENOUGH = 15

BUTTON_POLL = 0.05

# Set to a fixture name (e.g. "busy") to run with no network. Requires the
# fixtures directory on the device: WITH_FIXTURES=busy ./sync.sh
USE_FIXTURE = None

magtag = MagTag()
renderer = render.Renderer(magtag.display)
glow = glow_mod.Glow(magtag.peripherals, microcontroller.nvm)
machine = model.ScreenMachine()
deltas = model.DeltaTracker()

session = None
radio = None
networks = ()
if USE_FIXTURE is None:
    import ssl

    import socketpool
    import wifi

    radio = wifi.radio
    networks = wifinet.configured_networks(os.getenv)
    print("wifi: %d network(s) configured" % len(networks))
    wifinet.ensure_connected(radio, networks, log=print)

    pool = socketpool.SocketPool(radio)
    session = __import__("adafruit_requests").Session(
        pool, ssl.create_default_context()
    )
client = bikeshare.FeedClient(session=session, fixture=USE_FIXTURE)

records = {}
sys_vm = model.system_vm({})
last_poll = -POLL_INTERVAL
last_signature = None
pending = False

BUTTONS = ("A", "B", "C", "D")


def buttons_down():
    p = magtag.peripherals
    held = (
        p.button_a_pressed,
        p.button_b_pressed,
        p.button_c_pressed,
        p.button_d_pressed,
    )
    for name, is_down in zip(BUTTONS, held):
        if is_down:
            return name
    return None


def build_screen(now):
    """Return (display_list, signature).

    The signature is compared against what is currently displayed so the
    panel only refreshes when something visibly changed.
    """
    button, depth = machine.current
    have_data = bool(records)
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
                vm, sys_vm, delta, updated, "%s again >" % button, offline,
                have_data,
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
    return cmds, str(cmds)


def poll(now):
    global records, sys_vm, last_poll
    if client.failures and (now - last_poll) < client.backoff_s:
        return
    last_poll = now

    # Rejoin before fetching. WiFi can drop, or the board can be moved to a
    # different network entirely, and the socket layer gives no useful error
    # for that -- it just fails repeatedly until something reconnects.
    if radio is not None and client.failures:
        wifinet.ensure_connected(radio, networks, log=print)

    doc = client.fetch(now)
    if doc is None:
        print("fetch failed (%d in a row), retrying in %ds"
              % (client.failures, client.backoff_s))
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
    # An empty `records` means nothing has ever been fetched -- distinct
    # from "the feed says every station is shut".
    have_data = bool(records)
    name, rgb, motion = model.glow_state(
        home, sys_vm, client.is_stale(now), have_data)
    glow.set_state(name, rgb, motion, model.lit_pixels(home, sys_vm, have_data))


def redraw(now):
    global last_signature, pending
    cmds, signature = build_screen(now)
    if signature == last_signature:
        pending = False
        return
    if magtag.display.time_to_refresh > 0:
        # Inside the ~5s e-ink cooldown. Queue and apply when it expires.
        pending = True
        return
    renderer.draw(cmds)
    renderer.refresh()
    last_signature = signature
    pending = False
    gc.collect()


print("bikeshare tracker starting; free heap", gc.mem_free())
_now = time.monotonic()
poll(_now)
apply_glow(_now)
redraw(_now)
print("first screen drawn; free heap", gc.mem_free())

while True:
    # Last line of defence. Anything that escapes a helper would otherwise
    # drop the board to the REPL, leaving a traceback on the wall until
    # someone power-cycles it. Losing one iteration is always better.
    #
    # KeyboardInterrupt and CircuitPython's reload exceptions derive from
    # BaseException, so Ctrl-C and auto-reload still work normally.
    try:
        now = time.monotonic()

        button = buttons_down()
        if button is not None:
            if button == "C":
                glow.cycle_brightness()
                machine.last_press = now
            elif machine.press(button, now):
                # A press means "tell me what's true now", so pull fresh
                # data first -- unless we just polled, in which case drawing
                # immediately keeps rapid browsing responsive.
                if model.should_refetch(now, last_poll, FRESH_ENOUGH):
                    glow.ack()          # white until the fetch returns
                    poll(now)
                    apply_glow(now)
                redraw(now)
            while buttons_down() is not None:
                time.sleep(0.02)

        if now - last_poll >= POLL_INTERVAL:
            poll(now)
            apply_glow(now)
            redraw(now)

        if machine.tick(now):
            redraw(now)

        if pending and magtag.display.time_to_refresh == 0:
            redraw(now)

        glow.tick(now)
        time.sleep(BUTTON_POLL)
    except Exception as exc:  # noqa: BLE001 - deliberate catch-all
        print("loop error (continuing):", exc)
        gc.collect()
        time.sleep(5)

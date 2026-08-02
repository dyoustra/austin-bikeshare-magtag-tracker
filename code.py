"""Adafruit MagTag: four-button E-Ink demo.

Buttons A-D each select a message to draw on the display. The E-Ink panel
cannot be refreshed more often than roughly every 180 seconds, so presses
that land during the cooldown need a deliberate policy -- see decide_response().
"""

import time

from adafruit_magtag.magtag import MagTag

BUTTONS = ("A", "B", "C", "D")
COLORS = ((255, 0, 0), (255, 140, 0), (0, 200, 0), (0, 80, 255))
MESSAGES = (
    "Button A",
    "Button B",
    "Button C",
    "Button D",
)

magtag = MagTag()
magtag.peripherals.neopixel_disable = False
magtag.peripherals.neopixels.brightness = 0.15

magtag.add_text(text_position=(12, 45), text_scale=3)
magtag.add_text(text_position=(12, 100), text_scale=1)


def show(message, status):
    """Draw both text areas in a single refresh.

    Precondition: magtag.display.time_to_refresh == 0. Calling this during
    the cooldown raises RuntimeError from displayio.
    """
    magtag.set_text(message, index=0, auto_refresh=False)
    magtag.set_text(status, index=1, auto_refresh=False)
    magtag.refresh()


def flash(index):
    """Immediate NeoPixel acknowledgement -- the display is far too slow for this."""
    magtag.peripherals.neopixels.fill(COLORS[index])
    time.sleep(0.12)
    magtag.peripherals.neopixels.fill((0, 0, 0))


def pressed_button():
    """Return the index of the first button currently held, or None."""
    p = magtag.peripherals
    held = (
        p.button_a_pressed,
        p.button_b_pressed,
        p.button_c_pressed,
        p.button_d_pressed,
    )
    for index, is_down in enumerate(held):
        if is_down:
            return index
    return None


def decide_response(index, pending, cooldown):
    """Decide what a button press should do, given the refresh cooldown.

    Args:
        index:    which button was just pressed (0-3)
        pending:  button index already queued for later, or None
        cooldown: seconds until the display may refresh again (0.0 == ready)

    Returns:
        (new_pending, message_or_None)
        message_or_None is drawn immediately when it is not None; it must be
        None whenever cooldown > 0.
    """
    # TODO(human)


show("MagTag ready", "press A-D")

pending = None
while True:
    index = pressed_button()
    if index is not None:
        flash(index)
        pending, message = decide_response(
            index, pending, magtag.display.time_to_refresh
        )
        if message is not None:
            show(message, "")
        while pressed_button() is not None:
            time.sleep(0.02)

    if pending is not None and magtag.display.time_to_refresh == 0:
        show(MESSAGES[pending], "queued press applied")
        pending = None

    time.sleep(0.05)

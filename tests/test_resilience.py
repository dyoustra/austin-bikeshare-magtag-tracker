"""The device sits unattended on a wall. It must never drop to the REPL.

Observed in the field: adafruit_requests raised OutOfRetries after repeated
socket failures on a flaky network. OutOfRetries subclasses Exception -- not
OSError, not RuntimeError -- so the narrow except clause in FeedClient.fetch
did not catch it, and the traceback replaced the display.
"""

import bikeshare


class OutOfRetries(Exception):
    """Mirrors adafruit_requests.OutOfRetries: a bare Exception subclass."""


class ExplodingSession:
    def __init__(self, exc):
        self.exc = exc
        self.calls = 0

    def get(self, url, timeout=None):
        self.calls += 1
        raise self.exc


class WeirdResponse:
    """A response whose .content itself raises, mid-read."""

    @property
    def content(self):
        raise OutOfRetries("Repeated socket failures")

    def close(self):
        pass


class HalfBrokenSession:
    def get(self, url, timeout=None):
        return WeirdResponse()


def test_out_of_retries_does_not_escape():
    c = bikeshare.FeedClient(session=ExplodingSession(OutOfRetries("boom")))
    assert c.fetch(now=0) is None
    assert c.failures == 1


def test_failure_mid_response_does_not_escape():
    c = bikeshare.FeedClient(session=HalfBrokenSession())
    assert c.fetch(now=0) is None
    assert c.failures == 1


def test_no_exception_type_escapes_fetch():
    # Anything the network stack, TLS layer, or a library can throw must be
    # absorbed. A shelf device has no user to hit reset.
    for exc in (
        OutOfRetries("sockets"),
        OSError("ENOTCONN"),
        RuntimeError("wifi down"),
        ValueError("bad json"),
        MemoryError("no room"),
        KeyError("missing"),
        TypeError("wrong type"),
        Exception("something new in a future library version"),
    ):
        c = bikeshare.FeedClient(session=ExplodingSession(exc))
        assert c.fetch(now=0) is None, "escaped: %r" % exc
        assert c.failures == 1


def test_keyboard_interrupt_still_escapes():
    # Ctrl-C must still break into the REPL. In CircuitPython
    # KeyboardInterrupt derives from BaseException, so `except Exception`
    # correctly lets it through.
    assert issubclass(KeyboardInterrupt, BaseException)
    assert not issubclass(KeyboardInterrupt, Exception)

    c = bikeshare.FeedClient(session=ExplodingSession(KeyboardInterrupt()))
    try:
        c.fetch(now=0)
    except KeyboardInterrupt:
        return
    raise AssertionError("KeyboardInterrupt was swallowed")


def test_backoff_still_applies_to_swallowed_errors():
    c = bikeshare.FeedClient(session=ExplodingSession(OutOfRetries("x")))
    c.fetch(now=0)
    assert c.backoff_s == 60
    c.fetch(now=100)
    assert c.backoff_s == 120

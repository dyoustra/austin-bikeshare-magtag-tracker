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
        """Return the parsed feed, or None. Never raises.

        Catches Exception rather than a list of types. adafruit_requests
        raises OutOfRetries -- a bare Exception subclass, neither OSError nor
        RuntimeError -- after repeated socket failures, which escaped a
        narrower clause and dropped a wall-mounted device to the REPL.

        Enumerating exception types is the wrong shape here: the TLS stack,
        socket pool, and library can each raise things this module has no
        reason to know about, and the correct response to all of them is
        identical -- keep the last good data and retry later.

        KeyboardInterrupt derives from BaseException, so Ctrl-C still
        interrupts normally.
        """
        if self.fixture:
            try:
                doc = load_fixture(self.fixture)
            except Exception:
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
        except Exception:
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

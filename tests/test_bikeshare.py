import bikeshare
import model


class FakeResponse:
    def __init__(self, payload):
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

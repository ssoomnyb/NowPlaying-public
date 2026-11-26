from core.sources.fake import FakeSource


def test_returns_playing():
    src = FakeSource(lambda: 0.0)
    np = src.fetch(0.0)
    assert np["state"] == "playing"
    assert np["title"] != ""
    assert np["track_id"] != ""
    assert np["duration_ms"] > 0


def test_progress_increases():
    t = [0.0]

    def clock():
        return t[0]

    src = FakeSource(clock)
    np1 = src.fetch(0.0)
    t[0] = 10.0
    np2 = src.fetch(10.0)
    assert np2["progress_ms"] > np1["progress_ms"]
    assert np2["track_id"] == np1["track_id"]


def test_track_cycles_after_duration():
    src = FakeSource(lambda: 0)
    np1 = src.fetch(0)
    dur_s = np1["duration_ms"] / 1000
    np2 = src.fetch(dur_s + 0.1)
    assert np2["track_id"] != np1["track_id"]


def test_is_ready():
    src = FakeSource(lambda: 0)
    assert src.is_ready() is True

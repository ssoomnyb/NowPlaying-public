from core.model import make, is_changed


def test_make_required_fields():
    np = make("fake", "playing")
    assert np["source"] == "fake"
    assert np["state"] == "playing"
    assert np["track_id"] == ""
    assert np["title"] == ""
    assert np["error"] is None


def test_make_with_values():
    np = make("spotify", "playing", track_id="abc", title="Song", artist="Artist",
              progress_ms=1000, duration_ms=200000, fetched_at=42.0)
    assert np["track_id"] == "abc"
    assert np["progress_ms"] == 1000
    assert np["fetched_at"] == 42.0


def test_is_changed_different_track():
    a = make("s", "playing", track_id="1")
    b = make("s", "playing", track_id="2")
    assert is_changed(a, b)


def test_is_changed_different_state():
    a = make("s", "playing", track_id="1")
    b = make("s", "paused", track_id="1")
    assert is_changed(a, b)


def test_not_changed():
    a = make("s", "playing", track_id="1")
    b = make("s", "playing", track_id="1")
    assert not is_changed(a, b)


def test_not_changed_different_progress():
    a = make("s", "playing", track_id="1", progress_ms=1000)
    b = make("s", "playing", track_id="1", progress_ms=5000)
    assert not is_changed(a, b)

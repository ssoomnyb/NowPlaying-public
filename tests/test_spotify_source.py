import json
from core.sources.spotify import SpotifySource
from core.engine import RateLimited

_TRACK = {
    "id": "t1",
    "name": "Song",
    "duration_ms": 180000,
    "artists": [{"name": "Artist"}],
    "album": {"name": "Album", "images": [{"url": "http://img"}]},
}


def _body(item=_TRACK, is_playing=True, progress_ms=1000):
    return json.dumps({"is_playing": is_playing, "progress_ms": progress_ms, "item": item})


def _source(responses):
    """responses: list of (status, body, headers) consumed in order by both GET and POST."""
    it = iter(responses)
    src = SpotifySource(
        http={"get": lambda url, headers=None: next(it),
              "post": lambda url, data=None, headers=None: next(it)},
        store_read=lambda p: {"refresh_token": "tok", "client_id": "cid"},
        store_write=lambda p, d: None,
    )
    src._token = "fake"
    return src


def test_200_playing():
    src = _source([(200, _body(), {})])
    np = src.fetch(1.0)
    assert np["state"] == "playing"
    assert np["track_id"] == "t1"
    assert np["title"] == "Song"


def test_200_paused():
    src = _source([(200, _body(is_playing=False), {})])
    np = src.fetch(1.0)
    assert np["state"] == "paused"


def test_200_item_null_is_idle():
    body = json.dumps({"is_playing": False, "progress_ms": 0, "item": None})
    src = _source([(200, body, {})])
    np = src.fetch(1.0)
    assert np["state"] == "idle"


def test_204_is_idle():
    src = _source([(204, "", {})])
    np = src.fetch(1.0)
    assert np["state"] == "idle"


def test_401_refreshes_and_retries():
    token_body = json.dumps({"access_token": "new_tok"})
    src = _source([
        (401, "", {}),
        (200, token_body, {}),
        (200, _body(), {}),
    ])
    src._token = "old"
    np = src.fetch(1.0)
    assert np["state"] == "playing"
    assert src._token == "new_tok"


def test_429_raises_rate_limited_with_header():
    src = _source([(429, "", {"retry-after": "60"})])
    try:
        src.fetch(1.0)
        assert False, "should raise RateLimited"
    except RateLimited as e:
        assert e.wait == 60


def test_429_no_header_defaults_30():
    src = _source([(429, "", {})])
    try:
        src.fetch(1.0)
        assert False, "should raise RateLimited"
    except RateLimited as e:
        assert e.wait == 30


def test_500_raises():
    src = _source([(500, "", {})])
    try:
        src.fetch(1.0)
        assert False, "should raise"
    except Exception as e:
        assert "spotify 500" in str(e)


def test_header_lookup_is_case_insensitive():
    from core.sources.spotify import _header
    assert _header({"retry-after": "5"}, "retry-after") == "5"
    assert _header({"Retry-After": "6"}, "retry-after") == "6"
    assert _header({"RETRY-AFTER": "7"}, "Retry-After") == "7"
    assert _header({}, "retry-after") is None
    assert _header(None, "retry-after") is None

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


def test_fetched_at_is_response_time_when_clock_given():
    # 엔진의 now는 요청 전 시각이다. clock이 있으면 응답을 받은 뒤 시각으로 찍는다.
    t = [100.0]

    def slow_get(url, headers=None):
        t[0] += 1.7                     # 기기에서 TLS + 요청에 걸리는 시간
        return 200, _body(progress_ms=5000), {}

    src = SpotifySource(
        http={"get": slow_get, "post": None},
        store_read=lambda p: {"refresh_token": "tok"},
        store_write=lambda p, d: None,
        clock=lambda: t[0],
    )
    src._token = "fake"
    np = src.fetch(100.0)
    assert np["fetched_at"] == 101.7
    assert np["progress_ms"] == 5000


def test_fetched_at_falls_back_to_now_without_clock():
    src = _source([(200, _body(), {})])
    assert src.fetch(1.0)["fetched_at"] == 1.0


def test_registry_passes_clock_to_spotify():
    from core.sources.registry import load_source
    clock = lambda: 7
    src = load_source("spotify", {"http": {}, "store_read": lambda p: {},
                                  "store_write": lambda p, d: None, "clock": clock})
    assert src._clock is clock
    assert src._secrets_path == "secrets/spotify.json"


# ---- 앨범 이미지 고르기 ----
from core.sources.spotify import pick_image

_IMGS = [  # 일부러 순서를 섞는다
    {"url": "u300", "width": 300, "height": 300},
    {"url": "u64", "width": 64, "height": 64},
    {"url": "u640", "width": 640, "height": 640},
]


def test_pick_image_without_want_is_largest():
    assert pick_image(_IMGS) == "u640"


def test_pick_image_smallest_at_least_want():
    assert pick_image(_IMGS, 300) == "u300"
    assert pick_image(_IMGS, 200) == "u300"
    assert pick_image(_IMGS, 480) == "u640"
    assert pick_image(_IMGS, 64) == "u64"


def test_pick_image_falls_back_to_largest_when_all_smaller():
    assert pick_image(_IMGS, 1000) == "u640"


def test_pick_image_missing_width_or_url_and_empty():
    assert pick_image([{"url": "a"}], 300) == "a"
    assert pick_image([{"url": "", "width": 640}, {"url": "b", "width": 64}], 300) == "b"
    assert pick_image([], 300) == ""
    assert pick_image(None) == ""


def test_fetch_uses_art_px():
    item = dict(_TRACK, album={"name": "A", "images": _IMGS})
    src = _source([(200, _body(item=item), {}), (200, _body(item=item), {})])
    assert src.fetch(1.0)["art_url"] == "u640"      # PC 허브(웹): 가장 큰 것
    src._art_px = 300
    assert src.fetch(1.0)["art_url"] == "u300"      # Tab5


def test_registry_passes_art_px():
    from core.sources.registry import load_source
    src = load_source("spotify", {"http": {}, "store_read": lambda p: {},
                                  "store_write": lambda p, d: None, "art_px": 300})
    assert src._art_px == 300

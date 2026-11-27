"""targets/tab5/app.py의 앨범 이미지 받기(_load_art)와 루프 한 번(_frame)."""
import pytest

from core.layout import LAYOUT
from core.model import make
from targets.tab5 import app
from targets.tab5 import renderer as R
from tests.fake_jpeg import make_jpeg
from tests.fake_lcd import FakeLcd


class _Ticks:
    def __init__(self):
        self.t = 0

    def __call__(self):
        return self.t


def _td(a, b):
    return a - b


def _ta(a, b):
    return a + b


def _setup(art_url="https://i.scdn.co/image/a300"):
    tk = _Ticks()
    lcd = FakeLcd()
    r = R.Renderer(lcd=lcd, ticks_ms=tk)
    r.begin(LAYOUT)
    np = make("spotify", "playing", track_id="t1", title="밤양갱", artist="비비",
              art_url=art_url, progress_ms=1000, duration_ms=200000)
    r.render(np)
    lcd.reset()
    return tk, lcd, r


def _getter(tk, result, ms):
    calls = []

    def get(url):
        calls.append(url)
        tk.t += ms
        if isinstance(result, Exception):
            raise result
        return result
    get.calls = calls
    return get


def test_load_art_success_logs_size_bytes_and_ms():
    tk, lcd, r = _setup()
    data = make_jpeg(300, 300, size=47822)
    get = _getter(tk, (200, data, {}), 862)
    logs = []
    assert app._load_art(r, get, logs.append, tk, _td) is True
    assert get.calls == ["https://i.scdn.co/image/a300"]
    assert len(lcd.jpgs()) == 1
    assert logs == ["[art] 300x300 47822B get=862ms draw=0ms"]
    assert "scdn" not in logs[0]                 # URL은 찍지 않는다


def test_load_art_nothing_to_do():
    tk, _lcd, r = _setup(art_url="")
    logs = []
    assert app._load_art(r, _getter(tk, None, 0), logs.append, tk, _td) is False
    assert logs == []


def test_load_art_http_error():
    tk, lcd, r = _setup()
    logs = []
    app._load_art(r, _getter(tk, (404, None, {}), 812), logs.append, tk, _td)
    assert logs == ["[art] 받기 실패: HTTP 404 get=812ms"]
    assert lcd.jpgs() == []


def test_load_art_get_exception_too_large_and_oserror():
    tk, _lcd, r = _setup()
    logs = []
    app._load_art(r, _getter(tk, Exception("이미지 너무 큼 600000B"), 700), logs.append, tk, _td)
    assert logs == ["[art] 받기 실패: 이미지 너무 큼 600000B get=700ms"]
    tk2, _lcd2, r2 = _setup()
    logs = []
    app._load_art(r2, _getter(tk2, OSError(-202), 5000), logs.append, tk2, _td)
    assert logs == ["[art] 받기 실패: OSError: -202 get=5000ms"]


def test_load_art_progressive_draw_failure():
    tk, lcd, r = _setup()
    logs = []
    app._load_art(r, _getter(tk, (200, make_jpeg(300, 300, 0xC2, size=50000), {}), 900),
                  logs.append, tk, _td)
    assert logs == ["[art] 그리기 실패: progressive JPEG 50000B get=900ms draw=0ms"]
    assert lcd.jpgs() == []


def test_load_art_decoder_exception_keeps_text():
    tk, lcd, r = _setup()
    lcd.jpg_error = RuntimeError("jpg decode")
    logs = []
    app._load_art(r, _getter(tk, (200, make_jpeg(size=1000), {}), 800), logs.append, tk, _td)
    assert logs == ["[art] 그리기 실패: RuntimeError: jpg decode 1000B get=800ms draw=0ms"]
    assert "clear" not in lcd.names()            # 글자 화면은 지우지 않는다


def test_load_art_stale_is_logged_as_skipped():
    tk, _lcd, r = _setup()

    def get(url):
        tk.t += 500
        r.render(make("spotify", "playing", track_id="t2", art_url="https://i/b"))
        return 200, make_jpeg(size=2000), {}
    logs = []
    app._load_art(r, get, logs.append, tk, _td)
    assert logs == ["[art] 건너뜀: 받는 사이 화면이 바뀜 2000B get=500ms"]


def test_load_art_without_log_does_not_raise():
    tk, _lcd, r = _setup()
    assert app._load_art(r, _getter(tk, (404, None, {}), 1), None, tk, _td) is True


# ---- _frame ----

class _Engine:
    def __init__(self, renderer, np):
        self.ticks = 0
        self._r = renderer
        self._np = np

    def tick(self):
        self.ticks += 1
        self._r.update(self._np)
        self._r.render(self._np)

    def next_wait(self):
        return 10


def test_frame_art_on_next_frame_and_poll_skipped_that_frame():
    tk = _Ticks()
    lcd = FakeLcd()
    r = R.Renderer(lcd=lcd, ticks_ms=tk)
    r.begin(LAYOUT)
    np = make("spotify", "playing", track_id="t1", title="밤양갱",
              art_url="https://i/a", progress_ms=0, duration_ms=200000)
    eng = _Engine(r, np)
    gets = []

    def get(url):
        gets.append(url)
        tk.t += 1000
        return 200, make_jpeg(), {}
    art = lambda: app._load_art(r, get, None, tk, _td)
    st = {"last": 0, "next_poll": 0}

    app._frame(eng, r, art, st, tk, _td, _ta)        # 1: 조회 → 글자 화면, 이미지는 아직
    assert eng.ticks == 1 and gets == [] and lcd.jpgs() == []
    assert "밤양갱" in lcd.strings()

    tk.t += 33
    st["next_poll"] = tk.t                           # 일부러 조회 시각이 겹치게
    app._frame(eng, r, art, st, tk, _td, _ta)        # 2: 이미지 받기, 이 프레임엔 조회 안 함
    assert gets == ["https://i/a"] and len(lcd.jpgs()) == 1
    assert eng.ticks == 1

    tk.t += 33
    app._frame(eng, r, art, st, tk, _td, _ta)        # 3: 미뤄 둔 조회
    assert eng.ticks == 2 and gets == ["https://i/a"]


def test_frame_clamps_scroll_ms_after_long_block():
    tk = _Ticks()
    seen = []

    class _R:
        def tick(self, ms):
            seen.append(ms)

    class _E:
        def tick(self):
            tk.t += 1700                             # 조회가 1.7초 막음

        def next_wait(self):
            return 10
    st = {"last": 0, "next_poll": 0}
    app._frame(_E(), _R(), None, st, tk, _td, _ta)
    assert seen == [app.MAX_FRAME_MS] and st["last"] == 1700
    tk.t += 33
    app._frame(_E(), _R(), None, st, tk, _td, _ta)
    assert seen[-1] == 33


def test_frame_negative_diff_is_zero():
    tk = _Ticks()
    seen = []

    class _R:
        def tick(self, ms):
            seen.append(ms)
    st = {"last": 50, "next_poll": 10 ** 9}
    app._frame(None, _R(), None, st, tk, _td, _ta)
    assert seen == [0]


# ---- 끝에서 끝: app.run + 실제 adapters + 가짜 requests2 (Spotify API, 토큰, 이미지 CDN) ----
import json
import sys


def _track(tid, state="playing", album_imgs=None):
    imgs = album_imgs if album_imgs is not None else [
        {"url": "https://i.scdn.co/image/%s640" % tid, "width": 640, "height": 640},
        {"url": "https://i.scdn.co/image/%s300" % tid, "width": 300, "height": 300},
        {"url": "https://i.scdn.co/image/%s64" % tid, "width": 64, "height": 64},
    ]
    return json.dumps({"is_playing": state == "playing", "progress_ms": 1000, "item": {
        "id": tid, "name": "곡 " + tid, "duration_ms": 200000, "artists": [{"name": "비비"}],
        "album": {"name": "앨범", "images": imgs}}})


def _run_e2e(monkeypatch, capsys, playing_seq, images, frames=6):
    from targets.tab5 import adapters
    from tests.fake_requests2 import FakeRequests2
    adapters._reset()
    seq = list(playing_seq)

    def now_playing(method, url, data, headers):
        body = seq.pop(0) if len(seq) > 1 else seq[0]
        return 200, body, {"content-type": "application/json"}
    routes = {
        ("POST", "https://accounts.spotify.com/api/token"): (200, json.dumps({"access_token": "AT_FAKE"})),
        ("GET", "https://api.spotify.com/v1/me/player/currently-playing"): now_playing,
    }
    routes.update(images)
    r2 = FakeRequests2(routes)
    monkeypatch.setitem(sys.modules, "requests2", r2)
    tk = _Ticks()
    monkeypatch.setattr(app, "_ticks", lambda: (tk, _td, _ta))
    lcd = FakeLcd()
    cfg = {"source": "spotify", "ssid": "S", "password": "P", "client_id": "C",
           "refresh_token": "R", "secrets_path": app.CONFIG_PATH}

    def loop(engine, renderer, art):
        # 렌더러도 같은 가짜 ticks를 쓰게 한다(보간이 실제 시계를 보지 않게)
        renderer._ticks_ms = tk
        renderer._ticks_diff = _td
        st = {"last": 0, "next_poll": 0}
        for _ in range(frames):
            app._frame(engine, renderer, art, st, tk, _td, _ta)
            tk.t += 10000                            # 매 프레임 조회 시각이 된다
    env = {"lcd": lcd, "store_read": lambda p: dict(cfg) if p == app.CONFIG_PATH else {},
           "store_write": lambda p, d: None, "clock": lambda: 1000,
           "connect_wifi": lambda s, p: True, "loop": loop}
    engine = app.run(None, env)
    return engine, lcd, r2, capsys.readouterr().out


def _img_gets(r2):
    return [c for c in r2.calls if c[1].startswith("https://i.scdn.co/")]


def test_e2e_art_300_drawn_once_then_cached_on_pause(monkeypatch, capsys):
    jpg = make_jpeg(300, 300, size=47822)
    engine, lcd, r2, out = _run_e2e(
        monkeypatch, capsys,
        [_track("A"), _track("A"), _track("A", state="paused")],
        {("GET", "https://i.scdn.co/image/A300"): (200, jpg, {"Content-Length": str(len(jpg))})})
    assert engine is not None
    gets = _img_gets(r2)
    assert [c[1] for c in gets] == ["https://i.scdn.co/image/A300"]   # 300 하나만, 한 번만
    assert gets[0][3] == {}                                            # 이미지에는 토큰을 보내지 않는다
    jpgs = lcd.jpgs()
    assert len(jpgs) == 2                                              # 처음 + 일시정지 때 캐시로
    assert jpgs[0][1] == 47822 and jpgs[0][8:] == (1.6, 1.6)
    assert "곡 A" in lcd.strings()
    art_lines = [l for l in out.splitlines() if l.startswith("[art]")]
    assert len(art_lines) == 1 and art_lines[0].startswith("[art] 300x300 47822B get=")
    assert "AT_FAKE" not in out and "scdn.co/image" not in "\n".join(art_lines)


def test_e2e_new_track_clears_old_art_and_fetches_new(monkeypatch, capsys):
    a, b = make_jpeg(size=1000), make_jpeg(size=2000)
    engine, lcd, r2, out = _run_e2e(
        monkeypatch, capsys, [_track("A"), _track("A"), _track("B")],
        {("GET", "https://i.scdn.co/image/A300"): (200, a, {}),
         ("GET", "https://i.scdn.co/image/B300"): (200, b, {})})
    assert [c[1] for c in _img_gets(r2)] == ["https://i.scdn.co/image/A300", "https://i.scdn.co/image/B300"]
    assert [j[1] for j in lcd.jpgs()] == [1000, 2000]
    assert len([l for l in out.splitlines() if l.startswith("[art] 300x300")]) == 2


def test_e2e_art_failure_keeps_text_and_logs(monkeypatch, capsys):
    engine, lcd, r2, out = _run_e2e(
        monkeypatch, capsys, [_track("A")],
        {("GET", "https://i.scdn.co/image/A300"): (200, make_jpeg(300, 300, 0xC2, size=3000), {})})
    assert lcd.jpgs() == []
    assert "곡 A" in lcd.strings() and "비비" in lcd.strings()
    lines = [l for l in out.splitlines() if l.startswith("[art]")]
    assert len(lines) == 1 and lines[0].startswith("[art] 그리기 실패: progressive JPEG 3000B get=")
    assert len(_img_gets(r2)) == 1                                     # 같은 곡에서 다시 받지 않는다


def test_e2e_too_large_by_header_not_read(monkeypatch, capsys):
    from targets.tab5 import adapters
    engine, lcd, r2, out = _run_e2e(
        monkeypatch, capsys, [_track("A")],
        {("GET", "https://i.scdn.co/image/A300"):
            (200, make_jpeg(size=100), {"Content-Length": str(adapters.ART_MAX_BYTES + 1)})})
    img_resp = [r for r, c in zip(r2.responses, r2.calls) if c[1].startswith("https://i.scdn.co/")][0]
    assert not img_resp.content_read and img_resp.closed
    assert "[art] 받기 실패: 이미지 너무 큼 512001B get=" in out


def test_e2e_no_images_no_fetch(monkeypatch, capsys):
    engine, lcd, r2, out = _run_e2e(monkeypatch, capsys, [_track("A", album_imgs=[])], {})
    assert _img_gets(r2) == [] and "[art]" not in out

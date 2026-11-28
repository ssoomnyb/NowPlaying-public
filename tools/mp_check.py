# MicroPython(unix 포트)에서 core/와 Tab5 렌더러가 import·실행되는지 확인한다.
# 프로젝트 루트에서:  micropython tools/mp_check.py
# CPython에서도 돈다:  python tools/mp_check.py
import sys
import json

sys.path.insert(0, ".")

from core import model, layout, engine
from core.sources import base, fake, spotify

ok = []


def check(name, cond):
    if not cond:
        raise Exception("FAIL: " + name)
    ok.append(name)


# engine: 로그 f-string(:02d, :.0f) 경로와 RateLimited 문구
class _RL:
    id = "x"
    _last_http_status = 429
    _last_retry_after = 60

    def fetch(self, now):
        raise engine.RateLimited(60)


logs = []
changes = []
e = engine.Engine(_RL(), lambda: 1700000000, changes.append, log=logs.append)
e.tick()
check("ratelimit msg", changes[0]["error"] == "호출 제한, 60초 후 재시도")
line = logs[0]
ts = line.split(" ")[0]
check("log ts HH:MM:SS", len(ts) == 8 and ts[2] == ":" and ts[5] == ":")
check("log fields", "HTTP=429" in line and "Retry-After=60" in line and "next=60s" in line)

t = (2026, 1, 1, 3, 4, 5, 0, 0)
check("fstring :02d", f"{t[3]:02d}:{t[4]:02d}:{t[5]:02d}" == "03:04:05")
check("fstring :.0f", f"next={12.6:.0f}s" == "next=13s")

# engine: on_fetch는 매 조회, on_change는 바뀔 때만
_clk = [100]
fetched2 = []
changes2 = []
e2 = engine.Engine(fake.FakeSource(lambda: _clk[0]), lambda: _clk[0],
                   changes2.append, on_fetch=fetched2.append)
for _t in (100, 110, 120):
    _clk[0] = _t
    e2.tick()
check("on_fetch every tick", len(fetched2) == 3 and len(changes2) == 1)
check("on_fetch progress", fetched2[-1]["progress_ms"] == 20000)

# fake source
fs = fake.FakeSource(lambda: 100)
np = fs.fetch(100)
check("fake fetch", np["state"] in ("playing", "paused", "idle"))

# 토큰 만료: 400 invalid_grant -> AuthExpired(예외 클래스 상속), 엔진은 멈추고 재시도하지 않는다.
# 다른 400은 일반 오류로 백오프 재시도. 본문은 str(어댑터 r.text)과 bytes 둘 다 확인
_posts = [0]


def _mk_auth(resp):
    def _post(url, data=None, headers=None):
        _posts[0] += 1
        return resp
    return spotify.SpotifySource(
        http={"get": lambda url, headers=None: (204, "", {}), "post": _post},
        store_read=lambda p: {"refresh_token": "RT_X", "client_id": "C"},
        store_write=lambda p, d: None)


for _b in ('{"error":"invalid_grant"}', b'{"error":"invalid_grant"}'):
    _posts[0] = 0
    _clk3 = [1700000000]
    _logs3 = []
    _ch3 = []
    e3 = engine.Engine(_mk_auth((400, _b, {})), lambda: _clk3[0], _ch3.append, log=_logs3.append)
    e3.tick()
    for _i in range(3):
        _clk3[0] += engine.STOPPED_WAIT_SEC
        e3.tick()
    check("auth expired stop", e3.stopped() and _posts[0] == 1 and
          _ch3[0]["error"] == engine.AUTH_EXPIRED_ERROR and
          e3.next_wait() == engine.STOPPED_WAIT_SEC)
    check("auth expired log", "next=stopped" in _logs3[0] and "RT_X" not in _logs3[0])
_posts[0] = 0
e4 = engine.Engine(_mk_auth((400, '{"error":"invalid_client"}', {})), lambda: 1700000000, lambda np: None)
e4.tick()
check("other 400 retries", not e4.stopped() and e4.next_wait() == 10 and _posts[0] == 1)

# idle 단계: 처음 IDLE_FAST_FOR_S초는 IDLE_FAST_S초, 그 뒤 POLL_IDLE_SEC, playing이면 초기화
class _Seq:
    id = "x"

    def __init__(self, states):
        self.s = states

    def fetch(self, now):
        st = self.s.pop(0) if len(self.s) > 1 else self.s[0]
        return model.make("x", st, track_id="t" if st == "playing" else "", fetched_at=now)


_clk6 = [1700000000]
e6 = engine.Engine(_Seq(["idle"] * 40 + ["playing", "idle"]), lambda: _clk6[0], lambda np: None)
_w6 = []
for _i in range(42):
    e6.tick()
    _w6.append(e6.next_wait())
    _clk6[0] += e6.next_wait()
check("idle fast then slow", _w6[0] == engine.IDLE_FAST_S and _w6[39] == engine.POLL_IDLE_SEC)
check("idle reset after playing", _w6[41] == engine.IDLE_FAST_S)

# spotify: 가짜 http로 Bearer f-string, 오류 f-string, 파싱
calls = []
body = json.dumps({
    "is_playing": True, "progress_ms": 1000,
    "item": {"id": "t1", "name": "밤양갱", "duration_ms": 200000,
             "artists": [{"name": "비비"}], "album": {"name": "A", "images": []}},
})


def _get(url, headers=None):
    calls.append(headers["Authorization"])
    return 200, body, {}


def _post(url, data=None, headers=None):
    return 200, json.dumps({"access_token": "tok"}), {}


s = spotify.SpotifySource({"get": _get, "post": _post},
                          lambda p: {"refresh_token": "r"}, lambda p, d: None)
np = s.fetch(5)
check("spotify bearer", calls[0] == "Bearer tok")
check("spotify parse", np["title"] == "밤양갱" and np["state"] == "playing")

_t = [100]


def _slow_get(url, headers=None):
    _t[0] = 102   # 요청에 2초 걸림
    return _get(url, headers)


s3 = spotify.SpotifySource({"get": _slow_get, "post": _post},
                           lambda p: {"refresh_token": "r"}, lambda p, d: None, clock=lambda: _t[0])
check("spotify fetched_at response time", s3.fetch(100)["fetched_at"] == 102)

_imgs = [{"url": "u300", "width": 300}, {"url": "u64", "width": 64}, {"url": "u640", "width": 640}]
check("pick_image largest", spotify.pick_image(_imgs) == "u640")
check("pick_image want 300", spotify.pick_image(_imgs, 300) == "u300")
check("pick_image fallback", spotify.pick_image(_imgs, 1000) == "u640" and spotify.pick_image(None, 300) == "")


def _get500(url, headers=None):
    return 500, "", {}


s2 = spotify.SpotifySource({"get": _get500, "post": _post},
                           lambda p: {"refresh_token": "r"}, lambda p, d: None)
try:
    s2.fetch(5)
    check("spotify 500 raises", False)
except Exception as ex:
    check("spotify 500 msg", str(ex) == "spotify 500")

# Tab5 렌더러 + 가짜 LCD (M5 모듈 없음)
from tests.fake_lcd import FakeLcd
from targets.tab5 import renderer as R

check("no M5 on host", R._DEFAULT_LCD is None)
lcd = FakeLcd()
r = R.Renderer(lcd=lcd)
r.begin(layout.LAYOUT)
check("render once", r.render(model.make("fake", "playing", track_id="a", title="밤양갱 " * 10,
                                         duration_ms=1000)))
check("render skip", not r.render(model.make("fake", "playing", track_id="a", title="밤양갱 " * 10)))
check("tick scroll", r.tick(500) and r.offset() > 0)
lcd.reset()
check("update progress", r.update(model.make("fake", "playing", track_id="a", title="밤양갱 " * 10,
                                            progress_ms=1000, duration_ms=1000)))
check("update no clear", "clear" not in lcd.names() and lcd.strings() == ["0:01 / 0:01"])
check("update other track skip", not r.update(model.make("fake", "playing", track_id="b")))

# 대기 화면: 레코드판 원호, 점, 마지막 확인 시각 (time.localtime, % 포맷, 각도 나머지)
lcd5 = FakeLcd()
r5 = R.Renderer(lcd=lcd5, ticks_ms=lambda: 0)
r5.begin(layout.LAYOUT)
r5.render(model.make("fake", "idle", fetched_at=1700000000))
check("idle text", R.MSG_IDLE in lcd5.strings() and
      any(s.startswith(R.MSG_LAST_CHECK) for s in lcd5.strings()))
check("idle disc", any(c[0] == "fillArc" and c[7] == R.SHEEN for c in lcd5.calls))
lcd5.reset()
for _i in range(500):
    r5.tick(33)
_arcs5 = [c for c in lcd5.calls if c[0] == "fillArc"]
check("idle spin arcs", len(_arcs5) > 0 and all(0 <= c[5] <= c[6] <= 360 for c in _arcs5))
check("idle no clear", "clear" not in lcd5.names())

# 진행 보간: 가짜 ticks_ms + 기기와 같은 time.ticks_diff(MicroPython이면 진짜)
_tk = [0]
lcd3 = FakeLcd()
r3 = R.Renderer(lcd=lcd3, ticks_ms=lambda: _tk[0])
r3.begin(layout.LAYOUT)
r3.render(model.make("fake", "playing", track_id="a", title="밤양갱",
                     progress_ms=65000, duration_ms=200000))
lcd3.reset()
_tk[0] = 999
check("interp same second", not r3.tick(33) and lcd3.calls == [])
_tk[0] = 1000
check("interp next second", r3.tick(33) and lcd3.strings() == ["1:06 / 3:20"])
lcd3.reset()
_tk[0] = 500000
r3.tick(33)
check("interp clamp", lcd3.strings() == ["3:20 / 3:20"] and not r3.tick(33))
check("default ticks", R._default_ticks_ms()() >= 0 and R._default_ticks_diff()(5, 2) == 3)

# 앨범 이미지: SOF 판별, 1.6배, 캐시로 다시 그리기, progressive 거르기
from tests.fake_jpeg import make_jpeg

check("sof baseline", R.jpeg_sof(make_jpeg(300, 300)) == (0xC0, 300, 300))
check("sof progressive", R.jpeg_sof(make_jpeg(640, 640, 0xC2))[0] == 0xC2 and R.jpeg_sof(b"<html>") is None)
lcd4 = FakeLcd()
r4 = R.Renderer(lcd=lcd4, ticks_ms=lambda: 0)
r4.begin(layout.LAYOUT)
_anp = model.make("fake", "playing", track_id="a", title="밤양갱", art_url="https://i/a", duration_ms=1000)
r4.render(_anp)
_u = r4.take_art_request()
check("art request once", _u == "https://i/a" and r4.take_art_request() is None)
check("art show 1.6", r4.show_art(_u, make_jpeg(300, 300)) == (300, 300) and lcd4.jpgs()[-1][8] == 1.6)
r4.render(model.make("fake", "paused", track_id="a", title="밤양갱", art_url="https://i/a", duration_ms=1000))
check("art cache redraw", len(lcd4.jpgs()) == 2)
try:
    r4.render(model.make("fake", "playing", track_id="b", art_url="https://i/p"))
    r4.show_art(r4.take_art_request(), make_jpeg(640, 640, 0xC2))
    check("art progressive raises", False)
except Exception as ex:
    check("art progressive raises", "progressive" in str(ex) and len(lcd4.jpgs()) == 2)
r.status("Wi-Fi 연결 중")

# registry: 이름으로 소스 고르기
from core.sources import registry

check("registry fake", registry.load_source("fake", {"clock": lambda: 1}).id == "fake")
try:
    registry.load_source("tidal", {})
    check("registry unknown raises", False)
except Exception as ex:
    check("registry unknown msg", str(ex) == "알 수 없는 소스: tidal")

# targets.tab5.app: import만으로는 실행되지 않고, fake로 한 tick 돈다
from targets.tab5 import app as tab5_app

lcd2 = FakeLcd()


def _one(engine_, renderer_, art_=None):
    engine_.tick()
    renderer_.tick(33)


eng = tab5_app.run({"source": "fake"}, {
    "lcd": lcd2, "http": {}, "store_read": lambda p: {}, "store_write": lambda p, d: None,
    "clock": lambda: 1000, "loop": _one,
})
check("tab5 app run fake", eng is not None and "Blinding Lights" in lcd2.strings())

# tab5 app: 앨범 이미지 받기 로그, 실패 원인, 루프 한 번(_frame) — 기기와 같은 ticks 함수
_tm, _td, _ta = tab5_app._ticks()
_logs = []
lcd5 = FakeLcd()
r5 = R.Renderer(lcd=lcd5)
r5.begin(layout.LAYOUT)
r5.render(model.make("spotify", "playing", track_id="a", title="밤양갱", art_url="https://i/a",
                     duration_ms=200000))
check("load_art ok", tab5_app._load_art(r5, lambda u: (200, make_jpeg(300, 300, size=4000), {}),
                                        _logs.append, _tm, _td)
      and _logs[-1].startswith("[art] 300x300 4000B get=") and "draw=" in _logs[-1])
r5.render(model.make("spotify", "playing", track_id="b", art_url="https://i/b"))
tab5_app._load_art(r5, lambda u: (404, None, {}), _logs.append, _tm, _td)
check("load_art http fail", _logs[-1].startswith("[art] 받기 실패: HTTP 404 get="))
r5.render(model.make("spotify", "playing", track_id="c", art_url="https://i/c"))
tab5_app._load_art(r5, lambda u: (200, make_jpeg(300, 300, 0xC2, size=900), {}), _logs.append, _tm, _td)
check("load_art progressive", _logs[-1].startswith("[art] 그리기 실패: progressive JPEG 900B get="))


def _raise_os(u):
    raise OSError(-202)


r5.render(model.make("spotify", "playing", track_id="d", art_url="https://i/d"))
tab5_app._load_art(r5, _raise_os, _logs.append, _tm, _td)
check("load_art oserror", _logs[-1].startswith("[art] 받기 실패: OSError"))


class _ME:
    n = 0

    def tick(self):
        self.n += 1

    def next_wait(self):
        return 10


_seen = []


class _MR:
    def tick(self, ms):
        _seen.append(ms)


_st = {"last": _tm(), "next_poll": _tm()}
_me = _ME()
tab5_app._frame(_me, _MR(), lambda: True, _st, _tm, _td, _ta)
check("frame skips poll on art", _me.n == 0 and len(_seen) == 1)
tab5_app._frame(_me, _MR(), lambda: False, _st, _tm, _td, _ta)
check("frame polls", _me.n == 1 and 0 <= _seen[-1] <= tab5_app.MAX_FRAME_MS)

# engine: 콜백 예외가 나도 다음 tick이 돈다
_clk3 = [100]
logs3 = []
calls3 = []


def _bad_cb(np_):
    calls3.append(1)
    raise ValueError("cb")


e3 = engine.Engine(fake.FakeSource(lambda: _clk3[0]), lambda: _clk3[0], _bad_cb,
                   log=logs3.append, on_fetch=_bad_cb)
e3.tick()
_clk3[0] = 110
e3.tick()
check("engine survives callback errors", len(calls3) == 4)
check("callback error logged", any("on_change 오류: ValueError cb" in l for l in logs3))

# tab5 adapters: HTTP 모듈은 처음 요청할 때 고른다, form 인코딩, 헤더 소문자
from targets.tab5 import adapters as A

check("adapters import loads no http", A._http["lib"] is None)
_saved_names = A.HTTP_MODULES
A.HTTP_MODULES = ("no_such_http_mod_1", "no_such_http_mod_2")
try:
    A.http_get("https://x")
    check("no http raises", False)
except Exception as ex:
    check("no http msg", str(ex) == "HTTP 모듈 없음")

# fake 소스는 HTTP 모듈 없이 돈다 (env에 http 없음 → 실제 adapters 경로)
lcd3 = FakeLcd()
eng3 = tab5_app.run({"source": "fake"}, {
    "lcd": lcd3, "store_read": lambda p: {}, "store_write": lambda p, d: None,
    "clock": lambda: 1000, "loop": _one,
})
check("fake without http", eng3 is not None and A._http["lib"] is None)

# spotify인데 HTTP 모듈이 없으면 짧은 문구가 화면에 나온다
lcd4 = FakeLcd()
tab5_app.run({"source": "spotify"}, {
    "lcd": lcd4, "store_read": lambda p: {"refresh_token": "r"}, "store_write": lambda p, d: None,
    "clock": lambda: 1000, "loop": _one, "connect_wifi": lambda s, p: True,
})
check("no http on screen", "HTTP 모듈 없음" in lcd4.strings())
A.HTTP_MODULES = _saved_names


class _FakeResp:
    status_code = 429
    text = ""
    headers = {"Retry-After": "7"}

    def close(self):
        pass


# 가짜 requests2: 기기에서 확인한 대로 dict 본문은 TypeError, 응답 헤더 키는 받은 그대로(어댑터가 소문자로)
from tests.fake_requests2 import FakeRequests2

try:
    FakeRequests2().post("https://t", data={"a": "b"})
    check("fake requests2 rejects dict", False)
except TypeError as ex:
    check("fake requests2 rejects dict", "buffer protocol" in str(ex))

_fl = FakeRequests2({("GET", "https://x"): (429, "", {"Retry-After": "7"}),
                     ("POST", "https://t"): (200, "{}")})
sys.modules["requests2"] = _fl
A._reset()
check("requests2 picked", A.http_get("https://x")[2] == {"retry-after": "7"} and A._http["name"] == "requests2")
A.http_post("https://t", data={"refresh_token": "a+b/c="})
_m, _u, _body, _hdrs = _fl.calls[-1]
check("requests2 gets encoded str", _body == "refresh_token=a%2Bb%2Fc%3D"
      and _hdrs["Content-Type"] == "application/x-www-form-urlencoded")

# http_get_bytes: 바이너리 본문, 크기 상한, 인증 헤더 없음
_jpg = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + bytes(range(256))
_fl.routes[("GET", "https://i/img")] = (200, _jpg, {"Content-Length": str(len(_jpg))})
_fl.routes[("GET", "https://i/big")] = (200, _jpg, {"Content-Length": "999999"})
A._reset()
check("get_bytes ok", A.http_get_bytes("https://i/img")[1] == _jpg and _fl.calls[-1][3] == {})
try:
    A.http_get_bytes("https://i/big")
    check("get_bytes too big raises", False)
except Exception as ex:
    check("get_bytes too big", "너무 큼" in str(ex) and not _fl.responses[-1].content_read)
del sys.modules["requests2"]
A._reset()

# spotify 한 tick: 실제 어댑터 + 가짜 requests2 (기기에서 실패한 흐름)
_playing = json.dumps({"is_playing": True, "progress_ms": 1000,
                       "item": {"id": "t9", "name": "밤양갱", "duration_ms": 200000,
                                "artists": [{"name": "비비"}], "album": {"name": "A", "images": []}}})
_fl2 = FakeRequests2({
    ("POST", "https://accounts.spotify.com/api/token"): (200, json.dumps({"access_token": "AT"})),
    ("GET", "https://api.spotify.com/v1/me/player/currently-playing"): (200, _playing),
})
sys.modules["requests2"] = _fl2
A._reset()
_cfg = {"source": "spotify", "client_id": "C", "refresh_token": "R+/=", "secrets_path": "/flash/config.json"}
lcd10 = FakeLcd()
tab5_app.run(None, {
    "lcd": lcd10, "store_read": lambda p: dict(_cfg) if p == "/flash/config.json" else {},
    "store_write": lambda p, d: None, "clock": lambda: 1000, "loop": _one,
    "connect_wifi": lambda s, p: True,
})
check("spotify via requests2", "밤양갱" in lcd10.strings() and len(_fl2.calls) == 2)
del sys.modules["requests2"]
A._reset()

# 기기 메모리의 옛 모듈 지우기 (tools/run_tab5.ps1이 run() 전에 실행하는 코드)
[sys.modules.pop(k) for k in list(sys.modules) if k.split('.')[0] in ('core', 'targets')]
check("purge modules", not [k for k in sys.modules if k.split('.')[0] in ('core', 'targets')])
from targets.tab5 import app as tab5_app
from targets.tab5 import adapters as A
from core import engine
check("form encode", sorted(A.form_encode({"a": "x+y/z=w", "b": "한 글"}).split("&"))
      == ["a=x%2By%2Fz%3Dw", "b=%ED%95%9C+%EA%B8%80"])

# config.json이 없으면 문구를 보이고 멈춘다 / 바깥 예외 처리
lcd5 = FakeLcd()
check("config missing", tab5_app.run(None, {"lcd": lcd5, "http": {}, "store_read": lambda p: {},
                                            "store_write": lambda p, d: None}) is None
      and lcd5.strings()[-1] == "설정 파일 없음: /flash/config.json")


def _boom(engine_, renderer_, art_=None):
    raise RuntimeError("boom")


lcd6 = FakeLcd()
tab5_app.run({"source": "fake"}, {"lcd": lcd6, "http": {}, "store_read": lambda p: {},
                                  "store_write": lambda p, d: None, "clock": lambda: 1, "loop": _boom})
check("run catches", lcd6.strings()[-1] == "RuntimeError: boom")

# 디버그 로그: 엔진 error=, HTTP 로그(쿼리·본문 없음), 예외 이름, 시작 로그
logs7 = []
e7 = engine.Engine(_RL(), lambda: 1700000000, lambda np_: None, log=logs7.append)
e7.tick()
check("engine log error", logs7[0].endswith("error=호출 제한, 60초 후 재시도"))


class _ErrLib:
    def get(self, url, headers=None):
        raise OSError(-9984)

    def post(self, url, data=None, headers=None):
        return _FakeResp()


sys.modules["requests2"] = _ErrLib()
A._reset()
logs8 = []
A.set_log(logs8.append)
try:
    A.http_get("https://api.spotify.com/v1/x?locale=ko-KR", headers={"Authorization": "Bearer T"})
except OSError:
    pass
A.http_post("https://accounts.spotify.com/api/token", data={"refresh_token": "RTX"})
check("http log fail", logs8[0].startswith("[http] GET https://api.spotify.com/v1/x 실패: OSError"))
check("http log post", logs8[1] == "[http] POST https://accounts.spotify.com/api/token -> 429")
check("http log no secrets", all("RTX" not in l and "Bearer" not in l and "locale" not in l for l in logs8))
del sys.modules["requests2"]
A._reset()

logs9 = []
tab5_app._log_start(logs9.append, "spotify")
check("start log", logs9[0].startswith("[app] 시각 ") and logs9[0].endswith("source=spotify"))

print("impl:", sys.implementation.name, sys.implementation.version)
print("OK", len(ok), "checks")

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

# fake source
fs = fake.FakeSource(lambda: 100)
np = fs.fetch(100)
check("fake fetch", np["state"] in ("playing", "paused", "idle"))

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
r.status("Wi-Fi 연결 중")

print("impl:", sys.implementation.name, sys.implementation.version)
print("OK", len(ok), "checks")

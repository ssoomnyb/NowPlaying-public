"""refresh token 만료(400 invalid_grant): 재시도하지 않고 멈추고, 화면·로그·웹에 재인증 필요를 알린다."""
import json

import pytest

from core.engine import Engine, AuthExpired, AUTH_EXPIRED_ERROR, STOPPED_WAIT_SEC
from core.sources.spotify import SpotifySource
from tests.fake_lcd import FakeLcd

RT = "RT_SECRET_VALUE"
CID = "CID_SECRET_VALUE"
AT = "AT_SECRET_VALUE"
INVALID_GRANT = (400, json.dumps({"error": "invalid_grant", "error_description": "Refresh token revoked"}), {})


class _FakeHttp:
    """토큰 POST는 token_resp(값 또는 예외), GET은 204(재생 없음)."""

    def __init__(self, token_resp):
        self.token_resp = token_resp
        self.posts = 0
        self.gets = 0

    def post(self, url, data=None, headers=None):
        self.posts += 1
        if isinstance(self.token_resp, Exception):
            raise self.token_resp
        return self.token_resp

    def get(self, url, headers=None):
        self.gets += 1
        return (204, "", {})

    def adapter(self):
        return {"get": self.get, "post": self.post}


def _source(http):
    return SpotifySource(
        http=http.adapter(),
        store_read=lambda p: {"refresh_token": RT, "client_id": CID},
        store_write=lambda p, d: None,
    )


def _engine(http, logs=None, changes=None, t=None):
    t = t if t is not None else [1000]
    return Engine(_source(http), lambda: t[0],
                  (changes if changes is not None else []).append,
                  log=(logs.append if logs is not None else None))


# ---- 소스: 어떤 실패가 AuthExpired인가 ----

def test_refresh_invalid_grant_raises_auth_expired():
    http = _FakeHttp(INVALID_GRANT)
    with pytest.raises(AuthExpired) as ei:
        _source(http).refresh_auth()
    msg = str(ei.value)
    assert RT not in msg and CID not in msg and "revoked" not in msg


def test_fetch_401_then_invalid_grant_raises_auth_expired():
    http = _FakeHttp(INVALID_GRANT)
    http.get = lambda url, headers=None: (401, "", {})
    src = _source(http)
    src._token = "old"
    with pytest.raises(AuthExpired):
        src.fetch(1.0)


@pytest.mark.parametrize("resp", [
    (400, json.dumps({"error": "invalid_client"}), {}),
    (400, "not json", {}),
    (400, "", {}),
    (500, json.dumps({"error": "invalid_grant"}), {}),   # 400이 아니면 일반 오류
    (503, "", {}),
])
def test_other_refresh_failures_are_generic(resp):
    with pytest.raises(Exception) as ei:
        _source(_FakeHttp(resp)).refresh_auth()
    assert not isinstance(ei.value, AuthExpired)
    assert str(ei.value) == "token refresh %d" % resp[0]


def test_network_error_is_generic():
    with pytest.raises(Exception) as ei:
        _source(_FakeHttp(OSError("timeout"))).refresh_auth()
    assert not isinstance(ei.value, AuthExpired)


# ---- 엔진: 멈춤 vs 재시도 ----

def test_engine_stops_on_invalid_grant_without_retry():
    http = _FakeHttp(INVALID_GRANT)
    changes = []
    t = [1000]
    eng = _engine(http, changes=changes, t=t)
    np = eng.tick()
    assert np["state"] == "error" and np["error"] == AUTH_EXPIRED_ERROR
    assert eng.stopped()
    assert eng.next_wait() == STOPPED_WAIT_SEC
    assert changes == [np]
    for _ in range(5):
        t[0] += STOPPED_WAIT_SEC
        assert eng.tick() is None
    assert http.posts == 1 and http.gets == 0     # 한 번만 시도하고 멈춘다
    assert eng.next_wait() == STOPPED_WAIT_SEC
    assert len(changes) == 1


@pytest.mark.parametrize("resp", [
    (400, json.dumps({"error": "invalid_client"}), {}),
    (500, "", {}),
    OSError("network down"),
])
def test_engine_keeps_retrying_other_errors(resp):
    http = _FakeHttp(resp)
    t = [1000]
    eng = _engine(http, t=t)
    waits = []
    for _ in range(3):
        np = eng.tick()
        assert np["state"] == "error" and np["error"] != AUTH_EXPIRED_ERROR
        waits.append(eng.next_wait())
        t[0] += eng.next_wait()
    assert not eng.stopped()
    assert http.posts == 3
    assert waits == [10, 20, 40]    # 기존 백오프 그대로


def test_engine_log_has_no_token_values():
    logs = []
    http = _FakeHttp(INVALID_GRANT)
    eng = _engine(http, logs=logs)
    eng.tick()
    eng.tick()
    out = "\n".join(logs)
    assert "error=" + AUTH_EXPIRED_ERROR in out and "next=stopped" in out
    for v in (RT, CID, AT, "revoked"):
        assert v not in out


# ---- Tab5 화면 ----

def _tab5_draw(error):
    from core.layout import LAYOUT
    from core.model import make
    from targets.tab5 import renderer as R
    lcd = FakeLcd()
    r = R.Renderer(lcd=lcd)
    r.begin(LAYOUT)
    r.render(make("spotify", "error", error=error, fetched_at=1))
    return R, lcd


def test_tab5_auth_expired_screen_differs_from_generic_error():
    R, lcd = _tab5_draw(AUTH_EXPIRED_ERROR)
    s = lcd.strings()
    assert R.MSG_REAUTH in s and R.MSG_REAUTH_HOW in s
    assert "python tools\\auth_spotify.py" in R.MSG_REAUTH_HOW
    assert "오류" not in s
    colors = [c[1] for c in lcd.calls if c[0] == "setTextColor"]
    assert R.WARN in colors

    R, lcd = _tab5_draw("token refresh 500")
    s = lcd.strings()
    assert "오류" in s and "token refresh 500" in s and R.MSG_REAUTH not in s


def test_tab5_renderer_fallback_matches_engine():
    from targets.tab5 import renderer as R
    assert R.AUTH_EXPIRED_ERROR == AUTH_EXPIRED_ERROR


def test_tab5_app_invalid_grant_shows_reauth_and_stops(capsys):
    from targets.tab5 import app
    from targets.tab5 import renderer as R
    http = _FakeHttp(INVALID_GRANT)
    cfg = {"source": "spotify", "ssid": "S", "password": "P", "client_id": CID,
           "refresh_token": RT, "secrets_path": app.CONFIG_PATH}
    lcd = FakeLcd()
    polls = []

    def loop(engine, renderer, art=None):
        for _ in range(3):
            engine.tick()
            polls.append(engine.next_wait())

    env = {"lcd": lcd, "http": http.adapter(),
           "store_read": lambda p: dict(cfg) if p == app.CONFIG_PATH else {},
           "store_write": lambda p, d: None, "clock": lambda: 1000,
           "connect_wifi": lambda s, p: True, "loop": loop}
    assert app.run(None, env) is not None
    assert R.MSG_REAUTH in lcd.strings()
    assert http.posts == 1
    assert polls == [STOPPED_WAIT_SEC] * 3
    out = capsys.readouterr().out
    for v in (RT, CID, "revoked"):
        assert v not in out


# ---- PC 허브: 로그 한 줄, 웹 응답 ----

def test_pc_hub_logs_one_line_and_serves_error(monkeypatch, capsys):
    from targets.pc import app, hub
    monkeypatch.setitem(hub.STATE, "np", None)
    http = _FakeHttp(INVALID_GRANT)

    def loop(engine, renderer):
        for _ in range(3):
            engine.tick()

    engine = app.run({"source": "spotify", "port": 9999},
                     {"http": http.adapter(),
                      "store_read": lambda p: {"refresh_token": RT, "client_id": CID},
                      "store_write": lambda p, d: None,
                      "clock": lambda: 1000, "loop": loop, "serve": lambda p: None})
    assert engine.stopped() and http.posts == 1
    assert hub.STATE["np"]["state"] == "error"
    assert hub.STATE["np"]["error"] == AUTH_EXPIRED_ERROR
    body = json.dumps(hub.STATE["np"], ensure_ascii=False)
    out = capsys.readouterr().out
    auth_lines = [l for l in out.splitlines() if l.startswith("[auth]")]
    assert len(auth_lines) == 1 and "auth_spotify.py" in auth_lines[0]
    for v in (RT, CID, AT, "revoked"):
        assert v not in out and v not in body

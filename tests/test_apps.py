import importlib
import pathlib
import sys

from tests.fake_lcd import FakeLcd

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _one_tick(engine, renderer):
    engine.tick()
    renderer.tick(33)


def _tab5_env(**kw):
    stored = {}
    env = {
        "lcd": FakeLcd(),
        "http": {"get": None, "post": None},
        "store_read": lambda p: stored.get(p, {}),
        "store_write": lambda p, d: stored.__setitem__(p, d),
        "clock": lambda: 1000,
        "connect_wifi": lambda ssid, pw: True,
        "loop": _one_tick,
    }
    env.update(kw)
    return env


# ---- import 시점에는 실행하지 않는다 ----

def test_tab5_app_import_does_not_run(monkeypatch):
    monkeypatch.delitem(sys.modules, "targets.tab5.app", raising=False)
    mod = importlib.import_module("targets.tab5.app")
    assert callable(mod.run)
    assert "M5" not in sys.modules   # run이 돌았다면 import M5에서 실패했을 것


def test_boot_main_is_two_lines():
    text = (ROOT / "targets" / "tab5" / "boot_main.py").read_text(encoding="utf-8")
    assert text.strip().splitlines() == ["from targets.tab5.app import run", "run()"]


def test_pc_app_import_does_not_run():
    mod = importlib.import_module("targets.pc.app")
    assert callable(mod.run)


# ---- Tab5 run ----

def test_tab5_run_fake_one_tick():
    from targets.tab5 import app
    wifi = []
    env = _tab5_env(connect_wifi=lambda s, p: wifi.append(s) or True)
    engine = app.run({"source": "fake"}, env)
    assert engine is not None
    assert "Blinding Lights" in env["lcd"].strings()
    assert wifi == []   # fake는 Wi-Fi를 쓰지 않는다


def test_tab5_run_reads_config_from_store():
    from targets.tab5 import app
    env = _tab5_env()
    env["store_read"] = lambda p: {"source": "fake"} if p == app.CONFIG_PATH else {}
    assert app.run(None, env) is not None
    assert "Blinding Lights" in env["lcd"].strings()


def test_tab5_run_default_source_is_spotify_and_needs_auth():
    from targets.tab5 import app
    env = _tab5_env()
    assert app.run({}, env) is None
    assert env["lcd"].strings()[-1].startswith("인증 필요")


def test_tab5_run_unknown_source_shows_status():
    from targets.tab5 import app
    env = _tab5_env()
    assert app.run({"source": "tidal"}, env) is None
    assert env["lcd"].strings()[-1] == "알 수 없는 소스: tidal"


def test_tab5_run_wifi_failure_shows_status():
    from targets.tab5 import app
    env = _tab5_env(connect_wifi=lambda s, p: False)
    assert app.run({"source": "spotify"}, env) is None
    assert env["lcd"].strings()[-1] == "Wi-Fi 연결 실패"


# ---- HTTP 모듈 없음 / 설정 없음 / 바깥 예외 처리 ----

def _no_http_modules(monkeypatch):
    from targets.tab5 import adapters
    adapters._reset()
    for n in adapters.HTTP_MODULES:
        monkeypatch.setitem(sys.modules, n, None)
    return adapters


def test_tab5_run_real_adapters_no_http_module_short_message(monkeypatch):
    from targets.tab5 import app
    adapters = _no_http_modules(monkeypatch)
    env = _tab5_env()
    del env["http"]   # env 없이 실제 adapters의 HTTP 경로를 탄다
    env["store_read"] = lambda p: {"refresh_token": "r"} if p == app.SECRETS_PATH else {}
    assert app.run({"source": "spotify"}, env) is not None
    assert "HTTP 모듈 없음" in env["lcd"].strings()
    assert adapters._http["lib"] is None
    adapters._reset()


def test_tab5_run_fake_without_http_module(monkeypatch):
    from targets.tab5 import app
    adapters = _no_http_modules(monkeypatch)
    env = _tab5_env()
    del env["http"]
    assert app.run({"source": "fake"}, env) is not None
    assert "Blinding Lights" in env["lcd"].strings()
    assert adapters._http["lib"] is None   # HTTP 모듈을 찾지도 않았다


def test_tab5_run_config_missing():
    from targets.tab5 import app
    env = _tab5_env(store_read=lambda p: {})
    assert app.run(None, env) is None
    assert env["lcd"].strings()[-1] == "설정 파일 없음: /flash/config.json"


def test_tab5_run_catches_exception_and_shows_status(capsys):
    from targets.tab5 import app

    def boom(engine, renderer):
        raise RuntimeError("boom")

    env = _tab5_env(loop=boom)
    assert app.run({"source": "fake"}, env) is None
    assert env["lcd"].strings()[-1] == "RuntimeError: boom"
    assert "[app] RuntimeError: boom" in capsys.readouterr().out


def test_tab5_run_renderer_failure_prints_only(capsys):
    from targets.tab5 import app
    env = _tab5_env(lcd=object())   # width() 등이 없어 begin()에서 실패
    assert app.run({"source": "fake"}, env) is None
    assert "[app] AttributeError" in capsys.readouterr().out


# ---- PC run ----

def test_pc_run_fake_one_tick(monkeypatch):
    from targets.pc import app, hub
    monkeypatch.setitem(hub.STATE, "np", None)
    served = []
    engine = app.run({"source": "fake", "port": 9999},
                     {"http": {}, "store_read": lambda p: {}, "store_write": lambda p, d: None,
                      "clock": lambda: 1000, "loop": _one_tick, "serve": served.append})
    assert engine is not None
    assert served == [9999]
    assert hub.STATE["np"]["title"] == "Blinding Lights"


def test_pc_run_unknown_source(capsys):
    from targets.pc import app
    assert app.run({"source": "tidal"}, {"http": {}, "store_read": None, "store_write": None,
                                         "serve": lambda p: None}) is None
    assert "알 수 없는 소스: tidal" in capsys.readouterr().out


# ---- 기기 디버그 로그 ----

class _FakeWlan:
    def __init__(self, ok):
        self._ok = ok

    def active(self, v=None):
        return True

    def connect(self, ssid, pw):
        pass

    def isconnected(self):
        return self._ok

    def ifconfig(self):
        return ("172.20.10.2", "255.255.255.240", "172.20.10.1", "172.20.10.1")

    def status(self):
        return 201


def _fake_network(monkeypatch, ok):
    import types
    net = types.ModuleType("network")
    net.STA_IF = 0
    net.WLAN = lambda i: _FakeWlan(ok)
    monkeypatch.setitem(sys.modules, "network", net)
    from targets.tab5 import app
    monkeypatch.setattr(app.time, "sleep", lambda s: None, raising=False)


def test_tab5_debug_log_wifi_and_engine_without_secrets(monkeypatch, capsys):
    from targets.tab5 import app
    _fake_network(monkeypatch, ok=True)
    env = _tab5_env()
    del env["connect_wifi"]   # 실제 _connect_wifi + 가짜 network
    env["store_read"] = lambda p: {}
    app.run({"source": "spotify", "ssid": "SSID_FAKE", "password": "PW_FAKE"}, env)
    out = capsys.readouterr().out
    assert "[app] 시각 " in out and "source=spotify" in out
    assert "[wifi] 연결됨 ip=172.20.10.2" in out
    assert "SSID_FAKE" not in out and "PW_FAKE" not in out


def test_tab5_debug_log_wifi_failure_status(monkeypatch, capsys):
    from targets.tab5 import app
    _fake_network(monkeypatch, ok=False)
    env = _tab5_env()
    del env["connect_wifi"]
    assert app.run({"source": "spotify", "ssid": "S", "password": "P"}, env) is None
    assert "[wifi] 실패 status=201" in capsys.readouterr().out


def test_tab5_debug_false_prints_nothing(monkeypatch, capsys):
    from targets.tab5 import app
    env = _tab5_env()
    app.run({"source": "fake", "debug": False}, env)
    out = capsys.readouterr().out
    assert "[app]" not in out and "next=" not in out


def test_tab5_engine_log_on_by_default(capsys):
    from targets.tab5 import app
    app.run({"source": "fake"}, _tab5_env())
    assert "track_id=fake-1" in capsys.readouterr().out

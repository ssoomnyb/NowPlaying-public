# PC 진입점. targets/tab5/app.py와 같은 모양으로 어댑터·렌더러·소스를 조립한다.
# import 시점에는 아무것도 실행하지 않는다.
#
# config: {"source": "fake"|"spotify", "port": int, "verbose": bool}
# env(dict)로 바꿔 끼울 수 있는 것(테스트용): http, store_read, store_write, clock, loop, serve
import threading
import time

from core.engine import Engine, AUTH_EXPIRED_ERROR
from core.sources.registry import load_source

DEFAULT_SOURCE = "fake"


class HubRenderer:
    """허브용 렌더러. 화면 대신 웹 응답 상태(state["np"])를 갱신하고 콘솔에 찍는다."""

    def __init__(self, state, out=print):
        self._state = state
        self._out = out

    def begin(self, layout=None):
        pass

    def update(self, np):
        # 매 조회 결과(on_fetch). progress_ms를 최근 값으로 유지한다.
        self._state["np"] = np

    def render(self, np):
        # 곡이나 상태가 바뀔 때만(on_change)
        if np.get("state") == "error" and np.get("error") == AUTH_EXPIRED_ERROR:
            # 엔진이 조회를 멈췄다. 토큰 값은 넣지 않는다
            self._out("[auth] Spotify refresh token 만료(invalid_grant), 조회 멈춤: "
                      "python tools\\auth_spotify.py 실행 후 허브를 다시 시작하세요")
            return
        if np.get("title"):
            label = "%s - %s" % (np.get("title", ""), np.get("artist", ""))
        else:
            label = np.get("error") or ""
        self._out("[%s] %s" % (np.get("state"), label))

    def tick(self, ms):
        pass

    def status(self, msg):
        self._out("[status] %s" % msg)


def _adapters(env):
    if "http" in env and "store_read" in env and "store_write" in env:
        return env["http"], env["store_read"], env["store_write"]
    from targets.pc import adapters as a
    return ({"get": a.http_get, "post": a.http_post},
            env.get("store_read", a.store_read),
            env.get("store_write", a.store_write))


def _loop(engine, renderer):
    threading.Thread(target=engine.run, daemon=True).start()


def run(config=None, env=None):
    from targets.pc import hub

    config = config or {}
    env = env or {}
    http, store_read, store_write = _adapters(env)

    renderer = HubRenderer(hub.STATE)
    renderer.begin()

    name = config.get("source") or DEFAULT_SOURCE
    clock = env.get("clock", time.time)
    try:
        source = load_source(name, {
            "clock": clock,
            "http": http,
            "store_read": store_read,
            "store_write": store_write,
        })
    except Exception as e:
        renderer.status(str(e)[:64])
        return None

    if not source.is_ready():
        renderer.status("인증 필요: python tools\\auth_spotify.py 실행")
        return None

    log = print if config.get("verbose") else None
    engine = Engine(source, clock, renderer.render, log=log, on_fetch=renderer.update)
    env.get("loop", _loop)(engine, renderer)

    port = config.get("port") or hub.PORT
    print("Hub running: http://localhost:%d  (source=%s)" % (port, name))
    env.get("serve", hub.serve)(port)
    return engine

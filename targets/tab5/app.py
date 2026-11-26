# Tab5 진입점. 기기의 main.py(boot_main.py)가 run()을 부른다.
# import 시점에는 아무것도 실행하지 않는다.
#
# env(dict)로 기기 전용 부분을 바꿔 끼울 수 있다(PC 테스트용):
#   lcd, http, store_read, store_write, clock, connect_wifi, loop
import time

CONFIG_PATH = "/flash/config.json"
SECRETS_PATH = "/flash/secrets/spotify.json"
DEFAULT_SOURCE = "spotify"
FRAME_MS = 33   # 제목 스크롤 프레임 간격(약 30fps)


def _connect_wifi(ssid, password, timeout=10):
    try:
        import network
    except ImportError:
        return False
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    sta.connect(ssid, password)
    for _ in range(timeout * 2):
        if sta.isconnected():
            return True
        time.sleep(0.5)
    return False


def _default_lcd():
    import M5
    M5.begin()
    return M5.Lcd


def _loop(engine, renderer):
    last = time.ticks_ms()
    next_poll = last
    while True:
        now = time.ticks_ms()
        if time.ticks_diff(now, next_poll) >= 0:
            engine.tick()
            next_poll = time.ticks_add(now, int(engine.next_wait() * 1000))
        renderer.tick(time.ticks_diff(now, last))
        last = now
        time.sleep_ms(FRAME_MS)


def _adapters(env):
    # adapters.py는 import해도 HTTP 모듈을 불러오지 않는다(첫 요청 때 고른다).
    if "http" in env and "store_read" in env and "store_write" in env:
        return env["http"], env["store_read"], env["store_write"]
    from targets.tab5 import adapters as a
    return (env.get("http") or {"get": a.http_get, "post": a.http_post},
            env.get("store_read", a.store_read),
            env.get("store_write", a.store_write))


def _short(e):
    s = str(e)
    name = type(e).__name__
    return (name + ": " + s)[:64] if s else name


def run(config=None, env=None):
    # 바깥에서 모든 예외를 잡는다. 렌더러가 있으면 화면에, 없으면 print로만 남긴다.
    box = {}
    try:
        return _run(config, env or {}, box)
    except Exception as e:
        msg = _short(e)
        print("[app] " + msg)
        r = box.get("renderer")
        if r is not None:
            try:
                r.status(msg)
            except Exception as e2:
                print("[app] status 실패: " + _short(e2))
        return None


def _run(config, env, box):
    from core.engine import Engine
    from core.layout import LAYOUT
    from core.sources.registry import load_source
    from targets.tab5.renderer import Renderer

    lcd = env.get("lcd") or _default_lcd()
    renderer = Renderer(lcd=lcd)
    renderer.begin(LAYOUT)
    box["renderer"] = renderer

    http, store_read, store_write = _adapters(env)
    if config is None:
        config = store_read(CONFIG_PATH)
        if not config or not isinstance(config, dict):
            # 빈 dict로 기본값(spotify)에 넘어가지 않는다
            renderer.status("설정 파일 없음: " + CONFIG_PATH)
            return None

    name = config.get("source") or DEFAULT_SOURCE
    clock = env.get("clock", time.time)
    try:
        source = load_source(name, {
            "clock": clock,
            "http": http,
            "store_read": store_read,
            "store_write": store_write,
            "secrets_path": config.get("secrets_path") or SECRETS_PATH,
        })
    except Exception as e:
        renderer.status(str(e)[:64])
        return None

    # fake는 네트워크가 필요 없어서 Wi-Fi 없이 화면만 확인할 수 있다
    if name != "fake":
        renderer.status("Wi-Fi 연결 중")
        connect = env.get("connect_wifi", _connect_wifi)
        if not connect(config.get("ssid", ""), config.get("password", "")):
            renderer.status("Wi-Fi 연결 실패")
            return None

    if not source.is_ready():
        renderer.status("인증 필요: PC에서 auth_spotify.py 실행")
        return None

    engine = Engine(source, clock, renderer.render)
    env.get("loop", _loop)(engine, renderer)
    return engine

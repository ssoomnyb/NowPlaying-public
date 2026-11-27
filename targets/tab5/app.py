# Tab5 진입점. 기기의 main.py(boot_main.py)가 run()을 부른다.
# import 시점에는 아무것도 실행하지 않는다.
#
# env(dict)로 기기 전용 부분을 바꿔 끼울 수 있다(PC 테스트용):
#   lcd, http, store_read, store_write, clock, connect_wifi, loop
#
# /flash/config.json 키 (tools\upload_tab5_config.ps1이 만든다):
#   source        "spotify" | "fake"  (없으면 spotify)
#   ssid, password  Wi-Fi (fake면 쓰지 않음)
#   secrets_path  Spotify 토큰을 읽고 쓸 파일 (없으면 /flash/secrets/spotify.json).
#                 "/flash/config.json"이면 아래 두 키를 이 파일에서 읽고, 토큰이 바뀌면 이 파일에 다시 쓴다.
#   client_id, refresh_token  Spotify (core/sources/spotify.py가 읽는 이름)
#   art_px        앨범 이미지 선호 너비(px). 없으면 300 (480칸에 1.6배. 640보다 받기·그리기가 0.6초 빠르고
#                 기기에서 화질 차이가 느껴지지 않았다, 2026-11-28)
#   debug         true면 Wi-Fi, HTTP, 엔진 로그를 print로 남긴다 (없으면 true)
import time

CONFIG_PATH = "/flash/config.json"
SECRETS_PATH = "/flash/secrets/spotify.json"
DEFAULT_SOURCE = "spotify"
ART_PX = 300
FRAME_MS = 33   # 제목 스크롤 프레임 간격(약 30fps)


def _connect_wifi(ssid, password, timeout=10, log=None):
    # SSID와 비밀번호는 로그에 찍지 않는다
    try:
        import network
    except ImportError:
        if log:
            log("[wifi] network 모듈 없음")
        return False
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    if log:
        log("[wifi] 연결 중 (최대 %d초)" % timeout)
    sta.connect(ssid, password)
    for _ in range(timeout * 2):
        if sta.isconnected():
            if log:
                log("[wifi] 연결됨 ip=%s" % sta.ifconfig()[0])
            return True
        time.sleep(0.5)
    if log:
        log("[wifi] 실패 status=%s" % sta.status())
    return False


def _log_start(log, name):
    if not log:
        return
    t = time.localtime()
    # NTP 동기화 전이면 1970년으로 나온다(HTTPS 인증서 검증 실패를 의심할 단서)
    log("[app] 시각 %04d-%02d-%02d %02d:%02d:%02d, source=%s" % (t[0], t[1], t[2], t[3], t[4], t[5], name))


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

    # 기기 확인 기간에는 기본으로 로그를 켠다. config.json에 "debug": false면 끈다.
    log = print if config.get("debug", True) else None
    if "http" not in env:
        from targets.tab5 import adapters
        adapters.set_log(log)

    name = config.get("source") or DEFAULT_SOURCE
    _log_start(log, name)
    clock = env.get("clock", time.time)
    try:
        source = load_source(name, {
            "clock": clock,
            "http": http,
            "store_read": store_read,
            "store_write": store_write,
            "secrets_path": config.get("secrets_path") or SECRETS_PATH,
            "art_px": config.get("art_px") or ART_PX,
        })
    except Exception as e:
        renderer.status(str(e)[:64])
        return None

    # fake는 네트워크가 필요 없어서 Wi-Fi 없이 화면만 확인할 수 있다
    if name != "fake":
        renderer.status("Wi-Fi 연결 중")
        connect = env.get("connect_wifi") or (lambda s, p: _connect_wifi(s, p, log=log))
        if not connect(config.get("ssid", ""), config.get("password", "")):
            renderer.status("Wi-Fi 연결 실패")
            return None

    if not source.is_ready():
        renderer.status("인증 필요: PC에서 auth_spotify.py 실행")
        return None

    engine = Engine(source, clock, renderer.render, log=log, on_fetch=renderer.update)
    env.get("loop", _loop)(engine, renderer)
    return engine

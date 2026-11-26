import time

try:
    import network
    HAS_NETWORK = True
except ImportError:
    HAS_NETWORK = False

FRAME_MS = 33   # 제목 스크롤 프레임 간격(약 30fps)


def _connect_wifi(ssid, password, timeout=10):
    if not HAS_NETWORK:
        return False
    sta = network.WLAN(network.STA_IF)
    sta.active(True)
    sta.connect(ssid, password)
    for _ in range(timeout * 2):
        if sta.isconnected():
            return True
        time.sleep(0.5)
    return False


def _imports():
    # deploy_tab5.ps1은 adapters.py, renderer.py를 기기 루트에 올린다.
    try:
        from adapters import http_get, http_post, store_read, store_write
        from renderer import Renderer
    except ImportError:
        from targets.tab5.adapters import http_get, http_post, store_read, store_write
        from targets.tab5.renderer import Renderer
    return http_get, http_post, store_read, store_write, Renderer


def main():
    import M5
    from core.engine import Engine
    from core.layout import LAYOUT
    from core.sources.spotify import SpotifySource
    http_get, http_post, store_read, store_write, Renderer = _imports()

    M5.begin()
    cfg = store_read("/flash/config.json")
    renderer = Renderer()
    renderer.begin(LAYOUT)

    renderer.status("Wi-Fi 연결 중")
    if not _connect_wifi(cfg.get("ssid", ""), cfg.get("password", "")):
        renderer.status("Wi-Fi 연결 실패")
        return

    source = SpotifySource(
        http={"get": http_get, "post": http_post},
        store_read=store_read,
        store_write=store_write,
        secrets_path="/flash/secrets/spotify.json",
    )
    if not source.is_ready():
        renderer.status("인증 필요: PC에서 auth_spotify.py 실행")
        return

    engine = Engine(source, time.time, renderer.render)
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


main()

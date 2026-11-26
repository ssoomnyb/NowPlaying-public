import time

try:
    import network
    HAS_NETWORK = True
except ImportError:
    HAS_NETWORK = False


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


def main():
    from targets.tab5.adapters import http_get, http_post, store_read, store_write
    from targets.tab5.renderer import Renderer
    from core.engine import Engine
    from core.sources.spotify import SpotifySource

    cfg = store_read("/flash/config.json")
    renderer = Renderer()

    if not _connect_wifi(cfg.get("ssid", ""), cfg.get("password", "")):
        renderer.show_error("Wi-Fi failed")
        return

    source = SpotifySource(
        http={"get": http_get, "post": http_post},
        store_read=store_read,
        store_write=store_write,
        secrets_path="/flash/secrets/spotify.json",
    )

    engine = Engine(source, time.time, renderer.update)
    engine.run()


main()

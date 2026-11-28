# Tab5 앨범 이미지 확인 (기기 전용, PC에서는 돌지 않는다).
# 지금 재생 중인 곡의 album.images 목록을 보고, 640/300 JPEG를 받아
# 크기·받는 시간·메모리·baseline 여부를 찍고, 메모리 bytes로 drawJpg를 그려 본다.
#
# 실행 (PowerShell, 프로젝트 루트에서. 실행 중인 앱은 멈춘다):
#   python -m mpremote connect COM4 resume run tools\check_tab5_art.py
#
# 전제: deploy_tab5.ps1로 core/, targets/가 기기에 올라가 있고 /flash/config.json이 있다.
# 토큰은 출력하지 않는다. 응답에 r.text(이미지)나 dir(r)를 쓰지 않는다(UnicodeError).
# 응답 헤더 키는 서버가 보낸 이름 그대로라서 대소문자를 무시하고 찾는다.
import time, json, gc, network, requests2, M5
from core.sources.registry import load_source
from targets.tab5 import adapters as a

def header(r, name):
    h = r.headers or {}
    name = name.lower()
    for k in h:
        if str(k).lower() == name:
            return h[k]
    return None

def step(name):
    print("\n=====", name, "=====")

def sof(b):
    i = 2
    while i < len(b) - 9:
        if b[i] != 0xFF: i += 1; continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            return hex(m), "w", (b[i+7] << 8) | b[i+8], "h", (b[i+5] << 8) | b[i+6]
        if m == 0xFF or m == 0x01 or 0xD0 <= m <= 0xD8:
            i += 1 if m == 0xFF else 2; continue
        i += 2 + ((b[i+2] << 8) | b[i+3])
    return None

def fetch_img(url):
    gc.collect(); m0 = gc.mem_free(); t0 = time.ticks_ms()
    r = requests2.get(url)
    t1 = time.ticks_ms()
    print("status", r.status_code, header(r, "content-type"), header(r, "content-length"))
    print("headers", list(r.headers.keys()) if r.headers else r.headers)
    b = r.content
    t2 = time.ticks_ms(); r.close()
    print(type(b), len(b), b[:3], "get_ms", time.ticks_diff(t1, t0), "content_ms", time.ticks_diff(t2, t1))
    gc.collect(); print("mem", m0, "->", gc.mem_free())
    return b

def draw(b, scale, label):
    M5.Lcd.fillRect(40, 120, 480, 480, 0x282828)
    t0 = time.ticks_ms()
    try:
        ret = M5.Lcd.drawJpg(b, 40, 120, 480, 480, 0, 0, scale, scale)
        print(label, "drawJpg(bytes) ret", ret, "ms", time.ticks_diff(time.ticks_ms(), t0))
        return
    except Exception as e:
        print(label, "drawJpg(bytes) 예외", repr(e))
    try:
        ret = M5.Lcd.drawImage(b, 40, 120, 480, 480, 0, 0, scale, scale)
        print(label, "drawImage(bytes) ret", ret)
        return
    except Exception as e:
        print(label, "drawImage(bytes) 예외", repr(e))
    try:
        open("/flash/tmp_art.jpg", "wb").write(b)
        ret = M5.Lcd.drawJpg("/flash/tmp_art.jpg", 40, 120, 480, 480, 0, 0, scale, scale)
        print(label, "drawJpg(path) ret", ret)
    except Exception as e:
        print(label, "drawJpg(path) 예외", repr(e))

cfg = a.store_read("/flash/config.json")

step("A 그리기 함수, 메모리")
print([n for n in dir(M5.Lcd) if n.startswith("draw")])
gc.collect(); print("mem_free", gc.mem_free())
if M5.Lcd.width() < M5.Lcd.height():
    M5.Lcd.setRotation(1)   # 앱과 같은 가로 방향(art 칸 좌표가 맞게)

step("Wi-Fi")
w = network.WLAN(network.STA_IF)
if not w.isconnected():
    w.active(True); w.connect(cfg["ssid"], cfg["password"])
    for _ in range(20):
        if w.isconnected(): break
        time.sleep(0.5)
print("connected", w.isconnected())

step("B 이미지 목록")
src = load_source("spotify", {"clock": time.time, "http": {"get": a.http_get, "post": a.http_post},
    "store_read": a.store_read, "store_write": a.store_write,
    "secrets_path": cfg.get("secrets_path") or "/flash/secrets/spotify.json"})
src.fetch(time.time())
r = requests2.get("https://api.spotify.com/v1/me/player/currently-playing",
                  headers={"Authorization": "Bearer " + src._token})
d = json.loads(r.text); r.close()
imgs = d["item"]["album"]["images"]
for im in imgs: print(im["width"], im["height"], im["url"])
url640 = [im["url"] for im in imgs if im["width"] == 640][0]   # 없으면 IndexError로 멈춘다
url300 = [im["url"] for im in imgs if im["width"] == 300][0]
del d; gc.collect()

step("C 640 받기")
b640 = fetch_img(url640)
step("C 300 받기")
b300 = fetch_img(url300)

step("D baseline/progressive")
print("640", sof(b640))
print("300", sof(b300))

step("E 그리기 640 (0.75배)")
draw(b640, 0.75, "640")
time.sleep(5)
step("E 그리기 300 (1.6배)")
draw(b300, 1.6, "300")

step("F 정리")
del b640, b300; gc.collect(); print("mem_free", gc.mem_free())
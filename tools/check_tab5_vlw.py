# Tab5에서 .vlw 글꼴(loadFont)을 쓸 수 있는지 확인 (기기 전용, PC에서는 돌지 않는다).
# 남은 /flash 공간, 기기 Montserrat로 loadFont -> drawString -> unloadFont, 그리고 kr48.vlw가 있으면
# 불러오는 시간·그리는 시간·메모리 변화·2,350자 밖 글자("똠")를 어떻게 그리는지 찍고 화면에 20초 둔다.
# 토큰·config.json은 읽지 않는다.
#
# kr48.vlw 만들기 (PC):
#   python tools\make_vlw.py <NotoSansKR-Medium.ttf 등> --size 48 --out build\kr48.vlw
# 기기에 올리기 (폴더가 이미 있으면 mkdir 오류는 무시):
#   python -m mpremote connect COM4 resume fs mkdir :/flash/res
#   python -m mpremote connect COM4 resume fs mkdir :/flash/res/font
#   python -m mpremote connect COM4 resume fs cp build\kr48.vlw :/flash/res/font/kr48.vlw
#
# 실행 (PowerShell, 프로젝트 루트에서. 실행 중인 앱은 멈춘다):
#   python -m mpremote connect COM4 resume run tools\check_tab5_vlw.py
# 끝나면 앱 다시 띄우기: .\tools\run_tab5.ps1 -Port COM4
import gc
import os
import time
import M5

MONT = "/system/common/font/Montserrat-Medium-18.vlw"
KR = "/flash/res/font/kr48.vlw"
TEXTS = ("노래를 기다리는 중", "밤양갱 · 비비(BIBI)")
OUTSIDE = "똠"   # KS X 1001 2,350자 밖
BG = 0x000000
FG = 0xFFFFFF
SUB = 0xB3B3B3


def _ms(t0):
    return time.ticks_diff(time.ticks_ms(), t0)


def _err(e):
    return type(e).__name__ + " " + str(e)


def _size(path):
    try:
        return os.stat(path)[6]
    except OSError:
        return -1


# 1. /flash 남은 공간
try:
    st = os.statvfs("/flash")
    print("flash total %d KB, free %d KB" % (st[1] * st[2] // 1024, st[0] * st[3] // 1024))
except Exception as e:
    print("statvfs 실패:", _err(e))

lcd = M5.Lcd
if lcd.width() < lcd.height():
    lcd.setRotation(1)
lcd.clear(BG)
builtin = getattr(lcd.FONTS, "AlibabaSansKR24", None)


def label(text, x, y):
    # 기기 내장 한글 글꼴로 설명 글자
    if builtin is not None:
        lcd.setFont(builtin)
    lcd.setTextSize(1)
    lcd.setTextColor(SUB, BG)
    lcd.drawString(text, x, y)


# 2. API 확인: 기기에 있는 영문 vlw
print("loadFont", hasattr(lcd, "loadFont"), "unloadFont", hasattr(lcd, "unloadFont"))
try:
    t0 = time.ticks_ms()
    lcd.loadFont(MONT)
    lcd.setTextColor(FG, BG)
    lcd.drawString("Montserrat-Medium-18 loadFont OK", 20, 20)
    lcd.unloadFont()
    print("Montserrat: load+draw+unload OK, %d ms" % _ms(t0))
except Exception as e:
    print("Montserrat 실패:", _err(e))

# 3. 한글 48px vlw
size = _size(KR)
if size < 0:
    print(KR, "없음 (위 주석의 mpremote 명령으로 올리기)")
    label(KR + " 없음", 20, 80)
else:
    print(KR, size, "bytes")
    gc.collect()
    m0 = gc.mem_free()
    loaded = False
    try:
        t0 = time.ticks_ms()
        lcd.loadFont(KR)
        print("loadFont %d ms" % _ms(t0))
        loaded = True
    except Exception as e:
        print("kr48 loadFont 실패:", _err(e))
    gc.collect()
    m1 = gc.mem_free()
    print("mem_free %d -> %d (loadFont %+d)" % (m0, m1, m1 - m0))

    if loaded:
        y = 80
        try:
            fh = lcd.fontHeight()
        except Exception as e:
            fh = 64
            print("fontHeight 실패:", _err(e))
        print("fontHeight", fh)
        for text in TEXTS:
            try:
                lcd.setTextColor(FG, BG)
                t0 = time.ticks_ms()
                lcd.drawString(text, 20, y)
                d = _ms(t0)
                print("drawString %d ms, textWidth %d: %s" % (d, lcd.textWidth(text), text))
            except Exception as e:
                print("drawString 실패:", text, _err(e))
            y += fh + 16
        # 2,350자 밖: 빈칸인지, 폭이 0인지, 예외인지
        try:
            w = lcd.textWidth(OUTSIDE)
            lcd.setTextColor(FG, BG)
            lcd.drawString("[" + OUTSIDE + "]", 20, y)
            wb = lcd.textWidth("[" + OUTSIDE + "]")
            print("글자 밖 '%s': 예외 없음, textWidth %d, '[%s]' 폭 %d ('[]' 폭 %d)"
                  % (OUTSIDE, w, OUTSIDE, wb, lcd.textWidth("[]")))
        except Exception as e:
            print("글자 밖 '%s': 예외 %s" % (OUTSIDE, _err(e)))
        gc.collect()
        m2 = gc.mem_free()
        print("mem_free 그린 뒤 %d (불러온 뒤보다 %+d)" % (m2, m2 - m1))
        label("위: kr48.vlw  /  [ ] 안이 2,350자 밖 글자", 20, 660)

print("화면을 봐 주세요. 20초 뒤 끝납니다.")
time.sleep(20)
if size >= 0:
    try:
        lcd.unloadFont()
        gc.collect()
        print("unloadFont 뒤 mem_free", gc.mem_free())
    except Exception as e:
        print("unloadFont 실패:", _err(e))

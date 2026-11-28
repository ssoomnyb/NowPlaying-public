# Tab5 글꼴 확인 (기기 전용, PC에서는 돌지 않는다).
# M5.Lcd.FONTS에 있는 글꼴 이름을 찍고, "재생 중인 곡 없음"을 크기별로 그려 본다.
# 화면을 사진으로 찍어 비교한다. 30초 뒤 끝난다.
#
# 실행 (PowerShell, 프로젝트 루트에서. 실행 중인 앱은 멈춘다):
#   python -m mpremote connect COM4 resume run tools\check_tab5_fonts.py
# 끝나면 앱 다시 띄우기: .\tools\run_tab5.ps1 -Port COM4
import time, M5

lcd = M5.Lcd
if lcd.width() < lcd.height():
    lcd.setRotation(1)
print("lcd", lcd.width(), "x", lcd.height())

names = [n for n in dir(lcd.FONTS) if not n.startswith("_")]
print("FONTS", names)
kr = [n for n in names if "KR" in n or "Kr" in n]
print("KR fonts", kr)

MSG = "재생 중인 곡 없음"
lcd.clear(0x000000)
y = 10
# 한글 글꼴: 배율별 (정수 배율은 픽셀이 커져 계단이 생기는지 본다)
for fname in kr:
    f = getattr(lcd.FONTS, fname)
    for s in (1, 1.5, 2, 3):
        try:
            lcd.setFont(f)
            lcd.setTextSize(s)
            lcd.setTextColor(0xFFFFFF, 0x000000)
            lcd.drawString("%s x%s  %s" % (fname, s, MSG), 10, y)
            y += lcd.fontHeight() + 8
        except Exception as e:
            print("draw fail", fname, s, type(e).__name__, e)
        if y > lcd.height() - 120:
            break

# 영문 큰 글꼴이 있으면 비교용으로 (한글은 안 나올 수 있음)
for fname in ("DejaVu40", "DejaVu56", "DejaVu72"):
    f = getattr(lcd.FONTS, fname, None)
    if f is None or y > lcd.height() - 80:
        continue
    lcd.setFont(f); lcd.setTextSize(1)
    lcd.setTextColor(0xB3B3B3, 0x000000)
    lcd.drawString(fname + " Nothing playing 12:34", 10, y)
    y += lcd.fontHeight() + 8

lcd.setTextSize(1)
print("drawPng", hasattr(lcd, "drawPng"), "drawJpg", hasattr(lcd, "drawJpg"))
print("화면 사진을 찍어 주세요. 30초 뒤 끝납니다.")
time.sleep(30)

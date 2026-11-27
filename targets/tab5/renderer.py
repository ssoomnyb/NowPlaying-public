# Tab5 화면 렌더러 (UiFlow2 / M5.Lcd)
#
# 근거: https://uiflow-micropython.readthedocs.io/en/develop/hardware/display.html
#  - M5.Lcd 메서드는 camelCase만 있다 (snake_case는 AttributeError)
#  - 문서에 있는 것만 쓴다: width, height, setRotation, clear, fillRect, setFont,
#    setTextColor, setTextSize, drawString, textWidth, fontHeight,
#    startWrite, endWrite, newCanvas(w, h, bpp, psram), canvas.push(x, y)
#  - 색은 RGB888 정수(0xFFFFFF)다. 문서에 색 상수(COLOR.WHITE 등)는 없다.
#  - 한글 폰트는 M5.Lcd.FONTS.AlibabaSansKR24 (EFontKR24는 deprecated)
#
# PC 테스트에서는 가짜 LCD를 Renderer(lcd=...)로 넣는다.
# f-string은 쓰지 않는다(기기 MicroPython 빌드 차이를 피하려고).

try:
    import M5
    _DEFAULT_LCD = M5.Lcd
except ImportError:
    _DEFAULT_LCD = None

try:
    from core.layout import LAYOUT
except ImportError:
    LAYOUT = None

BG = 0x000000
FG = 0xFFFFFF
SUB = 0xB3B3B3
DIM = 0x535353
ACCENT = 0x1DB954
ART_BG = 0x282828

TITLE_SIZE = 2      # setTextSize 배율 (AlibabaSansKR24 기준)
BODY_SIZE = 1
SCROLL_PX_PER_SEC = 60
SCROLL_GAP = 80     # 제목이 한 바퀴 돌 때 끝과 처음 사이 간격(px)

MSG_IDLE = "재생 중인 곡 없음"
MSG_PAUSED = "일시정지"


def _fmt_time(ms):
    s = int(ms // 1000)
    return "%d:%02d" % (s // 60, s % 60)


class Renderer:
    def __init__(self, lcd=None, use_canvas=True):
        self._lcd = lcd if lcd is not None else _DEFAULT_LCD
        if self._lcd is None:
            raise Exception("M5.Lcd 없음: lcd를 주입하세요")
        self._use_canvas = use_canvas
        self._font = None
        self._layout = None
        self._sx = 1.0
        self._sy = 1.0
        self._title_canvas = None
        self._last_key = None
        self._title = ""
        self._title_w = 0
        self._scrolling = False
        self._offset = 0.0
        self._last_prog = None   # 마지막으로 그린 (state, progress_ms, duration_ms)
        self.redraws = 0
        self.progress_draws = 0

    # ---- 인터페이스 ----

    def begin(self, layout=None):
        lcd = self._lcd
        self._layout = layout or LAYOUT
        if lcd.width() < lcd.height():
            # Tab5 패널은 세로가 기본일 수 있다. 1은 가로 회전 값(기기에서 확인 필요).
            lcd.setRotation(1)
        cw = self._layout["canvas"]["w"]
        ch = self._layout["canvas"]["h"]
        self._sx = lcd.width() / cw
        self._sy = lcd.height() / ch
        self._font = _korean_font(lcd)
        if self._font is not None:
            lcd.setFont(self._font)
        lcd.clear(BG)
        self._make_title_canvas()
        self._last_key = None

    def render(self, np):
        key = (np.get("state"), np.get("track_id"), np.get("error"))
        if key == self._last_key:
            return False
        self._last_key = key
        self._draw_np(np)
        self.redraws += 1
        return True

    def update(self, np):
        # 매 조회 결과(on_fetch). 같은 곡·상태면 진행 바와 시간만 다시 그린다.
        # 곡이나 상태가 바뀐 경우는 뒤이어 오는 render(on_change)가 전체를 그린다.
        key = (np.get("state"), np.get("track_id"), np.get("error"))
        if key != self._last_key:
            return False
        state = np.get("state")
        if state not in ("playing", "paused") or not np.get("track_id"):
            return False
        prog = (state, np.get("progress_ms") or 0, np.get("duration_ms") or 0)
        if prog == self._last_prog:
            return False
        lcd = self._lcd
        lcd.startWrite()
        self._draw_progress(np, state)
        lcd.endWrite()
        self.progress_draws += 1
        return True

    def tick(self, ms):
        if not self._scrolling:
            return False
        loop = self._title_w + SCROLL_GAP
        self._offset = (self._offset + SCROLL_PX_PER_SEC * ms / 1000) % loop
        self._draw_title_scroll()
        return True

    def status(self, msg):
        lcd = self._lcd
        self._scrolling = False
        self._last_key = None   # 다음 render는 무조건 다시 그린다
        self._last_prog = None
        msg = str(msg)
        _, _, w, _ = self._box("title")
        # 제목 크기로 칸에 안 들어가면 본문 크기로 줄인다(경로 같은 긴 문구가 잘리지 않게)
        size = TITLE_SIZE if self._measure(msg, TITLE_SIZE) <= w else BODY_SIZE
        lcd.startWrite()
        lcd.clear(BG)
        self._text_in_box("title", msg, FG, size)
        lcd.endWrite()
        self.redraws += 1

    def offset(self):
        return int(self._offset)

    # ---- 내부 ----

    def _box(self, name):
        b = self._layout[name]
        return (int(b["x"] * self._sx), int(b["y"] * self._sy),
                int(b["w"] * self._sx), int(b["h"] * self._sy))

    def _make_title_canvas(self):
        # 캔버스는 한 번만 만들고 재사용한다 (문서: 프레임마다 만들면 메모리 할당 실패)
        self._title_canvas = None
        if not self._use_canvas:
            return
        x, y, w, h = self._box("title")
        try:
            c = self._lcd.newCanvas(w, h, 16, True)
            if self._font is not None:
                c.setFont(self._font)
            c.setTextSize(TITLE_SIZE)
            self._title_canvas = c
        except Exception:
            self._title_canvas = None   # 캔버스가 없으면 스크롤 없이 잘라서 표시

    def _measure(self, text, size):
        lcd = self._lcd
        lcd.setTextSize(size)
        w = lcd.textWidth(text)
        lcd.setTextSize(BODY_SIZE)
        return w

    def _fit(self, text, maxw, size):
        if self._measure(text, size) <= maxw:
            return text
        ell = "..."   # 폰트에 "…" 글리프가 없을 수 있어 ASCII로 쓴다
        n = len(text)
        while n > 0 and self._measure(text[:n] + ell, size) > maxw:
            n -= 1
        return text[:n] + ell

    def _text_in_box(self, name, text, color, size, fit=True):
        lcd = self._lcd
        x, y, w, h = self._box(name)
        lcd.fillRect(x, y, w, h, BG)
        if fit:
            text = self._fit(text, w, size)
        lcd.setTextSize(size)
        lcd.setTextColor(color, BG)
        fh = lcd.fontHeight()
        lcd.drawString(text, x, y + max(0, (h - fh) // 2))
        lcd.setTextSize(BODY_SIZE)

    def _draw_np(self, np):
        lcd = self._lcd
        state = np.get("state")
        self._scrolling = False
        self._offset = 0.0
        self._last_prog = None
        lcd.startWrite()
        lcd.clear(BG)
        if state == "error":
            self._text_in_box("title", "오류", FG, TITLE_SIZE)
            self._text_in_box("artist", str(np.get("error") or "알 수 없는 오류"), SUB, BODY_SIZE)
        elif state == "idle" or not np.get("track_id"):
            self._text_in_box("title", MSG_IDLE, SUB, TITLE_SIZE)
        else:
            self._draw_track(np, state)
        lcd.endWrite()

    def _draw_track(self, np, state):
        lcd = self._lcd
        ax, ay, aw, ah = self._box("art")
        lcd.fillRect(ax, ay, aw, ah, ART_BG)   # 앨범 아트는 아직 그리지 않는다(자리만)

        self._title = np.get("title") or ""
        _, _, tw, _ = self._box("title")
        self._title_w = self._measure(self._title, TITLE_SIZE)
        if self._title_w > tw and self._title_canvas is not None:
            self._scrolling = True
            self._draw_title_scroll()
        else:
            self._text_in_box("title", self._title, FG, TITLE_SIZE)

        self._text_in_box("artist", np.get("artist") or "", SUB, BODY_SIZE)
        self._text_in_box("album", np.get("album") or "", DIM, BODY_SIZE)
        self._draw_progress(np, state)

    def _draw_progress(self, np, state):
        lcd = self._lcd
        px, py, pw, ph = self._box("progress_bar")
        dur = np.get("duration_ms") or 0
        prog = np.get("progress_ms") or 0
        fill = int(pw * prog / dur) if dur > 0 else 0
        fill = max(0, min(pw, fill))
        lcd.fillRect(px, py, pw, ph, DIM)
        if fill > 0:
            lcd.fillRect(px, py, fill, ph, ACCENT)

        t = _fmt_time(prog) + " / " + _fmt_time(dur)
        if state == "paused":
            t = MSG_PAUSED + "  " + t
        self._text_in_box("time", t, SUB, BODY_SIZE, fit=False)
        self._last_prog = (state, prog, dur)

    def _draw_title_scroll(self):
        c = self._title_canvas
        x, y, w, h = self._box("title")
        c.fillRect(0, 0, w, h, BG)
        c.setTextColor(FG, BG)
        fh = self._lcd_font_height(TITLE_SIZE)
        ty = max(0, (h - fh) // 2)
        o = int(self._offset)
        c.drawString(self._title, -o, ty)
        c.drawString(self._title, -o + self._title_w + SCROLL_GAP, ty)
        c.push(x, y)

    def _lcd_font_height(self, size):
        lcd = self._lcd
        lcd.setTextSize(size)
        fh = lcd.fontHeight()
        lcd.setTextSize(BODY_SIZE)
        return fh


def _korean_font(lcd):
    fonts = getattr(lcd, "FONTS", None)
    if fonts is None:
        return None
    f = getattr(fonts, "AlibabaSansKR24", None)
    if f is None:
        f = getattr(fonts, "EFontKR24", None)
    return f

# Tab5 화면 렌더러 (UiFlow2 / M5.Lcd)
#
# 근거: https://uiflow-micropython.readthedocs.io/en/develop/hardware/display.html
#  - M5.Lcd 메서드는 camelCase만 있다 (snake_case는 AttributeError)
#  - 문서에 있는 것만 쓴다: width, height, setRotation, clear, fillRect, setFont,
#    setTextColor, setTextSize, drawString, textWidth, fontHeight,
#    startWrite, endWrite, newCanvas(w, h, bpp, psram), canvas.push(x, y)
#  - 대기 화면만 fillCircle, drawCircle, fillArc(x, y, r0, r1, 각도0, 각도1, 색)도 쓴다.
#    없으면 건너뛴다(getattr). 기기 확인: tools/check_tab5_idle.py
#  - 색은 RGB888 정수(0xFFFFFF)다. 문서에 색 상수(COLOR.WHITE 등)는 없다.
#  - 한글 폰트는 M5.Lcd.FONTS.AlibabaSansKR24 (EFontKR24는 deprecated)
#  - drawJpg(bytes, x, y, maxW, maxH, offX, offY, scaleX, scaleY): 메모리 bytes로 그려진다.
#    반환값은 None이라 실패는 예외로만 안다. baseline JPEG(SOF 0xC0)만 쓴다(기기 확인 2026-11-28).
#
# 앨범 이미지: 렌더러는 네트워크를 쓰지 않는다. 새 곡을 그리면 받을 URL을 남기고
# (take_art_request), app이 받아서 show_art(url, bytes)로 넘긴다. 마지막 이미지 bytes 하나를
# 들고 있다가, 같은 곡을 다시 그릴 때(일시정지, 오류·status 뒤) 다시 받지 않고 그린다.
#
# PC 테스트에서는 가짜 LCD를 Renderer(lcd=...)로 넣는다.
# f-string은 쓰지 않는다(기기 MicroPython 빌드 차이를 피하려고).
#
# 진행 보간: 조회 결과를 받은 순간의 ticks_ms를 기준으로, tick()마다 흐른 시간을
# progress_ms에 더한다. fetched_at은 쓰지 않는다(기기에서는 time.time()이 정수 초라
# 1초 단위로 잘리고, 단정밀도 float라 초 단위 epoch에 소수점을 붙일 수도 없다).
import time

try:
    import M5
    _DEFAULT_LCD = M5.Lcd
except ImportError:
    _DEFAULT_LCD = None

try:
    from core.layout import LAYOUT
except ImportError:
    LAYOUT = None

try:
    from core.engine import AUTH_EXPIRED_ERROR
except ImportError:
    AUTH_EXPIRED_ERROR = "PC에서 재인증 필요"

def _default_ticks_ms():
    f = getattr(time, "ticks_ms", None)
    if f is not None:
        return f
    return lambda: int(time.monotonic() * 1000)   # CPython 테스트용


def _default_ticks_diff():
    f = getattr(time, "ticks_diff", None)
    if f is not None:
        return f   # ticks_ms가 한 바퀴 돌아도 맞는 차이
    return lambda a, b: a - b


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

MSG_IDLE = "노래를 기다리는 중"
MSG_IDLE_SUB = "Spotify에서 재생하면 바로 나와요"
MSG_LAST_CHECK = "마지막 확인 "
MSG_PAUSED = "일시정지"

# 인증 만료(엔진이 조회를 멈춤): 일반 "오류"와 다르게 주황 제목 + 할 일
WARN = 0xF59B23
MSG_REAUTH = "재인증 필요"
MSG_REAUTH_HOW = "PC에서 python tools\\auth_spotify.py 실행"
MSG_REAUTH_NEXT = "그다음 설정을 다시 올리고 기기를 재시작"

# 대기 화면 레코드판. 판은 한 번 그리고, 프레임마다 밝은 줄무늬 2개와 라벨 쐐기만
# 원호(fillArc)로 조금씩 다시 그려 도는 것처럼 보이게 한다(전체를 다시 그리지 않는다).
# fillArc가 없으면 판은 멈춘 채로 둔다. 각도는 도(degree), 3시 방향 0도, 시계 방향.
DISC = 0x121212
GROOVE = 0x1E1E1E
SHEEN = 0x3A3A3A
WEDGE = 0x14833B
SPIN_DEG_PER_SEC = 30    # 12초에 한 바퀴. 조회 중 멈칫거림이 덜 보이게 천천히
SPIN_MIN_STEP = 2        # 이 각도 이상 돌았을 때만 다시 그린다
SHEEN_SPAN = 34          # 줄무늬 하나의 길이(도)
WEDGE_SPAN = 40
DOT_MS = 400             # 점 세 개가 하나씩 켜지는 간격


def _deg(a):
    # 각도(도, 0 이상)를 정수로 반올림. 지우는 원호와 칠하는 원호가 같은 함수로 경계를 맞춘다
    if a < 0:
        return -int(-a + 0.5)
    return int(a + 0.5)


def _fmt_time(ms):
    s = int(ms // 1000)
    return "%d:%02d" % (s // 60, s % 60)


class Renderer:
    def __init__(self, lcd=None, use_canvas=True, ticks_ms=None, ticks_diff=None, log=None):
        self._log = log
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
        self._ticks_ms = ticks_ms or _default_ticks_ms()
        self._ticks_diff = ticks_diff or _default_ticks_diff()
        # 진행 표시 기준: 받은 시점의 ticks, 그때의 progress_ms, duration_ms, state
        self._base_tick = 0
        self._base_prog = 0
        self._dur = 0
        self._pstate = None
        self._interp = False     # playing이고 duration이 있을 때만 보간
        self._last_prog = None   # 마지막으로 그린 (state, 표시 초, duration_ms)
        # 앨범 이미지
        self._art_url = ""       # 지금 화면에 이미지를 그릴 곡의 art_url ("" = 그릴 자리 없음)
        self._art_req = None     # app이 받아 갈 URL
        self._art_tried = None   # 마지막으로 받으러 간 URL(실패해도 같은 URL은 다시 받지 않는다)
        self._art_cache_url = None
        self._art_data = None
        self._art_size = None
        self.redraws = 0
        self.progress_draws = 0
        # 대기 화면
        self._idle = False
        self._angle = 0.0        # 마지막으로 그린 각도
        self._spin = 0.0         # 지금 각도(그리기 전)
        self._idle_ms = 0
        self._dot_phase = -1
        self._last_check = None  # 마지막으로 그린 "마지막 확인" 문구
        self._disc = None        # (cx, cy, r, 줄무늬 두 개의 (안, 밖) 반지름, 라벨 반지름)
        self.idle_draws = 0
        # 장식(레코드판, 점) 그리기가 실패하면 끄고 글자 대기 화면만 남긴다. 로그는 한 번만
        self._disc_off = False
        self._dots_off = False
        self._deco_logged = False

    # ---- 인터페이스 ----

    def set_log(self, log):
        # 앱이 설정(debug)을 읽은 뒤에 넣는다. None이면 남기지 않는다
        self._log = log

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
        # 매 조회 결과(on_fetch). 같은 곡·상태면 진행 기준을 새 값으로 다시 맞추고,
        # 표시하는 초가 바뀌었으면 진행 바와 시간만 다시 그린다.
        # 곡이나 상태가 바뀐 경우는 뒤이어 오는 render(on_change)가 전체를 그린다.
        key = (np.get("state"), np.get("track_id"), np.get("error"))
        if key != self._last_key:
            return False
        state = np.get("state")
        if self._idle:
            return self._draw_last_check(np)
        if state not in ("playing", "paused") or not np.get("track_id"):
            return False
        self._set_base(np, state)
        return self._show_progress(self._base_prog)

    def tick(self, ms):
        drew = False
        if self._scrolling:
            loop = self._title_w + SCROLL_GAP
            self._offset = (self._offset + SCROLL_PX_PER_SEC * ms / 1000) % loop
            self._draw_title_scroll()
            drew = True
        if self._interp:
            drew = self._show_progress(self._interp_prog()) or drew
        if self._idle:
            drew = self._tick_idle(ms) or drew
        return drew

    def status(self, msg):
        lcd = self._lcd
        self._scrolling = False
        self._idle = False
        self._last_key = None   # 다음 render는 무조건 다시 그린다
        self._last_prog = None
        self._interp = False
        self._art_url = ""      # 화면을 지웠으니 받아 오는 중인 이미지는 그리지 않는다
        self._art_req = None
        msg = str(msg)
        _, _, w, _ = self._box("title")
        # 제목 크기로 칸에 안 들어가면 본문 크기로 줄인다(경로 같은 긴 문구가 잘리지 않게)
        size = TITLE_SIZE if self._measure(msg, TITLE_SIZE) <= w else BODY_SIZE
        lcd.startWrite()
        try:
            lcd.clear(BG)
            self._text_in_box("title", msg, FG, size)
        finally:
            lcd.endWrite()
        self.redraws += 1

    def offset(self):
        return int(self._offset)

    def take_art_request(self):
        # 받아야 할 앨범 이미지 URL을 한 번만 돌려준다. 없으면 None.
        url = self._art_req
        self._art_req = None
        if url:
            self._art_tried = url
        return url

    def show_art(self, url, data):
        # 받은 JPEG bytes를 art 칸에 그리고 캐시한다. 성공하면 (w, h).
        # 그사이 화면이 다른 곡·상태로 바뀌었으면 그리지 않고 None.
        # 실패(JPEG 아님, progressive, 디코드 예외)는 회색 칸으로 되돌리고 짧은 문구로 예외를 낸다.
        if not url or url != self._art_url:
            return None
        info = jpeg_sof(data)
        if info is None:
            raise Exception("JPEG 아님")
        marker, w, h = info
        if marker == 0xC2:
            raise Exception("progressive JPEG")
        if marker != 0xC0 or w <= 0 or h <= 0:
            raise Exception("지원 안 하는 JPEG SOF 0x%02X" % marker)
        lcd = self._lcd
        lcd.startWrite()
        try:
            self._draw_art(data, w, h)
        finally:
            lcd.endWrite()
        self._art_cache_url = url
        self._art_data = data
        self._art_size = (w, h)
        return (w, h)

    # ---- 내부 ----

    def _set_base(self, np, state):
        # 받은 시점이 기준이다(on_fetch/on_change는 fetch()가 끝난 직후 불린다)
        self._base_tick = self._ticks_ms()
        self._base_prog = np.get("progress_ms") or 0
        self._dur = np.get("duration_ms") or 0
        self._pstate = state
        self._interp = state == "playing" and self._dur > 0

    def _interp_prog(self):
        el = self._ticks_diff(self._ticks_ms(), self._base_tick)
        prog = self._base_prog + max(0, el)
        if prog >= self._dur:
            prog = self._dur        # 끝을 넘으면 멈춘다. 다음 곡은 조회가 알려 준다
            self._interp = False
        return prog

    def _show_progress(self, prog):
        # 표시하는 초가 바뀔 때만 그린다
        if (self._pstate, int(prog // 1000), self._dur) == self._last_prog:
            return False
        lcd = self._lcd
        lcd.startWrite()
        try:
            self._draw_progress(prog)
        finally:
            lcd.endWrite()
        self.progress_draws += 1
        return True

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
        self._idle = False
        self._offset = 0.0
        self._last_prog = None
        self._interp = False
        self._art_url = ""
        self._art_req = None
        lcd.startWrite()
        try:
            lcd.clear(BG)
            if state == "error" and np.get("error") == AUTH_EXPIRED_ERROR:
                self._text_in_box("title", MSG_REAUTH, WARN, TITLE_SIZE)
                self._text_in_box("artist", MSG_REAUTH_HOW, FG, BODY_SIZE)
                self._text_in_box("album", MSG_REAUTH_NEXT, SUB, BODY_SIZE)
            elif state == "error":
                self._text_in_box("title", "오류", FG, TITLE_SIZE)
                self._text_in_box("artist", str(np.get("error") or "알 수 없는 오류"), SUB, BODY_SIZE)
            elif state == "idle" or not np.get("track_id"):
                self._draw_idle(np)
            else:
                self._draw_track(np, state)
        finally:
            lcd.endWrite()

    def _draw_track(self, np, state):
        lcd = self._lcd
        self._draw_track_art(np.get("art_url") or "")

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
        self._set_base(np, state)
        self._draw_progress(self._base_prog)

    def _draw_progress(self, prog):
        lcd = self._lcd
        state = self._pstate
        px, py, pw, ph = self._box("progress_bar")
        dur = self._dur
        fill = int(pw * prog / dur) if dur > 0 else 0
        fill = max(0, min(pw, fill))
        lcd.fillRect(px, py, pw, ph, DIM)
        if fill > 0:
            lcd.fillRect(px, py, fill, ph, ACCENT)

        t = _fmt_time(prog) + " / " + _fmt_time(dur)
        if state == "paused":
            t = MSG_PAUSED + "  " + t
        self._text_in_box("time", t, SUB, BODY_SIZE, fit=False)
        self._last_prog = (state, int(prog // 1000), dur)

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


    def _draw_track_art(self, url):
        # 새 곡의 화면: 회색 칸을 먼저 칠해 이전 곡 이미지가 남지 않게 한다.
        lcd = self._lcd
        ax, ay, aw, ah = self._box("art")
        lcd.fillRect(ax, ay, aw, ah, ART_BG)
        self._art_url = url
        if not url:
            return
        if url == self._art_cache_url and self._art_data is not None:
            try:
                self._draw_art(self._art_data, self._art_size[0], self._art_size[1])
            except Exception:
                self._drop_art()   # 캐시로 못 그리면 버린다(회색 칸 유지)
            return
        if url != self._art_cache_url:
            self._drop_art()       # 다른 이미지: 메모리에서 버린다
        if url != self._art_tried:
            self._art_req = url

    # ---- 대기 화면 ----

    def _draw_idle(self, np):
        # startWrite 안에서 부른다(_draw_np)
        lay = self._layout
        if "idle_disc" not in lay:
            self._text_in_box("title", MSG_IDLE, SUB, TITLE_SIZE)   # 배치가 없으면 예전처럼
            return
        self._idle = True
        self._idle_ms = 0
        self._dot_phase = -1
        self._last_check = None
        self._disc = None
        if not self._disc_off:
            try:
                self._draw_disc()
            except Exception as e:
                self._deco_fail("disc", e)
        self._text_in_box("idle_title", MSG_IDLE, FG, TITLE_SIZE)
        self._text_in_box("idle_sub", MSG_IDLE_SUB, SUB, BODY_SIZE)
        if not self._dots_off:
            try:
                self._draw_dots(0)
            except Exception as e:
                self._deco_fail("dots", e)
        self._draw_last_check(np, write=False)

    def _deco_fail(self, what, e):
        # 장식 그리기 실패: 끄고(다시 시도하지 않는다) 반쯤 그려진 자리를 바탕색으로 덮는다.
        # 글자 대기 화면은 그대로 둔다. 로그는 처음 한 번만.
        if what == "disc":
            self._disc = None
            self._disc_off = True
            box = self._disc_box()
        else:
            self._dots_off = True
            box = self._dots_box()
        try:
            self._lcd.fillRect(box[0], box[1], box[2], box[3], BG)
        except Exception:
            pass
        if self._log is not None and not self._deco_logged:
            self._deco_logged = True
            try:
                self._log("[renderer] 대기 화면 " + what + " 끔: " +
                          type(e).__name__ + " " + str(e)[:48])
            except Exception:
                pass

    def _disc_box(self):
        d = self._layout["idle_disc"]
        s = min(self._sx, self._sy)
        cx, cy, r = int(d["x"] * self._sx), int(d["y"] * self._sy), int(d["r"] * s)
        return (max(0, cx - r - 1), max(0, cy - r - 1), 2 * r + 3, 2 * r + 3)

    def _dots_box(self):
        d = self._layout["idle_dots"]
        s = min(self._sx, self._sy)
        r = max(2, int(d["r"] * s)) + 1
        x0 = int(d["x"] * self._sx) - r
        x1 = int((d["x"] + 2 * d["gap"]) * self._sx) + r
        y = int(d["y"] * self._sy)
        return (max(0, x0), max(0, y - r), x1 - x0 + 1, 2 * r + 1)

    def _draw_disc(self):
        lcd = self._lcd
        self._disc = None
        if getattr(lcd, "fillCircle", None) is None:
            return
        d = self._layout["idle_disc"]
        s = min(self._sx, self._sy)
        cx, cy, r = int(d["x"] * self._sx), int(d["y"] * self._sy), int(d["r"] * s)
        label = int(r * 0.36)
        lcd.fillCircle(cx, cy, r, DISC)
        # 홈: 바깥에서 안쪽으로. 줄무늬는 홈 사이 띠에만 그려 홈 선을 지우지 않는다
        step = max(4, int(r * 0.08))
        grooves = []
        g = r - max(4, int(r * 0.05))
        while g > label + step // 2:
            grooves.append(g)
            if getattr(lcd, "drawCircle", None) is not None:
                lcd.drawCircle(cx, cy, g, GROOVE)
            g -= step
        bands = []
        for i in sorted(set((1, len(grooves) - 3))):
            if 0 <= i < len(grooves) - 1:
                bands.append((grooves[i + 1] + 2, grooves[i] - 2))
        lcd.fillCircle(cx, cy, label, ACCENT)
        self._disc = (cx, cy, r, bands, label)
        self._angle = self._spin
        if getattr(lcd, "fillArc", None) is not None:
            self._draw_marks(self._angle, None)
        lcd.fillCircle(cx, cy, max(3, int(r * 0.04)), BG)   # 가운데 구멍

    def _arc(self, cx, cy, r0, r1, a0, a1, color):
        # a0에서 a1까지(a0 <= a1, 한 바퀴 안). 360을 넘으면 둘로 나눈다.
        # M5.Lcd는 정수만 받는다: 각도는 여기서 _deg로 반올림한다. 경계 값이 같으면
        # 반올림 결과도 같으므로 지우는 원호와 칠하는 원호 사이에 틈이 생기지 않는다.
        a0 = _deg(a0)
        a1 = _deg(a1)
        span = a1 - a0
        if span <= 0:
            return
        if span > 360:
            span = 360
        a0 = a0 % 360
        a1 = a0 + span
        cx, cy, r0, r1 = int(cx), int(cy), int(r0), int(r1)
        lcd = self._lcd
        if a1 <= 360:
            lcd.fillArc(cx, cy, r0, r1, a0, a1, color)
        else:
            lcd.fillArc(cx, cy, r0, r1, a0, 360, color)
            lcd.fillArc(cx, cy, r0, r1, 0, a1 - 360, color)

    def _draw_marks(self, new, old):
        # old=None이면 새로 그리고, 아니면 old에서 new로 옮긴다: 뒤쪽은 지우고 앞쪽만 칠한다.
        # 각도(float)를 먼저 정수 도로 맞춰 둔다. 이번에 칠한 앞 경계(new)와 다음에 지울
        # 뒤 경계(old)가 같은 정수가 되어 자국이나 틈이 남지 않는다.
        new = _deg(new)
        if old is not None:
            old = _deg(old)
        cx, cy, r, bands, label = self._disc
        marks = []
        for i, (r0, r1) in enumerate(bands):
            marks.append((r0, r1, i * 180, SHEEN_SPAN, DISC, SHEEN))
        hole = max(3, int(r * 0.04))
        marks.append((hole + 3, label - 4, 90, WEDGE_SPAN, ACCENT, WEDGE))
        for r0, r1, base, span, bg, fg in marks:
            s1 = base + new
            if old is None or new - old >= span:
                if old is not None:
                    self._arc(cx, cy, r0, r1, base + old, base + old + span, bg)
                self._arc(cx, cy, r0, r1, s1, s1 + span, fg)
            else:
                s0 = base + old
                self._arc(cx, cy, r0, r1, s0, s1, bg)
                self._arc(cx, cy, r0, r1, s0 + span, s1 + span, fg)

    def _draw_dots(self, phase):
        lcd = self._lcd
        if getattr(lcd, "fillCircle", None) is None:
            return
        d = self._layout["idle_dots"]
        s = min(self._sx, self._sy)
        for i in range(3):
            x = int((d["x"] + i * d["gap"]) * self._sx)
            lcd.fillCircle(x, int(d["y"] * self._sy), max(2, int(d["r"] * s)),
                           ACCENT if i == phase else DIM)
        self._dot_phase = phase

    def _tick_idle(self, ms):
        lcd = self._lcd
        self._idle_ms += ms
        self._spin = (self._spin + SPIN_DEG_PER_SEC * ms / 1000) % 360
        phase = (self._idle_ms // DOT_MS) % 3
        turn = (self._spin - self._angle) % 360
        spin = self._disc is not None and getattr(lcd, "fillArc", None) is not None and turn >= SPIN_MIN_STEP
        dots = not self._dots_off and phase != self._dot_phase
        if not spin and not dots:
            return False
        lcd.startWrite()
        try:
            if spin:
                new = self._angle + turn
                try:
                    self._draw_marks(new, self._angle)
                    # 다음 old가 이번 new와 같은 값(360 아래로만 옮김)이어야 경계가 맞는다
                    self._angle = new % 360
                except Exception as e:
                    self._deco_fail("disc", e)
            if dots:
                try:
                    self._draw_dots(phase)
                except Exception as e:
                    self._deco_fail("dots", e)
        finally:
            lcd.endWrite()
        self.idle_draws += 1
        return True

    def _draw_last_check(self, np, write=True):
        # 조회할 때마다 시각만 바뀐다. 분이 바뀌었을 때만 다시 그린다
        t = np.get("fetched_at")
        if not t or "idle_time" not in self._layout:
            return False
        try:
            lt = time.localtime(int(t))
            text = MSG_LAST_CHECK + "%02d:%02d" % (lt[3], lt[4])
        except Exception:
            return False
        if text == self._last_check:
            return False
        if write:
            self._lcd.startWrite()
        try:
            self._text_in_box("idle_time", text, DIM, BODY_SIZE, fit=False)
        finally:
            if write:
                self._lcd.endWrite()
        self._last_check = text
        return True

    def _drop_art(self):
        self._art_cache_url = None
        self._art_data = None
        self._art_size = None

    def _draw_art(self, data, w, h):
        # 칸에 맞게 비율을 유지해 줄이거나 키우고, 가운데에 둔다. startWrite 안에서 부른다.
        lcd = self._lcd
        ax, ay, aw, ah = self._box("art")
        scale = min(aw / w, ah / h)
        dx = ax + (aw - int(w * scale)) // 2
        dy = ay + (ah - int(h * scale)) // 2
        try:
            lcd.drawJpg(data, dx, dy, aw, ah, 0, 0, scale, scale)
        except Exception:
            lcd.fillRect(ax, ay, aw, ah, ART_BG)   # 반쯤 그려졌을 수 있다
            raise


def jpeg_sof(b):
    # JPEG의 SOF 마커를 찾아 (marker, w, h). JPEG가 아니거나 못 찾으면 None.
    # 0xC0 = baseline, 0xC2 = progressive. 디코더를 부르기 전에 거르는 데 쓴다.
    try:
        n = len(b)
        if n < 4 or b[0] != 0xFF or b[1] != 0xD8:
            return None
        i = 2
        while i + 9 < n:
            if b[i] != 0xFF:
                i += 1
                continue
            m = b[i + 1]
            if m == 0xFF:
                i += 1
                continue
            if m == 0x01 or 0xD0 <= m <= 0xD8:
                i += 2
                continue
            if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                h = (b[i + 5] << 8) | b[i + 6]
                w = (b[i + 7] << 8) | b[i + 8]
                return m, w, h
            if m == 0xD9 or m == 0xDA:
                return None    # SOF 전에 이미지 끝/스캔 시작
            i += 2 + ((b[i + 2] << 8) | b[i + 3])
    except Exception:
        return None
    return None


def _korean_font(lcd):
    fonts = getattr(lcd, "FONTS", None)
    if fonts is None:
        return None
    f = getattr(fonts, "AlibabaSansKR24", None)
    if f is None:
        f = getattr(fonts, "EFontKR24", None)
    return f

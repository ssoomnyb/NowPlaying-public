# Tab5 화면 미리보기 (PC 전용, CPython + tkinter). 기기에 올리지 않는다(deploy_tab5.ps1 대상 아님).
#
# tkinter Canvas로 M5.Lcd를 흉내 내는 TkLcd를 만들어 targets.tab5.renderer.Renderer에 넣고,
# 실제 렌더러 코드를 그대로 돌린다. 앱과 같이 33ms마다 tick(33), 10초마다 update(조회 결과).
#
# 실행 (PowerShell, 프로젝트 루트에서):
#   .venv\Scripts\activate
#   python tools\preview_tab5.py                    # 대기 화면, 640x360 창
#   python tools\preview_tab5.py --state playing    # 긴 한글 제목 스크롤
#   python tools\preview_tab5.py --state error --scale 1
#
# 기기와 다른 점
#  - 글자는 PC의 "Malgun Gothic"(픽셀 24 x textSize)이라 기기의 AlibabaSansKR24와 폭·높이가 조금 다르다.
#  - setTextColor의 배경색은 칠하지 않는다(렌더러가 글자 전에 fillRect로 칸을 지운다).
#  - drawJpg는 없다. 앨범 이미지는 받지 않으니 회색 칸으로 보인다.
#  - 좌표는 기기와 같은 1280x720으로 받고, 그릴 때만 --scale배 한다.
#
# 캔버스 항목이 쌓이지 않게:
#  - clear는 전부 지운다.
#  - fillRect, fillCircle은 새 도형이 완전히 덮는 오래된 항목을 지운다.
#  - fillArc는 같은 원(중심, 안·밖 반지름)의 원호를 각도 구간으로 기억해 두고,
#    새 원호가 덮는 구간을 오래된 원호에서 잘라 낸다. 붙어 있는 같은 색 원호는 하나로 합친다.
import argparse
import math
import os
import sys
import time
import tkinter
import tkinter.font

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.layout import LAYOUT  # noqa: E402
from core.model import make  # noqa: E402
from targets.tab5.renderer import Renderer  # noqa: E402

FONT_FAMILY = "Malgun Gothic"
FONT_PX = 24          # AlibabaSansKR24 기준
FRAME_MS = 33         # targets/tab5/app.py와 같은 간격
FETCH_SEC = 10
DEVICE_W, DEVICE_H = 1280, 720
TOL = 1.5             # 덮였는지 볼 때 허용 오차(창 픽셀)
EPS = 1e-6
ARC_STEP_DEG = 2.0


def _ints(*vals):
    # 기기 M5.Lcd처럼 좌표·크기·각도는 정수만 받는다(bool도 안 된다). tests/fake_lcd.py와 같은 검사
    for v in vals:
        if isinstance(v, bool) or not isinstance(v, int):
            if isinstance(v, float):
                raise TypeError("can't convert float to int")
            raise TypeError("can't convert %s to int" % type(v).__name__)


def hex_color(c):
    if c is None or c < 0:
        c = 0xFFFFFF
    return "#%06X" % (int(c) & 0xFFFFFF)


class _Fonts:
    AlibabaSansKR24 = "AlibabaSansKR24"


class _Surface:
    """tk.Canvas 하나에 M5GFX처럼 그린다. 좌표는 기기 픽셀, 그릴 때 scale배."""

    def __init__(self, canvas, w, h, scale, fonts):
        self._c = canvas
        self._w = w
        self._h = h
        self._s = scale
        self._fonts = fonts     # px -> tkinter.font.Font (TkLcd와 캔버스가 같이 쓴다)
        self._fg = 0xFFFFFF
        self._size = 1
        self._meta = {}         # item -> ("rect", x0, y0, x1, y1) | ("circle", cx, cy, r) | ("arc", key) | ("text",)
        self._bands = {}        # (cx, cy, r0, r1) -> [[a0, a1, color, item], ...]

    # ---- 크기, 글자 ----

    def width(self):
        return self._w

    def height(self):
        return self._h

    def setFont(self, font):
        pass    # 글꼴은 하나(FONT_FAMILY)만 쓴다

    def setTextSize(self, size):
        self._size = size

    def setTextColor(self, fg, bg=0x000000):
        self._fg = fg

    def _font(self, px):
        px = max(1, int(round(px)))
        f = self._fonts.get(px)
        if f is None:
            f = tkinter.font.Font(family=FONT_FAMILY, size=-px)
            self._fonts[px] = f
        return f

    def textWidth(self, text, font=None):
        return int(self._font(FONT_PX * self._size).measure(str(text)))

    def fontHeight(self, font=None):
        return int(self._font(FONT_PX * self._size).metrics("linespace"))

    def drawString(self, text, x, y, font=None):
        if not isinstance(text, str):
            raise TypeError("drawString needs str")
        _ints(x, y)
        s = self._s
        item = self._c.create_text(x * s, y * s, text=text, anchor="nw",
                                   fill=hex_color(self._fg),
                                   font=self._font(FONT_PX * self._size * s))
        self._meta[item] = ("text",)

    # ---- 도형 ----

    def fillRect(self, x, y, w, h, color=-1):
        _ints(x, y, w, h)
        if w <= 0 or h <= 0:
            return
        s = self._s
        x0, y0, x1, y1 = x * s, y * s, (x + w) * s, (y + h) * s
        item = self._c.create_rectangle(x0, y0, x1, y1, fill=hex_color(color), width=0)
        self._meta[item] = ("rect", x0, y0, x1, y1)
        if x <= 0 and y <= 0 and x + w >= self._w and y + h >= self._h:
            # 표면 전체를 덮었다: 화면 밖으로 완전히 나간 항목(스크롤 글자)까지 모두 지운다
            for it in self._c.find_all():
                if it != item and it in self._meta:
                    self._delete(it)
            return
        self._drop_covered(item, (x0, y0, x1, y1),
                           lambda px, py: x0 - TOL <= px <= x1 + TOL and y0 - TOL <= py <= y1 + TOL)

    def fillCircle(self, x, y, r, color=-1):
        _ints(x, y, r)
        s = self._s
        cx, cy, rr = (x + 0.5) * s, (y + 0.5) * s, (r + 0.5) * s
        item = self._c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, fill=hex_color(color), width=0)
        self._meta[item] = ("circle", cx, cy, rr)
        lim = (rr + TOL) ** 2
        self._drop_covered(item, (cx - rr, cy - rr, cx + rr, cy + rr),
                           lambda px, py: (px - cx) ** 2 + (py - cy) ** 2 <= lim,
                           circle=(cx, cy, rr))

    def drawCircle(self, x, y, r, color=-1):
        _ints(x, y, r)
        s = self._s
        cx, cy, rr = (x + 0.5) * s, (y + 0.5) * s, r * s
        item = self._c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                                   outline=hex_color(color), width=max(1.0, s))
        self._meta[item] = ("circle", cx, cy, rr)

    def fillArc(self, x, y, r0, r1, angle0, angle1, color=-1):
        # M5GFX: 3시 방향 0도, 시계 방향. r0 안쪽, r1 바깥 반지름
        _ints(x, y, r0, r1, angle0, angle1)
        if not (0 <= angle0 <= angle1 <= 360):
            raise ValueError("arc angles %r %r" % (angle0, angle1))
        if angle1 - angle0 <= EPS:
            return
        key = (x, y, min(r0, r1), max(r0, r1))
        band = self._bands.setdefault(key, [])
        kept = []
        for e in band:
            e0, e1, col, old = e
            parts = _subtract(e0, e1, angle0, angle1)
            if len(parts) == 1 and parts[0] == (e0, e1):
                kept.append(e)
                continue
            # 덮인 구간을 잘라 낸 나머지를 같은 쌓임 순서 자리에 다시 그린다
            for p0, p1 in parts:
                it = self._arc_item(key, p0, p1, col)
                self._c.tag_raise(it, old)
                kept.append([p0, p1, col, it])
            self._c.delete(old)
            self._meta.pop(old, None)
        # 붙어 있는 같은 색 원호는 합친다
        a0, a1 = angle0, angle1
        merged = True
        while merged:
            merged = False
            for e in kept:
                if e[2] == color and (abs(e[1] - a0) < EPS or abs(e[0] - a1) < EPS
                                      or (e[0] <= a1 and a0 <= e[1])):
                    a0, a1 = min(a0, e[0]), max(a1, e[1])
                    self._c.delete(e[3])
                    self._meta.pop(e[3], None)
                    kept.remove(e)
                    merged = True
                    break
        kept.append([a0, a1, color, self._arc_item(key, a0, a1, color)])
        self._bands[key] = kept

    def _arc_item(self, key, a0, a1, color):
        cx, cy, r0, r1 = key
        s = self._s
        n = max(1, int(math.ceil((a1 - a0) / ARC_STEP_DEG)))
        outer, inner = [], []
        for i in range(n + 1):
            t = math.radians(a0 + (a1 - a0) * i / n)
            c, sn = math.cos(t), math.sin(t)
            outer.append(((cx + 0.5 + r1 * c) * s, (cy + 0.5 + r1 * sn) * s))
            inner.append(((cx + 0.5 + r0 * c) * s, (cy + 0.5 + r0 * sn) * s))
        pts = []
        for px, py in outer + inner[::-1]:
            pts.extend((px, py))
        item = self._c.create_polygon(*pts, fill=hex_color(color), outline="")
        self._meta[item] = ("arc", key)
        return item

    # ---- 항목 정리 ----

    def _drop_covered(self, new, box, inside, circle=None):
        # new가 완전히 덮는 오래된 항목을 지운다(점 몇 개로 판단: 사각형·글자는 네 모서리,
        # 원은 중심 거리, 원호는 꼭짓점)
        c = self._c
        for it in c.find_overlapping(*box):
            if it == new or it not in self._meta:
                continue
            m = self._meta[it]
            if m[0] == "circle" and circle is not None:
                cx, cy, rr = circle
                hit = math.hypot(m[1] - cx, m[2] - cy) + m[3] <= rr + TOL
            elif m[0] == "circle":
                hit = all(inside(px, py) for px, py in _corners((m[1] - m[3], m[2] - m[3],
                                                                 m[1] + m[3], m[2] + m[3])))
            elif m[0] == "arc":
                co = c.coords(it)
                hit = all(inside(co[i], co[i + 1]) for i in range(0, len(co), 2))
            else:
                bb = c.bbox(it)
                hit = bb is not None and all(inside(px, py) for px, py in _corners(self._clip(bb)))
            if hit:
                self._delete(it)

    def _clip(self, bb):
        # 화면(캔버스) 밖은 보이지 않으니 덮였는지 볼 때 빼고 본다(스크롤 글자는 양옆으로 삐져나간다)
        W, H = self._w * self._s, self._h * self._s
        x0, y0, x1, y1 = bb
        return (min(max(x0, 0), W), min(max(y0, 0), H), min(max(x1, 0), W), min(max(y1, 0), H))

    def _delete(self, it):
        m = self._meta.pop(it, None)
        self._c.delete(it)
        if m is not None and m[0] == "arc":
            band = self._bands.get(m[1])
            if band:
                self._bands[m[1]] = [e for e in band if e[3] != it]

    def _clear_items(self, color):
        self._c.delete("all")
        self._c.configure(bg=hex_color(color))
        self._meta = {}
        self._bands = {}

    def item_count(self):
        return len(self._c.find_all())


def _corners(bb):
    x0, y0, x1, y1 = bb
    return ((x0, y0), (x1, y0), (x0, y1), (x1, y1))


def _subtract(e0, e1, a0, a1):
    # [e0, e1]에서 [a0, a1]을 뺀 구간들
    if a1 <= e0 + EPS or a0 >= e1 - EPS:
        return [(e0, e1)]
    out = []
    if a0 > e0 + EPS:
        out.append((e0, a0))
    if a1 < e1 - EPS:
        out.append((a1, e1))
    return out


class TkCanvas(_Surface):
    """lcd.newCanvas. 따로 만든 작은 tk.Canvas를 push(x, y) 자리에 창으로 붙인다(밖은 잘린다)."""

    def __init__(self, lcd, w, h):
        s = lcd._s
        widget = tkinter.Canvas(lcd._c, width=int(round(w * s)), height=int(round(h * s)),
                                bg="#000000", highlightthickness=0, bd=0)
        _Surface.__init__(self, widget, w, h, s, lcd._fonts)
        self._lcd = lcd
        self._win = None

    def push(self, x, y):
        _ints(x, y)
        lc = self._lcd._c
        s = self._s
        if self._win is None:
            self._win = lc.create_window(x * s, y * s, window=self._c, anchor="nw")
        else:
            lc.coords(self._win, x * s, y * s)
            lc.itemconfigure(self._win, state="normal")
        self._pos = (x, y)

    def hide(self):
        if self._win is not None:
            self._lcd._c.itemconfigure(self._win, state="hidden")


class TkLcd(_Surface):
    """M5.Lcd 흉내. 좌표는 기기(1280x720) 기준."""

    FONTS = _Fonts

    def __init__(self, root, scale=0.5, w=DEVICE_W, h=DEVICE_H):
        canvas = tkinter.Canvas(root, width=int(round(w * scale)), height=int(round(h * scale)),
                                bg="#000000", highlightthickness=0, bd=0)
        canvas.pack()
        _Surface.__init__(self, canvas, w, h, scale, {})
        self._sprites = []

    def setRotation(self, r):
        self._w, self._h = max(self._w, self._h), min(self._w, self._h)

    def clear(self, color=0x000000):
        for sp in self._sprites:
            sp._win = None   # delete("all")가 창 항목도 지운다. 다음 push에서 다시 붙인다
        self._clear_items(color)

    def fillScreen(self, color=0x000000):
        self.clear(color)

    def fillRect(self, x, y, w, h, color=-1):
        _Surface.fillRect(self, x, y, w, h, color)
        # 기기에서는 push한 캔버스 위에 덮어 그려진다. 완전히 덮이면 숨긴다
        for sp in self._sprites:
            if sp._win is not None and getattr(sp, "_pos", None) is not None:
                px, py = sp._pos
                if x <= px and y <= py and px + sp._w <= x + w and py + sp._h <= y + h:
                    sp.hide()

    def startWrite(self):
        pass

    def endWrite(self):
        pass

    def newCanvas(self, w, h, bpp=-1, psram=False):
        _ints(w, h)
        sp = TkCanvas(self, w, h)
        self._sprites.append(sp)
        return sp

    def item_count(self):
        return _Surface.item_count(self) + sum(sp.item_count() for sp in self._sprites)


# ---- 미리보기 화면 ----

LONG_TITLE = "아주 긴 한글 제목이 화면을 넘어가면 옆으로 천천히 흘러가는지 보는 노래"
TRACK_MS = 215000


def _np(state, progress_ms=0):
    now = time.time()
    if state == "playing":
        return make("fake", "playing", track_id="preview-1", title=LONG_TITLE,
                    artist="미리보기 아티스트", album="미리보기 앨범",
                    progress_ms=progress_ms, duration_ms=TRACK_MS, fetched_at=now)
    if state == "error":
        return make("fake", "error", fetched_at=now, error="네트워크 오류: 응답 없음")
    return make("fake", "idle", fetched_at=now)


def main(argv=None):
    p = argparse.ArgumentParser(prog="preview_tab5", description="Tab5 화면을 PC 창으로 미리보기")
    p.add_argument("--scale", type=float, default=0.5, help="창 배율 (0.5 = 640x360)")
    p.add_argument("--state", choices=("idle", "playing", "error"), default="idle")
    args = p.parse_args(argv)
    if args.scale <= 0:
        p.error("--scale은 0보다 커야 합니다")

    root = tkinter.Tk()
    root.resizable(False, False)
    lcd = TkLcd(root, scale=args.scale)
    r = Renderer(lcd=lcd, log=print)   # 장식 그리기가 실패하면 콘솔에 한 줄
    r.begin(LAYOUT)

    start = time.monotonic()
    r.render(_np(args.state))
    last_fetch = time.monotonic()

    def title():
        root.title("Tab5 미리보기 - %s - 항목 %d" % (args.state, lcd.item_count()))

    def frame():
        nonlocal last_fetch
        r.tick(FRAME_MS)
        now = time.monotonic()
        if now - last_fetch >= FETCH_SEC:
            last_fetch = now
            prog = int((now - start) * 1000) % TRACK_MS
            r.update(_np(args.state, prog))   # 같은 곡·상태: 기준값과 "마지막 확인"만 바뀐다
        root.after(FRAME_MS, frame)

    def every_sec():
        title()
        root.after(1000, every_sec)

    title()
    root.after(FRAME_MS, frame)
    root.after(1000, every_sec)
    root.mainloop()


if __name__ == "__main__":
    main()

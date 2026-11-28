"""M5.Lcd를 흉내 내는 가짜 객체. 호출만 기록한다.

UiFlow2 문서에 있는 camelCase 메서드만 정의한다. 없는 이름(snake_case 등)은
실제 기기처럼 AttributeError가 난다.
"""


class _Fonts:
    AlibabaSansKR24 = "AlibabaSansKR24"
    EFontKR24 = "EFontKR24"
    DejaVu18 = "DejaVu18"
    Montserrat18 = "Montserrat18"


def _ints(*vals):
    # 기기 M5.Lcd처럼 좌표·크기·각도는 정수만 받는다(bool도 안 된다)
    for v in vals:
        if isinstance(v, bool) or not isinstance(v, int):
            if isinstance(v, float):
                raise TypeError("can't convert float to int")
            raise TypeError("can't convert %s to int" % type(v).__name__)


def _char_w(ch):
    return 12 if ord(ch) < 128 else 24


class _Recorder:
    def __init__(self, w, h):
        self._w = w
        self._h = h
        self.calls = []
        self.font = None
        self.text_size = 1

    def _rec(self, name, *args):
        self.calls.append((name,) + args)

    def names(self):
        return [c[0] for c in self.calls]

    def strings(self):
        return [c[1] for c in self.calls if c[0] == "drawString"]

    def reset(self):
        self.calls = []

    def width(self):
        return self._w

    def height(self):
        return self._h

    def fillRect(self, x, y, w, h, color=-1):
        _ints(x, y, w, h)
        self._rec("fillRect", x, y, w, h, color)

    def fillScreen(self, color=-1):
        self._rec("fillScreen", color)

    def setFont(self, font):
        self.font = font
        self._rec("setFont", font)

    def setTextColor(self, fg, bg=0x000000):
        self._rec("setTextColor", fg, bg)

    def setTextSize(self, size):
        self.text_size = size

    def setCursor(self, x, y):
        self._rec("setCursor", x, y)

    def print(self, text, color=-1):
        self._rec("print", text, color)

    def drawString(self, text, x, y, font=None):
        if not isinstance(text, str):
            raise TypeError("drawString needs str")
        _ints(x, y)
        self._rec("drawString", text, x, y)

    def textWidth(self, text, font=None):
        return int(sum(_char_w(c) for c in text) * self.text_size)

    def fontHeight(self, font=None):
        return int(24 * self.text_size)

    def fillCircle(self, x, y, r, color=-1):
        _ints(x, y, r)
        self._rec("fillCircle", x, y, r, color)

    def drawCircle(self, x, y, r, color=-1):
        _ints(x, y, r)
        self._rec("drawCircle", x, y, r, color)

    def fillArc(self, x, y, r0, r1, angle0, angle1, color=-1):
        _ints(x, y, r0, r1, angle0, angle1)
        if not (0 <= angle0 <= angle1 <= 360):
            raise ValueError("arc angles %r %r" % (angle0, angle1))
        self._rec("fillArc", x, y, r0, r1, angle0, angle1, color)


class FakeCanvas(_Recorder):
    def push(self, x, y):
        _ints(x, y)
        self._rec("push", x, y)


class FakeLcd(_Recorder):
    FONTS = _Fonts

    def __init__(self, w=1280, h=720, canvas_ok=True):
        super().__init__(w, h)
        self.canvas_ok = canvas_ok
        self.canvases = []
        self.jpg_error = None   # 예외 객체를 넣으면 drawJpg가 그 예외를 낸다

    def drawJpg(self, img, x=0, y=0, maxW=0, maxH=0, offX=0, offY=0, scaleX=1.0, scaleY=0.0):
        # 기기처럼 bytes를 받고 None을 돌려준다. 기록에는 bytes 대신 길이를 남긴다.
        if self.jpg_error is not None:
            raise self.jpg_error
        self._rec("drawJpg", len(img), x, y, maxW, maxH, offX, offY, scaleX, scaleY)
        return None

    def jpgs(self):
        return [c for c in self.calls if c[0] == "drawJpg"]

    def setRotation(self, r):
        self._w, self._h = max(self._w, self._h), min(self._w, self._h)
        self._rec("setRotation", r)

    def clear(self, color=-1):
        self._rec("clear", color)

    def startWrite(self):
        self._rec("startWrite")

    def endWrite(self):
        self._rec("endWrite")

    def newCanvas(self, w, h, bpp=-1, psram=False):
        _ints(w, h)
        if not self.canvas_ok:
            raise MemoryError("no psram")
        c = FakeCanvas(w, h)
        self.canvases.append(c)
        self._rec("newCanvas", w, h, bpp, psram)
        return c

# TTF/OTF에서 Tab5(M5GFX)용 .vlw 글꼴을 만든다 (PC 전용, Pillow 필요).
#
# 사용 (PowerShell, 프로젝트 루트에서):
#   .venv\Scripts\activate
#   python tools\make_vlw.py C:\Windows\Fonts\NotoSansKR-VF.ttf             # Windows 기본 포함(가변, Medium으로)
#   python tools\make_vlw.py C:\fonts\NotoSansKR-Medium.ttf                 # 48px -> build\kr48.vlw
#   python tools\make_vlw.py C:\fonts\Pretendard-Medium.otf --size 48 --out build\kr48.vlw
#   python tools\make_vlw.py <글꼴> --extra "똠햏"                             # 글자 더 넣기
#
# 글꼴 파일은 저장소에 넣지 않는다(.gitignore: build/, *.vlw, *.ttf, *.otf). OFL 1.1 글꼴을 받아 경로로 넘긴다.
#   - Noto Sans KR: https://fonts.google.com/noto/specimen/Noto+Sans+KR
#       "Get font" -> zip 안 static/NotoSansKR-Medium.ttf (가변 글꼴 NotoSansKR[wght].ttf 말고 static을 쓴다)
#   - Pretendard: https://github.com/orioncactus/pretendard/releases
#       zip 안 public/static/Pretendard-Medium.otf
#
# 글자 집합: ASCII 출력 가능 문자(0x20~0x7E) + KS X 1001 완성형 한글 2,350자(EUC-KR 0xB0A1~0xC8FE)
#           + 자주 쓰는 기호(SYMBOLS). 글꼴에 없는 글자(.notdef로 그려지는 것)는 빼고 개수를 알려 준다.
#
# VLW 형식 (Processing "smooth font", 모든 정수는 big-endian int32)
#   헤더 6개:  glyph 수, 버전(11), 크기(px), 0, ascent, descent
#   글자마다 7개(코드 포인트 오름차순):
#              unicode, height, width, xAdvance, dY(기준선에서 비트맵 위쪽까지), dX(커서에서 비트맵 왼쪽까지), 0
#   그다음 글자 순서대로 비트맵: width*height 바이트, 8비트 알파(0~255), 행 우선
# 출처(이 형식으로 맞춘 근거):
#   - LovyanGFX src/lgfx/v1/lgfx_fonts.cpp, VLWfont::loadFont / getUnicodeIndex
#     https://github.com/lovyan03/LovyanGFX/blob/master/src/lgfx/v1/lgfx_fonts.cpp
#     (헤더 24바이트, 글자당 28바이트, unicode는 16비트로 읽고 std::lower_bound로 찾으므로 오름차순이어야 한다.
#      width·xAdvance는 uint8, dX는 int8, dY는 int16으로 자른다. 비트맵 위치 = 24 + 28*glyph 수부터 차례로)
#   - Processing core/src/processing/core/PFont.java, PFont.save / Glyph.writeHeader
#     https://github.com/processing/processing4/blob/main/core/src/processing/core/PFont.java
#   - Bodmer/TFT_eSPI Tools/Create_Smooth_Font (같은 형식을 만드는 Processing 스케치)
import argparse
import os
import struct
import sys

VLW_VERSION = 11
SYMBOLS = "·…‘’“”–—•※♪♬★☆♡♥→←↑↓×÷°～「」『』【】《》〈〉、。・"


def charset(extra=""):
    chars = [chr(c) for c in range(0x20, 0x7F)]
    for lead in range(0xB0, 0xC9):          # KS X 1001 한글 25행 x 94자 = 2,350자
        for trail in range(0xA1, 0xFF):
            chars.append(bytes((lead, trail)).decode("euc-kr"))
    chars.extend(SYMBOLS)
    chars.extend(extra)
    # BMP(0~0xFFFF)만, 중복 없이 코드 포인트 순
    return sorted(set(c for c in chars if ord(c) <= 0xFFFF), key=ord)


def _glyph(font, ch):
    # (width, height, xAdvance, dY, dX, 비트맵 bytes)
    from PIL import Image, ImageDraw
    adv = int(round(font.getlength(ch)))
    l, t, r, b = font.getbbox(ch, anchor="ls")   # 기준선 왼쪽 끝이 (0, 0), 위쪽이 음수
    w, h = r - l, b - t
    if w <= 0 or h <= 0:
        return 0, 0, adv, 0, 0, b""
    img = Image.new("L", (w, h), 0)
    ImageDraw.Draw(img).text((-l, -t), ch, font=font, fill=255, anchor="ls")
    ink = img.getbbox()                          # 실제로 칠해진 부분만 남긴다
    if ink is None:
        return 0, 0, adv, 0, 0, b""
    x0, y0, x1, y1 = ink
    img = img.crop(ink)
    return x1 - x0, y1 - y0, adv, -(t + y0), l + x0, img.tobytes()


def build_vlw(font, chars, size):
    """font: PIL.ImageFont.FreeTypeFont. 반환: (vlw bytes, 넣은 글자 목록, 뺀 글자 목록)"""
    notdef = _glyph(font, "\uffff")              # 없는 글자는 이 모양(.notdef)으로 그려진다
    glyphs = []
    skipped = []
    for ch in sorted(set(chars), key=ord):
        code = ord(ch)
        if code > 0xFFFF:
            skipped.append(ch)
            continue
        g = _glyph(font, ch)
        if ch != " " and notdef[5] and g == notdef:
            skipped.append(ch)
            continue
        w, h, adv, dy, dx, _bm = g
        if w > 255 or adv > 255 or not (-128 <= dx <= 127) or not (-32768 <= dy <= 32767):
            raise ValueError("글자가 VLW 범위를 넘음 U+%04X (w=%d adv=%d dx=%d dy=%d): --size를 줄이세요"
                             % (code, w, adv, dx, dy))
        glyphs.append((code, g))

    ascent, descent = font.getmetrics()
    out = [struct.pack(">6i", len(glyphs), VLW_VERSION, size, 0, ascent, descent)]
    for code, (w, h, adv, dy, dx, _bm) in glyphs:
        out.append(struct.pack(">7i", code, h, w, adv, dy, dx, 0))
    for _code, g in glyphs:
        out.append(g[5])
    return b"".join(out), [chr(c) for c, _g in glyphs], skipped


def set_weight(font, weight):
    # 가변 글꼴(예: Windows의 NotoSansKR-VF.ttf, 기본값이 Thin)이면 굵기를 고른다.
    # 고정 글꼴이면 아무것도 하지 않고 None. 고른 굵기를 문자열로 돌려준다.
    try:
        axes = font.get_variation_axes()
    except Exception:
        return None     # 가변 글꼴 아님
    names = [n.decode() if isinstance(n, bytes) else n for n in font.get_variation_names()]
    w = str(weight)
    if w.isdigit():
        values = []
        for a in axes:
            n = a.get("name")
            n = n.decode() if isinstance(n, bytes) else n
            values.append(int(w) if n == "Weight" else a.get("default"))
        font.set_variation_by_axes(values)
        return w
    for n in names:
        if n.lower() == w.lower():
            font.set_variation_by_name(n)
            return n
    raise ValueError("굵기 '%s' 없음. 고를 수 있는 것: %s" % (w, ", ".join(names)))


def main(argv=None):
    p = argparse.ArgumentParser(prog="make_vlw", description="TTF/OTF -> M5GFX .vlw")
    p.add_argument("font", help="TTF/OTF 경로 (Noto Sans KR, Pretendard 등)")
    p.add_argument("--size", type=int, default=48, help="픽셀 크기 (기본 48)")
    p.add_argument("--out", default=None, help="출력 경로 (기본 build\\kr<size>.vlw)")
    p.add_argument("--index", type=int, default=0, help="TTC/OTC 안의 글꼴 번호")
    p.add_argument("--extra", default="", help="더 넣을 글자")
    p.add_argument("--weight", default="Medium",
                   help="가변 글꼴의 굵기: 이름(Medium, Bold 등) 또는 숫자(500). 고정 글꼴이면 무시")
    args = p.parse_args(argv)
    if args.size <= 0:
        p.error("--size는 0보다 커야 합니다")

    try:
        from PIL import ImageFont
    except ImportError:
        print("Pillow가 없습니다: pip install -r requirements-dev.txt")
        return 1
    try:
        font = ImageFont.truetype(args.font, args.size, index=args.index)
    except OSError as e:
        print("글꼴을 열 수 없습니다: %s (%s)" % (args.font, e))
        return 1

    try:
        weight = set_weight(font, args.weight)
    except ValueError as e:
        print(str(e))
        return 1

    out = args.out or os.path.join("build", "kr%d.vlw" % args.size)
    data, used, skipped = build_vlw(font, charset(args.extra), args.size)
    d = os.path.dirname(out)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(out, "wb") as f:
        f.write(data)
    print("글꼴: %s (%s)%s" % (os.path.basename(args.font), " ".join(font.getname()),
                               (", 가변 굵기 " + weight) if weight else ""))
    print("크기: %dpx, 글자 수: %d" % (args.size, len(used)))
    if skipped:
        print("글꼴에 없어 뺀 글자 %d개: %s" % (len(skipped), "".join(skipped[:40])))
    print("출력: %s (%d bytes, %.1f KB)" % (out, len(data), len(data) / 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())

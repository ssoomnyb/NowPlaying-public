"""tools/make_vlw.py: 만든 VLW를 LovyanGFX VLWfont::loadFont와 같은 방식으로 다시 읽어 확인한다.
글꼴은 Pillow 기본 글꼴(load_default, FreeType)이라 네트워크·외부 파일이 필요 없다."""
import importlib.util
import pathlib
import struct

import pytest

ImageFont = pytest.importorskip("PIL.ImageFont")

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load_tool():
    spec = importlib.util.spec_from_file_location("make_vlw", ROOT / "tools" / "make_vlw.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mv = _load_tool()


def read_vlw(data):
    # LovyanGFX lgfx_fonts.cpp VLWfont::loadFont 흉내: 헤더 6 x int32, 글자당 7 x int32, 그다음 비트맵
    count, version, size, _zero, ascent, descent = struct.unpack_from(">6i", data, 0)
    glyphs = []
    ptr = 24 + 28 * count
    for i in range(count):
        code, h, w, adv, dy, dx, pad = struct.unpack_from(">7i", data, 24 + 28 * i)
        glyphs.append({"code": code, "h": h, "w": w, "adv": adv, "dy": dy, "dx": dx, "pad": pad,
                       "bitmap": data[ptr:ptr + w * h]})
        ptr += w * h
    return {"count": count, "version": version, "size": size, "ascent": ascent,
            "descent": descent, "glyphs": glyphs, "end": ptr}


def _font(size=24):
    f = ImageFont.load_default(size=size)
    if not isinstance(f, ImageFont.FreeTypeFont):
        pytest.skip("Pillow에 FreeType이 없음")
    return f


CHARS = " Ag.-|(&)·가"


def test_vlw_roundtrip_header_count_metrics():
    font = _font(24)
    data, used, skipped = mv.build_vlw(font, CHARS, 24)
    v = read_vlw(data)
    assert v["version"] == 11 and v["size"] == 24
    assert (v["ascent"], v["descent"]) == font.getmetrics()
    assert v["count"] == len(used) and v["count"] + len(skipped) == len(set(CHARS))
    assert v["end"] == len(data)                      # 비트맵 뒤에 남는 바이트 없음
    codes = [g["code"] for g in v["glyphs"]]
    assert codes == sorted(codes)                     # lower_bound로 찾으니 오름차순
    assert [chr(c) for c in codes] == used
    for g in v["glyphs"]:
        w, h, adv, dy, dx, bm = mv._glyph(font, chr(g["code"]))
        assert (g["w"], g["h"], g["adv"], g["dy"], g["dx"], g["pad"]) == (w, h, adv, dy, dx, 0)
        assert g["bitmap"] == bm and len(bm) == w * h
        assert 0 <= g["w"] <= 255 and 0 <= g["adv"] <= 255 and -128 <= g["dx"] <= 127


def test_vlw_glyph_shapes_make_sense():
    font = _font(24)
    data, _used, _skipped = mv.build_vlw(font, CHARS, 24)
    by = {chr(g["code"]): g for g in read_vlw(data)["glyphs"]}
    sp = by[" "]
    assert sp["w"] == 0 and sp["h"] == 0 and sp["adv"] > 0 and sp["bitmap"] == b""
    a, g = by["A"], by["g"]
    assert 0 < a["dy"] <= a["h"] + 1                 # 대문자는 기준선 위
    assert g["h"] - g["dy"] > 0                       # g는 기준선 아래로 내려간다
    assert max(a["bitmap"]) > 200                     # 8비트 알파로 칠해짐
    assert by["."]["dy"] < a["dy"]                    # 마침표는 아래쪽에 작게


def test_missing_glyph_is_skipped():
    # Pillow 기본 글꼴(Aileron)에는 한글이 없다: .notdef로 그려지는 글자는 뺀다
    font = _font(24)
    _data, used, skipped = mv.build_vlw(font, "A가", 24)
    assert used == ["A"] and skipped == ["가"]


def test_charset_ascii_ksx1001_symbols():
    cs = mv.charset()
    hangul = [c for c in cs if 0xAC00 <= ord(c) <= 0xD7A3]
    assert len(hangul) == 2350
    assert "가" in cs and "힝" in cs and "밤" in cs and "갱" in cs
    assert "똠" not in cs                              # KS X 1001 2,350자 밖
    assert all(chr(c) in cs for c in range(0x20, 0x7F))
    for s in "·…'\"()-&":
        assert s in cs
    assert [ord(c) for c in cs] == sorted(set(ord(c) for c in cs))
    assert "똠" in mv.charset("똠")


def test_cli_writes_file_and_prints_count(tmp_path, capsys, monkeypatch):
    # 글꼴 파일 대신 Pillow 기본 글꼴을 쓴다(기본 글꼴은 Pillow 안에 들어 있어 경로가 없다)
    font = _font(20)    # load_default도 안에서 truetype을 부르므로 바꾸기 전에 만든다
    seen = []

    def fake_truetype(path, size, index=0):
        seen.append((path, size, index))
        return font

    monkeypatch.setattr(ImageFont, "truetype", fake_truetype)
    out = tmp_path / "t.vlw"
    assert mv.main(["dummy.ttf", "--size", "20", "--out", str(out)]) == 0
    assert seen == [("dummy.ttf", 20, 0)]
    v = read_vlw(out.read_bytes())
    text = capsys.readouterr().out
    assert "글자 수: %d" % v["count"] in text and "%d bytes" % out.stat().st_size in text
    assert v["size"] == 20 and v["count"] >= 95


def test_set_weight_static_font_is_ignored():
    assert mv.set_weight(_font(24), "Medium") is None


def test_set_weight_variable_font():
    import os
    path = r"C:\Windows\Fonts\NotoSansKR-VF.ttf"
    if not os.path.exists(path):
        pytest.skip("가변 글꼴 없음(Windows 기본 Noto Sans KR VF)")
    f = ImageFont.truetype(path, 24)
    thin = mv._glyph(f, "가")
    assert mv.set_weight(f, "medium") == "Medium" and f.getname()[1] == "Medium"
    assert sum(mv._glyph(f, "가")[5]) > sum(thin[5])      # 기본(Thin)보다 굵다
    assert mv.set_weight(f, "700") == "700"
    with pytest.raises(ValueError):
        mv.set_weight(f, "Heavy")
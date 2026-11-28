import importlib
import sys
import types

import pytest

from core.layout import LAYOUT
from core.model import make
from tests.fake_lcd import FakeLcd
from targets.tab5 import renderer as R


def _np(state="playing", track_id="t1", title="Song", **kw):
    return make("fake", state, track_id=track_id, title=title,
                artist=kw.get("artist", "Artist"), album=kw.get("album", "Album"),
                progress_ms=kw.get("progress_ms", 65000),
                duration_ms=kw.get("duration_ms", 200000),
                error=kw.get("error"))


class _Ticks:
    """가짜 ticks_ms. 테스트가 .t를 직접 옮긴다(실제 시계를 쓰지 않는다)."""

    def __init__(self, t=0):
        self.t = t

    def __call__(self):
        return self.t


def _renderer(ticks=None, **kw):
    lcd = FakeLcd(**kw)
    r = R.Renderer(lcd=lcd, ticks_ms=ticks or _Ticks())
    r.begin(LAYOUT)
    lcd.reset()
    return r, lcd


# ---- import / 초기화 ----

def test_import_without_m5_module():
    assert "M5" not in sys.modules
    assert R._DEFAULT_LCD is None
    with pytest.raises(Exception):
        R.Renderer()


def test_import_picks_up_m5_lcd_when_present(monkeypatch):
    fake_m5 = types.ModuleType("M5")
    fake_m5.Lcd = FakeLcd()
    monkeypatch.setitem(sys.modules, "M5", fake_m5)
    mod = importlib.reload(R)
    try:
        assert mod._DEFAULT_LCD is fake_m5.Lcd
        mod.Renderer().begin(LAYOUT)
    finally:
        monkeypatch.delitem(sys.modules, "M5")
        importlib.reload(R)


def test_begin_sets_korean_font_and_one_canvas():
    lcd = FakeLcd()
    r = R.Renderer(lcd=lcd)
    r.begin(LAYOUT)
    assert lcd.font == "AlibabaSansKR24"
    assert len(lcd.canvases) == 1
    t = LAYOUT["title"]
    assert ("newCanvas", t["w"], t["h"], 16, True) in lcd.calls


def test_begin_rotates_portrait_panel():
    lcd = FakeLcd(w=720, h=1280)
    R.Renderer(lcd=lcd).begin(LAYOUT)
    assert "setRotation" in lcd.names()
    assert lcd.width() == 1280


# ---- render: 바뀔 때만 그린다 ----

def test_render_draws_once_for_same_track_and_state():
    r, lcd = _renderer()
    assert r.render(_np()) is True
    n = len(lcd.calls)
    assert r.render(_np(progress_ms=70000)) is False
    assert len(lcd.calls) == n
    assert r.redraws == 1


def test_render_redraws_on_track_change():
    r, _ = _renderer()
    r.render(_np(track_id="a"))
    assert r.render(_np(track_id="b")) is True
    assert r.redraws == 2


def test_render_redraws_on_state_change():
    r, lcd = _renderer()
    r.render(_np(state="playing"))
    lcd.reset()
    assert r.render(_np(state="paused")) is True
    assert any(s.startswith(R.MSG_PAUSED) for s in lcd.strings())


def test_render_redraws_after_status():
    r, _ = _renderer()
    r.render(_np())
    r.status("Wi-Fi 연결 중")
    assert r.render(_np()) is True


# ---- 상태별 출력 ----

def test_playing_output():
    r, lcd = _renderer()
    r.render(_np(title="Song", artist="Artist", album="Album",
                 progress_ms=65000, duration_ms=200000))
    s = lcd.strings()
    assert "Song" in s and "Artist" in s and "Album" in s
    assert "1:05 / 3:20" in s
    pb = LAYOUT["progress_bar"]
    fill = int(pb["w"] * 65000 / 200000)
    assert ("fillRect", pb["x"], pb["y"], fill, pb["h"], R.ACCENT) in lcd.calls
    assert lcd.names()[0] == "startWrite" and lcd.names()[-1] == "endWrite"


def test_idle_output():
    r, lcd = _renderer()
    r.render(make("fake", "idle"))
    assert lcd.strings() == [R.MSG_IDLE, R.MSG_IDLE_SUB]   # fetched_at=0이면 시각 없음
    assert lcd.names()[0] == "startWrite" and lcd.names()[-1] == "endWrite"


# ---- 대기 화면 (레코드판) ----

def _idle(r, lcd, fetched_at=0):
    r.render(make("fake", "idle", fetched_at=fetched_at))
    lcd.reset()


def _arcs(lcd):
    return [c for c in lcd.calls if c[0] == "fillArc"]


def test_idle_draws_disc_label_and_marks():
    r, lcd = _renderer()
    r.render(make("fake", "idle"))
    d = LAYOUT["idle_disc"]
    circles = [c for c in lcd.calls if c[0] == "fillCircle"]
    assert ("fillCircle", d["x"], d["y"], d["r"], R.DISC) in circles
    assert any(c[4] == R.ACCENT and c[1:3] == (d["x"], d["y"]) for c in circles)   # 라벨
    assert len([c for c in lcd.calls if c[0] == "drawCircle"]) >= 3                # 홈
    fg = [c for c in _arcs(lcd) if c[7] in (R.SHEEN, R.WEDGE)]
    assert len([c for c in fg if c[7] == R.SHEEN]) >= 2 and any(c[7] == R.WEDGE for c in fg)
    # 점 세 개: 첫 번째가 켜짐
    dots = [c for c in circles if c[2] == LAYOUT["idle_dots"]["y"]]
    assert [c[4] for c in dots] == [R.ACCENT, R.DIM, R.DIM]


def test_idle_spins_with_small_redraws_only():
    r, lcd = _renderer()
    _idle(r, lcd)
    assert r.tick(33) is False            # 1도: 아직 안 그림 (점도 그대로)
    assert r.tick(67) is True             # 누적 3도
    names = set(lcd.names())
    assert "clear" not in names and "drawString" not in names and "fillCircle" not in names
    arcs = _arcs(lcd)
    assert arcs and all(0 <= c[5] <= c[6] <= 360 for c in arcs)
    # 지우는 원호(바탕색)와 새로 칠하는 원호(줄무늬색)가 짝으로
    assert any(c[7] == R.DISC for c in arcs) and any(c[7] == R.SHEEN for c in arcs)
    assert any(c[7] == R.ACCENT for c in arcs) and any(c[7] == R.WEDGE for c in arcs)
    assert lcd.names()[0] == "startWrite" and lcd.names()[-1] == "endWrite"


def test_idle_full_turn_wraps_angles():
    r, lcd = _renderer()
    _idle(r, lcd)
    for _ in range(400):                  # 13초가 넘게: 한 바퀴 넘게 돈다
        r.tick(33)
    assert all(0 <= c[5] <= c[6] <= 360 for c in _arcs(lcd))


def test_idle_large_frame_jump_redraws_marks_whole():
    r, lcd = _renderer()
    _idle(r, lcd)
    r.tick(100)
    lcd.reset()
    r._spin = (r._spin + 90) % 360        # 루프가 오래 막힌 뒤처럼 크게 건너뜀
    assert r.tick(1) is True
    sheen = [c for c in _arcs(lcd) if c[7] == R.SHEEN]
    assert sheen and all(c[6] - c[5] <= R.SHEEN_SPAN for c in sheen)


def test_idle_dots_cycle():
    r, lcd = _renderer()
    _idle(r, lcd)
    y = LAYOUT["idle_dots"]["y"]
    lit = []
    for _ in range(3):
        lcd.reset()
        r.tick(R.DOT_MS)
        dots = [c for c in lcd.calls if c[0] == "fillCircle" and c[2] == y]
        lit.append([c[4] for c in dots].index(R.ACCENT))
    assert lit == [1, 2, 0]


def test_idle_last_check_time_updates_on_fetch():
    import time as _t
    t0 = int(_t.mktime((2026, 11, 28, 18, 5, 0, 0, 0, -1)))
    r, lcd = _renderer()
    r.render(make("fake", "idle", fetched_at=t0))
    assert R.MSG_LAST_CHECK + "18:05" in lcd.strings()
    lcd.reset()
    assert r.update(make("fake", "idle", fetched_at=t0 + 20)) is False   # 같은 분: 안 그림
    assert lcd.calls == []
    assert r.update(make("fake", "idle", fetched_at=t0 + 60)) is True
    assert lcd.strings() == [R.MSG_LAST_CHECK + "18:06"]
    assert lcd.names()[0] == "startWrite" and lcd.names()[-1] == "endWrite"


def test_idle_stops_on_track_error_and_status():
    for after in ("track", "error", "status"):
        r, lcd = _renderer()
        _idle(r, lcd)
        if after == "track":
            r.render(_np())
        elif after == "error":
            r.render(make("fake", "error", error="x"))
        else:
            r.status("Wi-Fi 연결 중")
        lcd.reset()
        for _ in range(10):
            r.tick(100)
        assert _arcs(lcd) == [], after
        assert not any(c[0] == "fillCircle" and c[2] == LAYOUT["idle_dots"]["y"] for c in lcd.calls), after


def test_idle_without_fill_arc_draws_still_disc():
    lcd = FakeLcd()
    lcd.fillArc = None                    # 기기에 fillArc가 없을 때
    r = R.Renderer(lcd=lcd, ticks_ms=_Ticks())
    r.begin(LAYOUT)
    lcd.reset()
    r.render(make("fake", "idle"))
    assert any(c[0] == "fillCircle" and c[4] == R.DISC for c in lcd.calls)
    lcd.reset()
    for _ in range(10):
        r.tick(100)
    assert not any(c[0] == "fillArc" for c in lcd.calls)
    assert any(c[0] == "fillCircle" for c in lcd.calls)   # 점은 계속 돈다


def test_idle_without_layout_keys_falls_back_to_text():
    r, lcd = _renderer()
    r.begin({k: v for k, v in LAYOUT.items() if not k.startswith("idle_")})
    lcd.reset()
    r.render(make("fake", "idle"))
    assert lcd.strings() == [R.MSG_IDLE]
    lcd.reset()
    assert r.tick(1000) is False


def test_error_output():
    r, lcd = _renderer()
    r.render(make("fake", "error", error="호출 제한, 60초 후 재시도"))
    assert lcd.strings() == ["오류", "호출 제한, 60초 후 재시도"]


def test_error_message_change_redraws():
    r, _ = _renderer()
    r.render(make("fake", "error", error="a"))
    assert r.render(make("fake", "error", error="b")) is True


def test_status_output():
    r, lcd = _renderer()
    r.status("인증 필요")
    assert lcd.strings() == ["인증 필요"]


def test_long_status_uses_body_size_instead_of_truncating():
    r, lcd = _renderer()
    msg = "인증 필요: PC에서 auth_spotify.py 실행"
    r.status(msg)
    assert lcd.strings() == [msg]


# ---- 스크롤 ----

def test_short_title_does_not_scroll():
    r, lcd = _renderer()
    r.render(_np(title="Short"))
    lcd.reset()
    assert r.tick(100) is False
    assert r.offset() == 0
    assert "push" not in lcd.canvases[0].names()


def test_long_title_tick_moves_offset_and_pushes_canvas():
    r, lcd = _renderer()
    r.render(_np(title="A Very Long Song Title That Does Not Fit In The Box"))
    canvas = lcd.canvases[0]
    canvas.reset()
    assert r.tick(500) is True
    first = r.offset()
    assert first == R.SCROLL_PX_PER_SEC // 2
    r.tick(500)
    assert r.offset() > first
    assert canvas.names().count("push") == 2
    t = LAYOUT["title"]
    assert ("push", t["x"], t["y"]) in canvas.calls


def test_scroll_offset_wraps():
    r, _ = _renderer()
    title = "B" * 60
    r.render(_np(title=title))
    loop = r._title_w + R.SCROLL_GAP
    for _ in range(200):
        r.tick(250)
        assert 0 <= r.offset() < loop


def test_track_change_resets_offset():
    r, _ = _renderer()
    r.render(_np(track_id="a", title="X" * 60))
    r.tick(1000)
    assert r.offset() > 0
    r.render(_np(track_id="b", title="Y" * 60))
    assert r.offset() == 0


def test_long_title_without_canvas_is_truncated():
    r, lcd = _renderer(canvas_ok=False)
    title = "C" * 60
    r.render(_np(title=title))
    assert r.tick(500) is False
    drawn = [s for s in lcd.strings() if s.startswith("C")][0]
    assert drawn.endswith("...")
    lcd.setTextSize(R.TITLE_SIZE)
    assert lcd.textWidth(drawn) <= LAYOUT["title"]["w"]


# ---- 한글 ----

def test_korean_strings_do_not_raise():
    r, lcd = _renderer()
    np = _np(title="밤양갱 " * 10, artist="비비 (BIBI)", album="밤양갱")
    r.render(np)
    for _ in range(50):
        r.tick(33)
    r.render(make("fake", "error", error="네트워크 오류"))
    r.status("Wi-Fi 연결 중")
    assert "비비 (BIBI)" in lcd.strings()


def test_korean_truncation_fits_box():
    r, lcd = _renderer(canvas_ok=False)
    r.render(_np(title="가나다라마바사아자차카타파하" * 3))
    drawn = [s for s in lcd.strings() if s.startswith("가")][0]
    lcd.setTextSize(R.TITLE_SIZE)
    assert lcd.textWidth(drawn) <= LAYOUT["title"]["w"]


# ---- update: 같은 곡이면 진행 바와 시간만 다시 그린다 ----

def test_update_redraws_progress_only_for_same_track():
    r, lcd = _renderer()
    r.render(_np(progress_ms=65000))
    lcd.reset()
    assert r.update(_np(progress_ms=75000)) is True
    assert "clear" not in lcd.names()                    # 화면 전체를 지우지 않는다
    assert lcd.strings() == ["1:15 / 3:20"]              # 제목·가수는 다시 그리지 않는다
    pb = LAYOUT["progress_bar"]
    fill = int(pb["w"] * 75000 / 200000)
    assert ("fillRect", pb["x"], pb["y"], fill, pb["h"], R.ACCENT) in lcd.calls
    assert r.redraws == 1 and r.progress_draws == 1


def test_update_skips_when_progress_unchanged():
    r, lcd = _renderer()
    r.render(_np(state="paused"))
    lcd.reset()
    assert r.update(_np(state="paused")) is False
    assert lcd.calls == []


def test_update_ignores_new_track_and_error_and_idle():
    r, lcd = _renderer()
    r.render(_np())
    lcd.reset()
    assert r.update(_np(track_id="t2")) is False         # 새 곡은 render가 그린다
    assert r.update(_np(state="error", track_id=None, error="x")) is False
    assert r.update(make("fake", "idle")) is False
    assert lcd.calls == []


def test_update_before_first_render_does_nothing():
    r, lcd = _renderer()
    assert r.update(_np()) is False
    assert lcd.calls == []


def test_update_after_status_does_nothing():
    r, lcd = _renderer()
    r.render(_np())
    r.status("Wi-Fi 연결 중")
    lcd.reset()
    assert r.update(_np(progress_ms=80000)) is False
    assert lcd.calls == []


# ---- tick: 받은 시점 기준으로 진행을 보간한다 ----

def test_tick_interpolates_and_draws_only_when_second_changes():
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np(progress_ms=65000))
    lcd.reset()
    tk.t = 999
    assert r.tick(33) is False                 # 아직 1:05
    assert lcd.calls == []
    tk.t = 1000
    assert r.tick(33) is True
    assert "clear" not in lcd.names()
    assert lcd.strings() == ["1:06 / 3:20"]
    pb = LAYOUT["progress_bar"]
    assert ("fillRect", pb["x"], pb["y"], int(pb["w"] * 66000 / 200000), pb["h"], R.ACCENT) in lcd.calls
    lcd.reset()
    for t in (1033, 1500, 1999):               # 같은 초 안에서는 다시 그리지 않는다
        tk.t = t
        assert r.tick(33) is False
    assert lcd.calls == []
    assert r.progress_draws == 1


def test_tick_skips_seconds_after_long_block():
    # 조회가 루프를 오래 막아도 경과 시간은 ticks 기준이라 바로 맞는 초로 간다
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np(progress_ms=65000))
    lcd.reset()
    tk.t = 3500
    r.tick(33)
    assert lcd.strings() == ["1:08 / 3:20"]


def test_paused_does_not_interpolate():
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np(state="paused", progress_ms=65000))
    lcd.reset()
    tk.t = 5000
    assert r.tick(33) is False
    assert lcd.calls == []


def test_interpolation_stops_at_duration():
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np(progress_ms=198500, duration_ms=200000))
    lcd.reset()
    tk.t = 60000                               # 끝을 한참 넘음
    assert r.tick(33) is True
    assert lcd.strings() == ["3:20 / 3:20"]
    pb = LAYOUT["progress_bar"]
    assert ("fillRect", pb["x"], pb["y"], pb["w"], pb["h"], R.ACCENT) in lcd.calls
    lcd.reset()
    tk.t = 70000
    assert r.tick(33) is False                 # 더 늘어나지 않는다
    assert lcd.calls == []


def test_update_resyncs_base_to_fetch_value_and_receipt_time():
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np(progress_ms=65000))
    tk.t = 5000
    r.tick(33)                                 # 보간 1:10
    lcd.reset()
    # 조회 결과는 1:08.4 (재생이 늦었다). 받은 순간(t=5000)이 새 기준이다
    assert r.update(_np(progress_ms=68400)) is True
    assert lcd.strings() == ["1:08 / 3:20"]
    lcd.reset()
    tk.t = 5599
    assert r.tick(33) is False                 # 68400 + 599 = 68999
    tk.t = 5600
    assert r.tick(33) is True
    assert lcd.strings() == ["1:09 / 3:20"]


def test_update_same_second_as_interpolated_does_not_redraw():
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np(progress_ms=65000))
    tk.t = 2000
    r.tick(33)                                 # 1:07
    lcd.reset()
    assert r.update(_np(progress_ms=67900)) is False
    assert lcd.calls == []


def test_update_to_paused_state_goes_through_render_and_stops_interp():
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np(progress_ms=65000))
    p = _np(state="paused", progress_ms=66000)
    assert r.update(p) is False                # 상태가 바뀌면 render가 그린다
    assert r.render(p) is True
    assert "일시정지  1:06 / 3:20" in lcd.strings()
    lcd.reset()
    tk.t = 9000
    assert r.tick(33) is False


def test_status_and_error_stop_interpolation():
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np())
    r.status("Wi-Fi 연결 중")
    lcd.reset()
    tk.t = 5000
    assert r.tick(33) is False
    r.render(_np())
    r.render(_np(state="error", track_id=None, error="x"))
    lcd.reset()
    tk.t = 9000
    assert r.tick(33) is False


def test_no_duration_does_not_interpolate():
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np(duration_ms=0))
    lcd.reset()
    tk.t = 5000
    assert r.tick(33) is False


def test_uses_ticks_diff_across_wraparound():
    # MicroPython ticks_ms는 한 바퀴 돌아 0으로 돌아간다. 뺄셈이 아니라 ticks_diff를 쓴다.
    period = 1 << 30
    half = period >> 1

    def diff(a, b):
        return ((a - b + half) & (period - 1)) - half

    tk = _Ticks(period - 500)
    lcd = FakeLcd()
    r = R.Renderer(lcd=lcd, ticks_ms=tk, ticks_diff=diff)
    r.begin(LAYOUT)
    r.render(_np(progress_ms=65000))
    lcd.reset()
    tk.t = 1500                                # 한 바퀴 돌고 2000ms 지남
    assert r.tick(33) is True
    assert lcd.strings() == ["1:07 / 3:20"]


def test_scroll_and_interpolation_in_same_tick():
    tk = _Ticks(0)
    r, lcd = _renderer(ticks=tk)
    r.render(_np(title="아주 긴 제목 " * 20, progress_ms=65000))
    lcd.reset()
    tk.t = 1000
    assert r.tick(500) is True
    assert r.offset() > 0
    assert "1:06 / 3:20" in lcd.strings()


# ---- 앨범 이미지 ----
from tests.fake_jpeg import make_jpeg

ART = LAYOUT["art"]


def _art_np(track_id="t1", art_url="https://i/a300", **kw):
    np = _np(track_id=track_id, **kw)
    np["art_url"] = art_url
    return np


def _art_fills(lcd):
    return [c for c in lcd.calls if c[0] == "fillRect" and c[1:5] == (ART["x"], ART["y"], ART["w"], ART["h"])]


def test_jpeg_sof_baseline_progressive_and_garbage():
    assert R.jpeg_sof(make_jpeg(300, 300)) == (0xC0, 300, 300)
    assert R.jpeg_sof(make_jpeg(640, 320, 0xC2)) == (0xC2, 640, 320)
    assert R.jpeg_sof(b"<html>not found</html>") is None
    assert R.jpeg_sof(b"") is None
    assert R.jpeg_sof(bytes([0xFF, 0xD8, 0xFF, 0xE0, 0xFF])) is None   # 잘린 파일


def test_new_track_requests_art_once_and_shows_placeholder():
    r, lcd = _renderer()
    r.render(_art_np())
    assert len(_art_fills(lcd)) == 1 and lcd.jpgs() == []
    assert r.take_art_request() == "https://i/a300"
    assert r.take_art_request() is None


def test_no_art_url_no_request():
    r, _ = _renderer()
    r.render(_art_np(art_url=""))
    assert r.take_art_request() is None


def test_show_art_scales_300_to_box_and_caches():
    r, lcd = _renderer()
    r.render(_art_np())
    url = r.take_art_request()
    lcd.reset()
    data = make_jpeg(300, 300, size=47822)
    assert r.show_art(url, data) == (300, 300)
    assert lcd.jpgs() == [("drawJpg", 47822, ART["x"], ART["y"], ART["w"], ART["h"], 0, 0, 1.6, 1.6)]
    assert lcd.names()[0] == "startWrite" and lcd.names()[-1] == "endWrite"


def test_show_art_640_is_075_and_non_square_is_centered():
    r, lcd = _renderer()
    r.render(_art_np())
    r.show_art(r.take_art_request(), make_jpeg(640, 640))
    assert lcd.jpgs()[-1][8:] == (0.75, 0.75)
    r.render(_art_np(track_id="t2", art_url="https://i/wide"))
    lcd.reset()
    r.show_art(r.take_art_request(), make_jpeg(640, 320))
    _, _, x, y, _, _, _, _, sx, _ = lcd.jpgs()[0]
    assert sx == 0.75 and x == ART["x"] and y == ART["y"] + (ART["h"] - 240) // 2


def test_pause_redraws_art_from_cache_without_request():
    r, lcd = _renderer()
    r.render(_art_np())
    r.show_art(r.take_art_request(), make_jpeg())
    lcd.reset()
    r.render(_art_np(state="paused"))
    assert len(lcd.jpgs()) == 1                 # 다시 받지 않고 캐시로 그린다
    assert r.take_art_request() is None


def test_status_and_error_then_same_track_uses_cache():
    r, lcd = _renderer()
    r.render(_art_np())
    r.show_art(r.take_art_request(), make_jpeg())
    r.status("Wi-Fi 연결 중")
    r.render(_art_np(state="error", track_id=None, error="x"))
    lcd.reset()
    r.render(_art_np())
    assert len(lcd.jpgs()) == 1 and r.take_art_request() is None


def test_new_track_clears_old_art_and_drops_cache():
    r, lcd = _renderer()
    r.render(_art_np())
    r.show_art(r.take_art_request(), make_jpeg())
    lcd.reset()
    r.render(_art_np(track_id="t2", art_url="https://i/b300"))
    assert "clear" in lcd.names() and len(_art_fills(lcd)) == 1
    assert lcd.jpgs() == []                     # 이전 곡 이미지를 그리지 않는다
    assert r._art_data is None                  # 메모리에서 버렸다
    assert r.take_art_request() == "https://i/b300"


def test_same_album_next_track_uses_cache():
    r, lcd = _renderer()
    r.render(_art_np())
    r.show_art(r.take_art_request(), make_jpeg())
    lcd.reset()
    r.render(_art_np(track_id="t2"))            # 같은 앨범 = 같은 art_url
    assert len(lcd.jpgs()) == 1 and r.take_art_request() is None


def test_stale_art_is_not_drawn():
    r, lcd = _renderer()
    r.render(_art_np())
    url = r.take_art_request()
    r.render(_art_np(track_id="t2", art_url="https://i/b300"))   # 받는 사이 곡이 바뀜
    lcd.reset()
    assert r.show_art(url, make_jpeg()) is None
    assert lcd.calls == []
    r.render(_art_np(track_id="t3", art_url=""))
    assert r.show_art("https://i/b300", make_jpeg()) is None


def test_stale_after_status():
    r, lcd = _renderer()
    r.render(_art_np())
    url = r.take_art_request()
    r.status("오류")
    lcd.reset()
    assert r.show_art(url, make_jpeg()) is None and lcd.calls == []


def test_progressive_and_non_jpeg_raise_without_drawing():
    r, lcd = _renderer()
    r.render(_art_np())
    url = r.take_art_request()
    lcd.reset()
    with pytest.raises(Exception) as e:
        r.show_art(url, make_jpeg(640, 640, 0xC2))
    assert "progressive" in str(e.value)
    with pytest.raises(Exception) as e:
        r.show_art(url, b"<html>")
    assert "JPEG 아님" in str(e.value)
    assert lcd.calls == []                      # 디코더를 부르지 않았다


def test_draw_exception_restores_placeholder_and_no_retry():
    r, lcd = _renderer()
    r.render(_art_np())
    url = r.take_art_request()
    lcd.reset()
    lcd.jpg_error = OSError("decode")
    with pytest.raises(OSError):
        r.show_art(url, make_jpeg())
    assert len(_art_fills(lcd)) == 1 and lcd.names()[-1] == "endWrite"
    assert r._art_data is None
    lcd.jpg_error = None
    r.render(_art_np(state="paused"))           # 같은 URL은 다시 받지 않는다
    assert r.take_art_request() is None and lcd.jpgs() == []


def test_failed_art_retried_on_next_different_track():
    r, lcd = _renderer()
    r.render(_art_np())
    url = r.take_art_request()
    with pytest.raises(Exception):
        r.show_art(url, b"x")
    r.render(_art_np(track_id="t2", art_url="https://i/b300"))
    assert r.take_art_request() == "https://i/b300"


# ---- 기기처럼 정수만: 대기 화면 오래 돌리기, 장식 실패, 원호 경계 ----

_IRREGULAR_MS = (33, 17, 41, 33, 100, 7, 250, 33, 1, 66)


def test_fake_lcd_rejects_float_and_bool_like_device():
    lcd = FakeLcd()
    for call in (lambda: lcd.fillRect(0, 0, 1.0, 1), lambda: lcd.fillCircle(1, 1, 2.5),
                 lambda: lcd.drawCircle(1.0, 1, 2), lambda: lcd.fillArc(1, 1, 2, 3, 0.5, 10),
                 lambda: lcd.drawString("a", 0, 1.5), lambda: lcd.newCanvas(10.0, 10),
                 lambda: lcd.newCanvas(10, 10).push(0.0, 0)):
        with pytest.raises(TypeError, match="can't convert float to int"):
            call()
    with pytest.raises(TypeError):
        lcd.fillRect(True, 0, 1, 1)


def test_idle_long_run_only_ints_no_type_error():
    r, lcd = _renderer()
    r.render(make("fake", "idle", fetched_at=1700000000))
    for i in range(20000):     # 약 13분 분량, 불규칙한 프레임 간격
        r.tick(_IRREGULAR_MS[i % len(_IRREGULAR_MS)])
    assert r._disc is not None and r.idle_draws > 100
    for c in _arcs(lcd):
        assert all(type(v) is int for v in c[1:7]), c


class _FailLcd(FakeLcd):
    def __init__(self, fail=("fillArc",)):
        FakeLcd.__init__(self)
        self.fail = set(fail)

    def fillArc(self, *a):
        if "fillArc" in self.fail:
            raise TypeError("can't convert float to int")
        return FakeLcd.fillArc(self, *a)

    def fillCircle(self, *a):
        if "fillCircle" in self.fail:
            raise RuntimeError("no circle")
        return FakeLcd.fillCircle(self, *a)


def _balanced(lcd):
    n = lcd.names()
    return n.count("startWrite") == n.count("endWrite")


def test_idle_disc_failure_keeps_text_screen_and_logs_once():
    lcd = _FailLcd()
    logs = []
    r = R.Renderer(lcd=lcd, ticks_ms=_Ticks(), log=logs.append)
    r.begin(LAYOUT)
    assert r.render(make("fake", "idle", fetched_at=1700000000)) is True
    s = lcd.strings()
    assert R.MSG_IDLE in s and R.MSG_IDLE_SUB in s
    assert any(x.startswith(R.MSG_LAST_CHECK) for x in s)
    assert r._disc is None and r._idle
    # 반쯤 그린 판 자리를 바탕색으로 덮는다
    bx, by, bw, bh = r._disc_box()
    assert ("fillRect", bx, by, bw, bh, R.BG) in lcd.calls
    for _ in range(300):
        r.tick(33)          # 예외를 밖으로 내지 않는다. 점은 계속 돈다
    assert len([c for c in lcd.calls if c[0] == "fillCircle"]) > 3
    r.render(make("fake", "playing", track_id="t", title="T", duration_ms=1000))
    r.render(make("fake", "idle", fetched_at=1700000000))   # 다시 대기 화면: 판은 꺼진 채
    assert len(logs) == 1 and "대기 화면 disc 끔" in logs[0] and "TypeError" in logs[0]
    assert _balanced(lcd)


def test_idle_spin_failure_in_tick_turns_disc_off():
    lcd = _FailLcd(fail=())
    logs = []
    r = R.Renderer(lcd=lcd, ticks_ms=_Ticks(), log=logs.append)
    r.begin(LAYOUT)
    r.render(make("fake", "idle", fetched_at=1700000000))
    assert r._disc is not None
    lcd.fail.add("fillArc")
    for _ in range(300):
        r.tick(33)
    assert r._disc is None and len(logs) == 1
    assert _balanced(lcd)


def test_idle_circle_failure_turns_off_disc_and_dots_text_stays():
    lcd = _FailLcd(fail=("fillCircle",))
    r = R.Renderer(lcd=lcd, ticks_ms=_Ticks())     # 로그 없이도 조용히 넘어간다
    r.begin(LAYOUT)
    r.render(make("fake", "idle", fetched_at=1700000000))
    for _ in range(100):
        r.tick(33)
    assert r._disc is None and r._dots_off
    assert R.MSG_IDLE in lcd.strings()
    assert _balanced(lcd)


def test_draw_np_end_write_even_when_text_fails():
    class _BadText(FakeLcd):
        def drawString(self, *a):
            raise RuntimeError("font")
    lcd = _BadText()
    r = R.Renderer(lcd=lcd, ticks_ms=_Ticks())
    r.begin(LAYOUT)
    with pytest.raises(RuntimeError):
        r.render(make("fake", "error", error="x"))
    with pytest.raises(RuntimeError):
        r.status("x")
    assert _balanced(lcd)


def _band_cells(calls):
    # 원호 호출을 순서대로 칠해 띠마다 360칸(1도)의 색을 만든다
    bands = {}
    for c in calls:
        _n, x, y, r0, r1, a0, a1, color = c
        cells = bands.setdefault((x, y, r0, r1), [None] * 360)
        for a in range(a0, a1):
            cells[a] = color
    return bands


def _check_marks(r, lcd):
    angle = R._deg(r._angle)
    expect = {}
    _cx, _cy, _rr, bands, _label = r._disc
    for i, (r0, r1) in enumerate(bands):
        expect[(r0, r1)] = (i * 180, R.SHEEN_SPAN, R.SHEEN, R.DISC)
    hole = max(3, int(r._disc[2] * 0.04))
    expect[(hole + 3, r._disc[4] - 4)] = (90, R.WEDGE_SPAN, R.WEDGE, R.ACCENT)
    cells_by = _band_cells(_arcs(lcd))
    assert len(cells_by) == len(expect)
    for (x, y, r0, r1), cells in cells_by.items():
        base, span, fg, bg = expect[(r0, r1)]
        start = (base + angle) % 360
        want = set((start + k) % 360 for k in range(span))
        got = set(a for a in range(360) if cells[a] == fg)
        assert got == want, ((r0, r1), sorted(got - want), sorted(want - got))
        # 무늬 밖은 바탕색이거나 아직 칠한 적 없는 판(None)뿐
        assert all(cells[a] in (bg, None) for a in range(360) if a not in want)


def test_idle_erase_and_paint_boundaries_meet_without_gaps():
    r, lcd = _renderer()
    r.render(make("fake", "idle", fetched_at=1700000000))
    for i in range(6000):     # 몇 바퀴, 불규칙한 간격(큰 건너뜀 포함)
        r.tick(_IRREGULAR_MS[i % len(_IRREGULAR_MS)])
        if i % 97 == 0:
            _check_marks(r, lcd)
    _check_marks(r, lcd)
from core.engine import Engine, RateLimited, POLL_PLAYING_SEC, POLL_PAUSED_SEC, POLL_IDLE_SEC
from core.model import make


def _clock_seq(*values):
    it = iter(values)
    return lambda: next(it)


class _FixedSource:
    id = "fake"

    def __init__(self, np):
        self._np = np

    def fetch(self, now):
        return self._np


class _ErrorSource:
    id = "fake"

    def fetch(self, now):
        raise Exception("boom")


class _RateLimitedSource:
    id = "fake"
    calls = 0

    def fetch(self, now):
        self.calls += 1
        raise RateLimited(60)


def test_on_change_called_on_first_tick():
    changes = []
    np = make("fake", "playing", track_id="1", fetched_at=1)
    engine = Engine(_FixedSource(np), _clock_seq(1, 2), changes.append)
    engine.tick()
    assert len(changes) == 1
    assert changes[0]["track_id"] == "1"


def test_on_change_not_called_when_same():
    changes = []
    np = make("fake", "playing", track_id="same")
    engine = Engine(_FixedSource(np), _clock_seq(1, 2), changes.append)
    engine.tick()
    engine.tick()
    assert len(changes) == 1


def test_on_change_called_on_track_change():
    changes = []

    class _ChangingSource:
        id = "fake"
        _call = 0

        def fetch(self, now):
            self._call += 1
            tid = "a" if self._call <= 1 else "b"
            return make("fake", "playing", track_id=tid)

    engine = Engine(_ChangingSource(), _clock_seq(1, 2), changes.append)
    engine.tick()
    engine.tick()
    assert len(changes) == 2


class _ProgressSource:
    """같은 곡, progress만 늘어난다."""
    id = "fake"

    def fetch(self, now):
        return make("fake", "playing", track_id="same",
                    progress_ms=int(now * 1000), fetched_at=now)


def test_on_fetch_called_every_tick_on_change_only_on_change():
    fetched, changes = [], []
    engine = Engine(_ProgressSource(), _clock_seq(1, 11, 21), changes.append,
                    on_fetch=fetched.append)
    engine.tick()
    engine.tick()
    engine.tick()
    assert len(fetched) == 3
    assert len(changes) == 1
    assert [np["progress_ms"] for np in fetched] == [1000, 11000, 21000]
    assert fetched[-1]["fetched_at"] == 21


def test_on_fetch_receives_error_np():
    fetched = []
    engine = Engine(_ErrorSource(), _clock_seq(1, 2), lambda np: None,
                    on_fetch=fetched.append)
    engine.tick()
    engine.tick()
    assert [np["state"] for np in fetched] == ["error", "error"]


def test_on_fetch_not_called_while_rate_limited():
    fetched = []
    engine = Engine(_RateLimitedSource(), _clock_seq(1, 2), lambda np: None,
                    on_fetch=fetched.append)
    engine.tick()   # 조회 → RateLimited → error np
    engine.tick()   # 대기 중이라 조회 안 함
    assert len(fetched) == 1


def test_on_fetch_exception_does_not_stop_engine():
    logs, changes = [], []

    def bad_fetch(np):
        raise ValueError("fetch cb")

    engine = Engine(_ProgressSource(), _clock_seq(1, 11), changes.append,
                    log=logs.append, on_fetch=bad_fetch)
    assert engine.tick() is not None
    assert engine.tick() is not None
    assert len(changes) == 1   # on_change는 계속 정상 동작
    assert any("on_fetch 오류: ValueError fetch cb" in line for line in logs)


def test_on_change_exception_retried_next_tick():
    calls = []

    def flaky_change(np):
        calls.append(np["track_id"])
        if len(calls) == 1:
            raise RuntimeError("draw failed")

    logs = []
    engine = Engine(_ProgressSource(), _clock_seq(1, 11, 21), flaky_change, log=logs.append)
    engine.tick()   # 실패 → 엔진은 계속, _last는 그대로
    engine.tick()   # 다시 on_change → 성공
    engine.tick()   # 같은 곡이라 호출 안 함
    assert calls == ["same", "same"]
    assert any("on_change 오류: RuntimeError draw failed" in line for line in logs)


def test_callback_exception_without_log_is_silent():
    def bad(np):
        raise Exception("x")

    engine = Engine(_ProgressSource(), _clock_seq(1, 11), bad, on_fetch=bad)
    engine.tick()
    engine.tick()


def test_on_fetch_optional():
    np = make("fake", "playing", track_id="1")
    engine = Engine(_FixedSource(np), _clock_seq(1), lambda _: None)
    assert engine.tick() is np


def test_error_source_creates_error_np():
    changes = []
    engine = Engine(_ErrorSource(), _clock_seq(1), changes.append)
    engine.tick()
    assert len(changes) == 1
    assert changes[0]["state"] == "error"
    assert "boom" in changes[0]["error"]


def test_rate_limited_skips_second_tick():
    src = _RateLimitedSource()
    engine = Engine(src, _clock_seq(1, 2), lambda np: None)
    engine.tick()   # t=1 → fetch → RateLimited(60), retry_after=61
    engine.tick()   # t=2 → 2 < 61 → skipped
    assert src.calls == 1


# ── 조회 간격 규칙 ──────────────────────────────────────────

def test_next_wait_playing():
    np = make("fake", "playing", track_id="1", duration_ms=0)
    engine = Engine(_FixedSource(np), lambda: 1, lambda _: None)
    engine.tick()
    assert engine.next_wait() == POLL_PLAYING_SEC


def test_next_wait_idle():
    np = make("fake", "idle")
    engine = Engine(_FixedSource(np), lambda: 1, lambda _: None)
    engine.tick()
    assert engine.next_wait() == IDLE_FAST_S    # idle 직후는 빠른 단계(긴 경우는 아래 test_idle_fast_then_normal)


def test_paused_next_wait():
    np = make("fake", "paused", track_id="1")
    engine = Engine(_FixedSource(np), lambda: 1, lambda _: None)
    engine.tick()
    assert engine.next_wait() == POLL_PAUSED_SEC


def test_playing_early_poll_near_end():
    # 5s remaining + 2 = 7s < POLL_PLAYING_SEC → 7s
    np = make("fake", "playing", track_id="1", duration_ms=180000, progress_ms=175000)
    engine = Engine(_FixedSource(np), lambda: 1, lambda _: None)
    engine.tick()
    assert engine.next_wait() == 7.0


def test_playing_no_early_poll_when_enough_time():
    # 20s remaining + 2 = 22s > POLL_PLAYING_SEC → POLL_PLAYING_SEC
    np = make("fake", "playing", track_id="1", duration_ms=180000, progress_ms=160000)
    engine = Engine(_FixedSource(np), lambda: 1, lambda _: None)
    engine.tick()
    assert engine.next_wait() == POLL_PLAYING_SEC


def test_playing_no_early_poll_unknown_duration():
    # duration=0 → early poll 비활성
    np = make("fake", "playing", track_id="1", duration_ms=0, progress_ms=0)
    engine = Engine(_FixedSource(np), lambda: 1, lambda _: None)
    engine.tick()
    assert engine.next_wait() == POLL_PLAYING_SEC


def test_error_exponential_backoff():
    engine = Engine(_ErrorSource(), _clock_seq(1, 2, 3), lambda np: None)
    engine.tick()
    assert engine.next_wait() == 10   # error_count=1, 10×2⁰
    engine.tick()
    assert engine.next_wait() == 20   # error_count=2, 10×2¹
    engine.tick()
    assert engine.next_wait() == 40   # error_count=3, 10×2²


def test_429_next_wait_uses_retry_after():
    # RateLimited(60) at now=1 → retry_after=61, next_wait=61-1=60
    engine = Engine(_RateLimitedSource(), _clock_seq(1), lambda np: None)
    engine.tick()
    assert engine.next_wait() == 60


def test_log_line_includes_error_message():
    logs = []
    engine = Engine(_ErrorSource(), _clock_seq(1), lambda np: None, log=logs.append)
    engine.tick()
    assert logs[0].endswith("error=boom")


# ---- idle 단계: 처음 IDLE_FAST_FOR_S초는 IDLE_FAST_S초마다 ----

from core.engine import IDLE_FAST_S, IDLE_FAST_FOR_S


class _SeqSource:
    """states를 차례로 돌려준다. "429"면 RateLimited(60)."""
    id = "fake"

    def __init__(self, states):
        self._states = list(states)

    def fetch(self, now):
        s = self._states.pop(0) if len(self._states) > 1 else self._states[0]
        if s == "429":
            raise RateLimited(60)
        return make("fake", s, track_id="t" if s in ("playing", "paused") else "",
                    duration_ms=600000, fetched_at=now)


def _run_waits(states, n, t0=1000):
    # 엔진이 정한 간격대로 시계를 옮기며 n번 조회: [(조회 시각, 다음 간격), ...]
    t = [t0]
    eng = Engine(_SeqSource(states), lambda: t[0], lambda np: None)
    out = []
    for _ in range(n):
        eng.tick()
        out.append((t[0] - t0, eng.next_wait()))
        t[0] += eng.next_wait()
    return out


def test_idle_fast_then_normal():
    waits = _run_waits(["idle"], 30)
    fast = [w for at, w in waits if at < IDLE_FAST_FOR_S]
    slow = [w for at, w in waits if at >= IDLE_FAST_FOR_S]
    assert fast and all(w == IDLE_FAST_S for w in fast)
    assert len(fast) == IDLE_FAST_FOR_S // IDLE_FAST_S
    assert slow and all(w == POLL_IDLE_SEC for w in slow)


def test_idle_playing_idle_restarts_fast():
    # 200초 idle(느린 단계까지) -> playing -> 다시 idle이면 5초부터
    n_idle = 30
    states = ["idle"] * n_idle + ["playing"] + ["idle"] * 5
    waits = _run_waits(states, n_idle + 1 + 5)
    assert waits[n_idle - 1][1] == POLL_IDLE_SEC
    assert waits[n_idle][1] == POLL_PLAYING_SEC
    assert [w for _at, w in waits[n_idle + 1:]] == [IDLE_FAST_S] * 5


def test_idle_paused_also_resets():
    waits = _run_waits(["idle"] * 30 + ["paused", "idle"], 32)
    assert waits[-1][1] == IDLE_FAST_S


def test_429_retry_after_wins_and_does_not_restart_fast():
    # idle 중 429: 60초 기다리고, 빠른 단계는 처음 idle 시각 기준으로 이어진다
    waits = _run_waits(["idle", "429", "idle", "idle"], 4)
    assert waits[0] == (0, IDLE_FAST_S)
    assert waits[1] == (IDLE_FAST_S, 60)
    assert waits[2][0] == IDLE_FAST_S + 60 and waits[2][1] == IDLE_FAST_S   # 65초 < 120초
    waits = _run_waits(["idle"] * 22 + ["429", "idle"], 24)
    at, w = waits[22]
    assert w == 60
    assert waits[23] == (at + 60, POLL_IDLE_SEC)   # 빠른 단계는 이미 끝남, 다시 5초가 되지 않는다


def test_retry_after_wins_over_idle_on_early_tick():
    t = [1000]
    eng = Engine(_SeqSource(["429", "idle"]), lambda: t[0], lambda np: None)
    eng.tick()
    t[0] += 10
    assert eng.tick() is None          # 아직 Retry-After 안: 조회하지 않는다
    assert eng.next_wait() == 50
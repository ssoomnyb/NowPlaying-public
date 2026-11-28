import time
from core.model import make, is_changed

POLL_PLAYING_SEC = 10
POLL_PAUSED_SEC = 10
POLL_IDLE_SEC = 30
# idle이 된 뒤 IDLE_FAST_FOR_S초 동안은 IDLE_FAST_S초마다 조회한다(다시 재생하면 빨리 돌아오게).
# 그 뒤로는 POLL_IDLE_SEC. playing·paused가 되면 처음부터 다시 센다.
IDLE_FAST_S = 5
IDLE_FAST_FOR_S = 120
_ERROR_BASE = 10
_ERROR_MAX = 300
# 인증이 만료되면 조회를 멈춘다. 멈춘 뒤 tick()은 소스를 부르지 않고, next_wait()은 이 값을 준다
# (Tab5 루프와 PC 스레드가 그대로 돌되, 조회는 하지 않는다).
STOPPED_WAIT_SEC = 3600
AUTH_EXPIRED_ERROR = "PC에서 재인증 필요"   # 화면이 이 문구로 일반 오류와 구분한다


class RateLimited(Exception):
    def __init__(self, wait):
        self.wait = wait


class AuthExpired(Exception):
    # 다시 로그인하기 전에는 갱신이 성공할 수 없다(예: Spotify invalid_grant). 재시도하지 않는다.
    pass


class Engine:
    def __init__(self, source, clock, on_change, log=None, on_fetch=None):
        self._source = source
        self._clock = clock
        self._on_change = on_change
        self._on_fetch = on_fetch   # 매 조회 결과(에러 포함)를 받는다. on_change는 바뀔 때만.
        self._last = None
        self._retry_after = 0
        self._error_count = 0
        self._last_wait = POLL_IDLE_SEC
        self._log = log
        self._stopped = False
        self._idle_since = None   # idle이 시작된 시각(clock). idle이 아니면 None

    def stopped(self):
        return self._stopped

    def tick(self):
        if self._stopped:
            self._last_wait = STOPPED_WAIT_SEC
            return None
        now = self._clock()
        if now < self._retry_after:
            self._last_wait = max(1, self._retry_after - now)
            return None

        try:
            np = self._source.fetch(now)
            self._error_count = 0
        except RateLimited as e:
            self._retry_after = now + e.wait
            self._error_count += 1
            np = make(self._source.id, "error",
                      error=f"호출 제한, {e.wait}초 후 재시도",
                      fetched_at=now)
        except AuthExpired:
            self._stopped = True   # 재시도하지 않는다. 다시 시작해야 조회한다
            np = make(self._source.id, "error", error=AUTH_EXPIRED_ERROR, fetched_at=now)
        except Exception as e:
            self._error_count += 1
            np = make(self._source.id, "error", error=str(e)[:64], fetched_at=now)

        if self._on_fetch:
            try:
                self._on_fetch(np)
            except Exception as e:
                self._callback_error("on_fetch", e)

        self._track_idle(np, now)
        wait = self._compute_wait(np, now)
        self._last_wait = wait

        if self._log:
            t = time.localtime(int(now))
            ts = f"{t[3]:02d}:{t[4]:02d}:{t[5]:02d}"
            parts = [ts]
            http_status = getattr(self._source, '_last_http_status', None)
            if http_status is not None:
                parts.append(f"HTTP={http_status}")
            retry_after = getattr(self._source, '_last_retry_after', None)
            if retry_after is not None:
                parts.append(f"Retry-After={retry_after}")
            parts.append(f"track_id={np.get('track_id', '')} progress={np.get('progress_ms', 0)}ms")
            parts.append("next=stopped" if self._stopped else f"next={wait:.0f}s")
            if np.get("state") == "error":
                # 화면에 보이는 짧은 문구와 같다(토큰은 들어가지 않는다)
                parts.append("error=" + str(np.get("error")))
            self._log(" ".join(parts))

        changed = self._last is None or is_changed(self._last, np)
        if changed:
            try:
                self._on_change(np)
            except Exception as e:
                self._callback_error("on_change", e)
                return np   # _last를 바꾸지 않아 다음 tick에 다시 on_change를 부른다
        self._last = np
        return np

    def _callback_error(self, name, e):
        # 콜백 예외로 엔진이 멈추지 않게 한다. log가 있으면 짧게 남긴다.
        if not self._log:
            return
        try:
            self._log(name + " 오류: " + type(e).__name__ + " " + str(e)[:64])
        except Exception:
            pass

    def _track_idle(self, np, now):
        # idle 단계: 처음 idle이 된 시각을 기억한다. playing·paused가 되면 초기화.
        # error(429, 네트워크 등)는 단계를 바꾸지 않는다: idle 중 잠깐 실패했다고
        # 빠른 조회를 처음부터 다시 하면 429 직후에 5초 조회가 이어질 수 있다.
        state = np.get("state")
        if state == "idle":
            if self._idle_since is None:
                self._idle_since = now
        elif state != "error":
            self._idle_since = None

    def _compute_wait(self, np, now):
        # 우선순위: 인증 만료 멈춤 > 429 Retry-After > 상태별 간격
        if self._stopped:
            return STOPPED_WAIT_SEC
        if self._retry_after > now:
            return self._retry_after - now
        state = np.get("state")
        if state == "playing":
            dur = np.get("duration_ms", 0)
            prog = np.get("progress_ms", 0)
            if dur > 0:
                remaining_s = max(0, (dur - prog) / 1000)
                early = remaining_s + 2
                if 0 < early < POLL_PLAYING_SEC:
                    return early
            return POLL_PLAYING_SEC
        if state == "paused":
            return POLL_PAUSED_SEC
        if state == "idle":
            if self._idle_since is not None and now - self._idle_since < IDLE_FAST_FOR_S:
                return IDLE_FAST_S
            return POLL_IDLE_SEC
        if state == "error":
            if self._retry_after > now:
                return self._retry_after - now
            wait = min(_ERROR_BASE * (2 ** max(self._error_count - 1, 0)), _ERROR_MAX)
            return wait
        return POLL_IDLE_SEC

    def next_wait(self):
        return self._last_wait

    def run(self):
        while True:
            self.tick()
            time.sleep(self.next_wait())

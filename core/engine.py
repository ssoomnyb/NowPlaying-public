import time
from core.model import make, is_changed

POLL_PLAYING_SEC = 10
POLL_PAUSED_SEC = 10
POLL_IDLE_SEC = 30
_ERROR_BASE = 10
_ERROR_MAX = 300


class RateLimited(Exception):
    def __init__(self, wait):
        self.wait = wait


class Engine:
    def __init__(self, source, clock, on_change, log=None):
        self._source = source
        self._clock = clock
        self._on_change = on_change
        self._last = None
        self._retry_after = 0
        self._error_count = 0
        self._last_wait = POLL_IDLE_SEC
        self._log = log

    def tick(self):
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
        except Exception as e:
            self._error_count += 1
            np = make(self._source.id, "error", error=str(e)[:64], fetched_at=now)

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
            parts.append(f"next={wait:.0f}s")
            self._log(" ".join(parts))

        changed = self._last is None or is_changed(self._last, np)
        if changed:
            self._on_change(np)
        self._last = np
        return np

    def _compute_wait(self, np, now):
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

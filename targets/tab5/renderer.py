# M5Stack Tab5 screen renderer — adapt LCD calls to UiFlow2 API when device arrives
try:
    from m5stack import lcd
    _LCD = lcd
except ImportError:
    _LCD = None

SCROLL_PX = 2
CHAR_W = 8  # approximate pixel width per character at default font


class Renderer:
    def __init__(self):
        self._title_offset = 0
        self._last_track_id = None

    def show_error(self, msg):
        if _LCD:
            _LCD.clear()
            _LCD.print(msg, 10, 10)
        else:
            print(f"[error] {msg}")

    def update(self, np):
        if not _LCD:
            print(f"[{np.get('state')}] {np.get('title', '')} — {np.get('artist', '')}")
            return

        state = np.get("state", "")

        if state == "error":
            self.show_error(np.get("error", "error"))
            return

        if state == "idle":
            _LCD.clear()
            _LCD.print("Not playing", 10, 10)
            return

        if np.get("track_id") != self._last_track_id:
            self._title_offset = 0
            self._last_track_id = np.get("track_id")

        _LCD.clear()
        title = np.get("title", "")
        _LCD.print(title, 10 - self._title_offset, 10)
        _LCD.print(np.get("artist", ""), 10, 50)
        _LCD.print(np.get("album", ""), 10, 80)

        dur = np.get("duration_ms") or 1
        bar_w = int(300 * np.get("progress_ms", 0) / dur)
        _LCD.rect(10, 110, 300, 10, _LCD.BLACK, _LCD.BLACK)
        _LCD.rect(10, 110, bar_w, 10, _LCD.WHITE, _LCD.WHITE)

        title_px = len(title) * CHAR_W
        if title_px > 300:
            self._title_offset = (self._title_offset + SCROLL_PX) % (title_px - 290)

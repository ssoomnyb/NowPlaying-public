from core.sources.base import Source
from core.model import make

TRACKS = [
    {
        "track_id": "fake-1",
        "title": "Blinding Lights",
        "artist": "The Weeknd",
        "album": "After Hours",
        "duration_ms": 200040,
        "art_url": "",
    },
    {
        "track_id": "fake-2",
        "title": "Shape of You",
        "artist": "Ed Sheeran",
        "album": "÷",
        "duration_ms": 234000,
        "art_url": "",
    },
    {
        "track_id": "fake-3",
        "title": "Stay",
        "artist": "The Kid LAROI, Justin Bieber",
        "album": "F*CK LOVE 3",
        "duration_ms": 141000,
        "art_url": "",
    },
]


class FakeSource(Source):
    id = "fake"
    auth_kind = "none"
    needs_network = False

    def __init__(self, clock):
        self._clock = clock
        self._start = None
        self._index = 0

    def is_ready(self):
        return True

    def fetch(self, now):
        if self._start is None:
            self._start = now

        elapsed_ms = int((now - self._start) * 1000)
        t = TRACKS[self._index % len(TRACKS)]

        if elapsed_ms >= t["duration_ms"]:
            self._index += 1
            self._start = now
            elapsed_ms = 0
            t = TRACKS[self._index % len(TRACKS)]

        return make(
            source=self.id,
            state="playing",
            track_id=t["track_id"],
            title=t["title"],
            artist=t["artist"],
            album=t["album"],
            art_url=t["art_url"],
            duration_ms=t["duration_ms"],
            progress_ms=elapsed_ms,
            fetched_at=now,
        )

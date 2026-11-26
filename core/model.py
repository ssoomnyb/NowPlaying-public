def make(source, state, track_id="", title="", artist="", album="",
         art_url="", progress_ms=0, duration_ms=0, fetched_at=0, error=None):
    return {
        "source": source,
        "state": state,
        "track_id": track_id,
        "title": title,
        "artist": artist,
        "album": album,
        "art_url": art_url,
        "progress_ms": progress_ms,
        "duration_ms": duration_ms,
        "fetched_at": fetched_at,
        "error": error,
    }

def is_changed(a, b):
    return (
        a.get("track_id") != b.get("track_id") or
        a.get("state") != b.get("state")
    )

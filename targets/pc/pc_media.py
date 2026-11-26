# Windows media session source — phase 2
# Requires: pip install winsdk
from core.sources.base import Source
from core.model import make


class WindowsMediaSource(Source):
    id = "windows"
    auth_kind = "none"

    def is_ready(self):
        try:
            import winsdk.windows.media.control  # noqa: F401
            return True
        except ImportError:
            return False

    def fetch(self, now):
        raise Exception("windows media source not yet implemented")

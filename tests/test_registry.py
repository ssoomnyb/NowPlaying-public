import sys

import pytest

from core.sources.registry import load_source
from core.sources.fake import FakeSource
from core.sources.spotify import SpotifySource


def _deps(**kw):
    d = {
        "clock": lambda: 1,
        "http": {"get": None, "post": None},
        "store_read": lambda p: {},
        "store_write": lambda p, d: None,
    }
    d.update(kw)
    return d


def test_fake():
    assert isinstance(load_source("fake", _deps()), FakeSource)


def test_spotify_default_secrets_path():
    s = load_source("spotify", _deps())
    assert isinstance(s, SpotifySource)
    assert s._secrets_path == "secrets/spotify.json"


def test_spotify_custom_secrets_path():
    s = load_source("spotify", _deps(secrets_path="/flash/secrets/spotify.json"))
    assert s._secrets_path == "/flash/secrets/spotify.json"


def test_unknown_name_message():
    with pytest.raises(Exception) as e:
        load_source("tidal", _deps())
    assert str(e.value) == "알 수 없는 소스: tidal"


def test_missing_adapter_message():
    with pytest.raises(Exception) as e:
        load_source("spotify", {"clock": lambda: 1})
    assert str(e.value) == "소스 spotify에 필요한 어댑터 없음: http"


def test_fake_does_not_import_spotify(monkeypatch):
    monkeypatch.delitem(sys.modules, "core.sources.spotify", raising=False)
    load_source("fake", {"clock": lambda: 1})
    assert "core.sources.spotify" not in sys.modules

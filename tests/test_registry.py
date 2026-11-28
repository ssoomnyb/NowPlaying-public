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


def test_needs_network_attribute():
    from core.sources.fake import FakeSource
    from core.sources.spotify import SpotifySource
    assert FakeSource.needs_network is False
    assert SpotifySource.needs_network is True


def test_hub_choices_follow_registry_names():
    import sys
    from core.sources.registry import NAMES
    from targets.pc import hub
    seen = {}

    def fake_run(cfg):
        seen.update(cfg)

    import targets.pc.app as pc_app
    orig = pc_app.run
    pc_app.run = fake_run
    argv = sys.argv
    try:
        for name in NAMES:
            sys.argv = ["hub", "--source", name]
            hub.main()
            assert seen["source"] == name
    finally:
        pc_app.run = orig
        sys.argv = argv

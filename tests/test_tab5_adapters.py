import sys
import types

import pytest

from targets.tab5 import adapters as A


class _Resp:
    def __init__(self, status=200, text="{}", headers=None, has_headers=True):
        self.status_code = status
        self.text = text
        if has_headers:
            self.headers = headers if headers is not None else {}
        self.closed = False

    def close(self):
        self.closed = True


def _fake_lib(name, resp=None):
    m = types.ModuleType(name)
    m.calls = []
    m.resp = resp or _Resp()

    def get(url, headers=None):
        m.calls.append(("get", url, headers))
        return m.resp

    def post(url, data=None, headers=None):
        m.calls.append(("post", url, data, headers))
        return m.resp

    m.get = get
    m.post = post
    return m


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    A._reset()
    # PC에 실제로 있는 requests가 끼어들지 않게, 기본은 셋 다 없는 상태로 둔다
    for n in A.HTTP_MODULES:
        monkeypatch.setitem(sys.modules, n, None)
    yield
    A._reset()


def test_import_does_not_load_http_module():
    assert A._http["lib"] is None


def test_no_http_module_short_message():
    with pytest.raises(Exception) as e:
        A.http_get("https://x")
    assert str(e.value) == "HTTP 모듈 없음"


def test_picks_requests2_first(monkeypatch, capsys):
    r2 = _fake_lib("requests2")
    monkeypatch.setitem(sys.modules, "requests2", r2)
    monkeypatch.setitem(sys.modules, "urequests", _fake_lib("urequests"))
    A.http_get("https://x")
    assert A._http["name"] == "requests2"
    assert r2.calls
    assert capsys.readouterr().out.strip() == "[http] requests2"


def test_picks_urequests_when_only_one(monkeypatch, capsys):
    u = _fake_lib("urequests")
    monkeypatch.setitem(sys.modules, "urequests", u)
    A.http_get("https://x")
    assert A._http["name"] == "urequests"
    assert u.calls
    assert "[http] urequests" in capsys.readouterr().out


def test_module_chosen_once(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "urequests", _fake_lib("urequests"))
    A.http_get("https://x")
    A.http_get("https://y")
    assert capsys.readouterr().out.count("[http]") == 1


def test_print_has_no_secrets(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "urequests", _fake_lib("urequests"))
    A.http_post("https://t", data={"refresh_token": "SECRET", "client_id": "CID"},
                headers={"Authorization": "Bearer TOKEN"})
    out = capsys.readouterr().out
    assert "SECRET" not in out and "CID" not in out and "TOKEN" not in out


def test_response_headers_lowercased(monkeypatch):
    resp = _Resp(429, "", {"Retry-After": "7", "Content-Type": "x"})
    monkeypatch.setitem(sys.modules, "urequests", _fake_lib("urequests", resp))
    status, _text, headers = A.http_get("https://x")
    assert status == 429
    assert headers == {"retry-after": "7", "content-type": "x"}
    assert resp.closed


def test_response_without_headers_attr(monkeypatch):
    monkeypatch.setitem(sys.modules, "urequests", _fake_lib("urequests", _Resp(has_headers=False)))
    assert A.http_get("https://x")[2] == {}


def test_form_encode_special_chars():
    assert A.form_encode({"a": "x+y/z=w"}) == "a=x%2By%2Fz%3Dw"
    assert A.form_encode({"k": "a b&c?d%"}) == "k=a+b%26c%3Fd%25"
    assert A.form_encode({"t": "AQ-_.~9"}) == "t=AQ-_.~9"
    assert A.form_encode({"한": "글"}) == "%ED%95%9C=%EA%B8%80"


def test_post_requests2_passes_dict(monkeypatch):
    r2 = _fake_lib("requests2")
    monkeypatch.setitem(sys.modules, "requests2", r2)
    data = {"grant_type": "refresh_token", "refresh_token": "a+b/c="}
    A.http_post("https://t", data=data)
    assert r2.calls[0][2] is data


def test_post_urequests_encodes_body(monkeypatch):
    u = _fake_lib("urequests")
    monkeypatch.setitem(sys.modules, "urequests", u)
    A.http_post("https://t", data={"grant_type": "refresh_token", "refresh_token": "a+b/c="})
    _, _, body, headers = u.calls[0]
    assert body == b"grant_type=refresh_token&refresh_token=a%2Bb%2Fc%3D"
    assert headers["Content-Type"] == "application/x-www-form-urlencoded"

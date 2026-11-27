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


# ---- 디버그 로그: 토큰·본문·쿼리는 찍지 않는다 ----

def test_log_get_and_post_without_secrets(monkeypatch):
    u = _fake_lib("urequests", _Resp(200, "{}"))
    monkeypatch.setitem(sys.modules, "urequests", u)
    logs = []
    A.set_log(logs.append)
    A.http_get("https://api.spotify.com/v1/me/player/currently-playing?locale=ko-KR",
               headers={"Authorization": "Bearer TOKEN_FAKE"})
    A.http_post("https://accounts.spotify.com/api/token",
                data={"refresh_token": "RT_FAKE", "client_id": "CID_FAKE"})
    assert logs == [
        "[http] GET https://api.spotify.com/v1/me/player/currently-playing -> 200",
        "[http] POST https://accounts.spotify.com/api/token -> 200",
    ]


def test_log_exception_type(monkeypatch):
    m = _fake_lib("urequests")

    def boom(url, headers=None):
        raise OSError(-9984, "MBEDTLS_ERR_X509_CERT_VERIFY_FAILED")

    m.get = boom
    monkeypatch.setitem(sys.modules, "urequests", m)
    logs = []
    A.set_log(logs.append)
    with pytest.raises(OSError):
        A.http_get("https://api.spotify.com/x?a=1")
    assert logs[0].startswith("[http] GET https://api.spotify.com/x 실패: OSError")
    assert "CERT_VERIFY_FAILED" in logs[0]


def test_no_log_by_default(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "urequests", _fake_lib("urequests"))
    A.http_get("https://x")
    assert "[http] GET" not in capsys.readouterr().out

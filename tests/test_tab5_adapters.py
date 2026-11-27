import sys
import types

import pytest

from targets.tab5 import adapters as A
from tests.fake_requests2 import FakeRequests2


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
    r2 = FakeRequests2({("GET", "https://x"): (200, "{}")})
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


def test_fake_requests2_matches_device():
    # 기기에서 확인한 동작: dict 본문은 TypeError, 헤더 키는 서버가 보낸 이름 그대로
    r2 = FakeRequests2({("POST", "https://t"): (200, "{}", {"Content-Type": "x", "Date": "d"})})
    with pytest.raises(TypeError) as e:
        r2.post("https://t", data={"a": "b"})
    assert "buffer protocol" in str(e.value)
    assert r2.post("https://t", data="a=b").headers == {"Content-Type": "x", "Date": "d"}


def test_post_requests2_sends_encoded_str(monkeypatch):
    r2 = FakeRequests2({("POST", "https://t"): (200, "{}")})
    monkeypatch.setitem(sys.modules, "requests2", r2)
    status, _, _ = A.http_post("https://t", data={"grant_type": "refresh_token", "refresh_token": "a+b/c="})
    assert status == 200
    _, _, body, headers = r2.calls[0]
    assert body == "grant_type=refresh_token&refresh_token=a%2Bb%2Fc%3D"
    assert headers["Content-Type"] == "application/x-www-form-urlencoded"


def test_post_replaces_caller_content_type_case_insensitively(monkeypatch):
    r2 = FakeRequests2({("POST", "https://t"): (200, "{}")})
    monkeypatch.setitem(sys.modules, "requests2", r2)
    A.http_post("https://t", data={"a": "b"}, headers={"content-type": "text/plain", "X-Y": "1"})
    headers = r2.calls[0][3]
    assert headers == {"Content-Type": "application/x-www-form-urlencoded", "X-Y": "1"}


def test_post_str_body_passed_through(monkeypatch):
    r2 = FakeRequests2({("POST", "https://t"): (200, "{}")})
    monkeypatch.setitem(sys.modules, "requests2", r2)
    A.http_post("https://t", data="raw=1", headers={"Content-Type": "text/plain"})
    assert r2.calls[0][2] == "raw=1" and r2.calls[0][3] == {"Content-Type": "text/plain"}


def test_requests2_lowercase_headers_kept(monkeypatch):
    r2 = FakeRequests2({("GET", "https://x"): (429, "", {"Retry-After": "7"})})
    monkeypatch.setitem(sys.modules, "requests2", r2)
    assert A.http_get("https://x")[2] == {"retry-after": "7"}


def test_post_urequests_encodes_body(monkeypatch):
    u = _fake_lib("urequests")
    monkeypatch.setitem(sys.modules, "urequests", u)
    A.http_post("https://t", data={"grant_type": "refresh_token", "refresh_token": "a+b/c="})
    _, _, body, headers = u.calls[0]
    assert body == "grant_type=refresh_token&refresh_token=a%2Bb%2Fc%3D"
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


# ---- http_get_bytes: 앨범 이미지 ----

_JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + bytes(range(256)) * 4


def test_get_bytes_returns_content_without_auth_header(monkeypatch):
    A._reset()
    r2 = FakeRequests2({("GET", "https://i.scdn.co/image/ab"): (200, _JPEG, {"Content-Length": str(len(_JPEG))})})
    monkeypatch.setitem(sys.modules, "requests2", r2)
    status, body, headers = A.http_get_bytes("https://i.scdn.co/image/ab")
    assert status == 200 and body == _JPEG and isinstance(body, bytes)
    assert headers == {"content-length": str(len(_JPEG))}
    assert r2.calls[0][3] == {}                  # Authorization 없음
    assert r2.responses[0].closed


def test_get_bytes_never_touches_text(monkeypatch):
    # 바이너리 본문에 r.text를 쓰면 기기처럼 UnicodeError가 난다
    A._reset()
    r2 = FakeRequests2({("GET", "https://x"): (200, _JPEG, {})})
    monkeypatch.setitem(sys.modules, "requests2", r2)
    with pytest.raises(UnicodeError):
        r2.get("https://x").text
    assert A.http_get_bytes("https://x")[1] == _JPEG


def test_get_bytes_too_large_by_header_skips_body(monkeypatch):
    A._reset()
    r2 = FakeRequests2({("GET", "https://x"): (200, _JPEG, {"Content-Length": str(A.ART_MAX_BYTES + 1)})})
    monkeypatch.setitem(sys.modules, "requests2", r2)
    with pytest.raises(Exception) as e:
        A.http_get_bytes("https://x")
    assert "너무 큼" in str(e.value)
    assert not r2.responses[0].content_read and r2.responses[0].closed


def test_get_bytes_too_large_without_header(monkeypatch):
    A._reset()
    r2 = FakeRequests2({("GET", "https://x"): (200, _JPEG, {})})
    monkeypatch.setitem(sys.modules, "requests2", r2)
    with pytest.raises(Exception) as e:
        A.http_get_bytes("https://x", max_bytes=100)
    assert "너무 큼" in str(e.value) and r2.responses[0].closed


def test_get_bytes_limit_is_500kb():
    assert A.ART_MAX_BYTES == 500 * 1024


def test_get_bytes_non_200_does_not_read_body(monkeypatch):
    A._reset()
    r2 = FakeRequests2({})   # 404
    monkeypatch.setitem(sys.modules, "requests2", r2)
    status, body, _ = A.http_get_bytes("https://x")
    assert status == 404 and body is None
    assert not r2.responses[0].content_read and r2.responses[0].closed


def test_get_bytes_log_has_no_query(monkeypatch):
    A._reset()
    logs = []
    A.set_log(logs.append)
    r2 = FakeRequests2({("GET", "https://x/img"): (200, _JPEG, {})})
    monkeypatch.setitem(sys.modules, "requests2", r2)
    A.http_get_bytes("https://x/img?sig=SECRET")
    assert logs == ["[http] GET https://x/img -> 200"]

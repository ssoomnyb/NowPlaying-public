"""UiFlow2 V2.5.5 requests2를 흉내 내는 가짜. pytest와 tools/mp_check.py(MicroPython)가 함께 쓴다.

실제 기기에서 확인한 동작만 흉내 낸다 (2026-11-28):
  - post(url, data={...})  -> TypeError: object with buffer protocol required
  - post(url, data="a=b", headers={"Content-Type": "application/x-www-form-urlencoded"}) -> 정상
  - r.headers는 dict이고 키는 서버가 보낸 이름 그대로다
  - r.content는 bytes이고 본문은 이때 읽힌다. 바이너리 본문에 r.text를 쓰면 UnicodeError
    (api.spotify.com은 소문자, i.scdn.co는 Content-Length처럼 대소문자 섞임. 2026-11-28 확인)

사용: sys.modules["requests2"] = FakeRequests2(routes)
  routes: {("POST", "https://host/path"): (status, text, headers), ...}  (쿼리는 빼고 적는다)
          text 자리에 bytes를 넣으면 바이너리 응답(이미지)이다.
"""
import json as _json


class Response:
    def __init__(self, status_code=200, text="", headers=None):
        self.status_code = status_code
        self._body = text
        self.content_read = False
        self.headers = dict(headers or {})   # 키를 바꾸지 않는다(기기와 같게)
        self.closed = False

    @property
    def text(self):
        if isinstance(self._body, bytes):
            try:
                return self._body.decode("utf-8")
            except Exception:
                raise UnicodeError("binary body")
        return self._body

    @property
    def content(self):
        self.content_read = True
        b = self._body
        return b if isinstance(b, bytes) else b.encode("utf-8")

    def json(self):
        return _json.loads(self.text)

    def close(self):
        self.closed = True


class FakeRequests2:
    def __init__(self, routes=None):
        self.routes = routes or {}
        self.calls = []
        self.responses = []

    def request(self, method, url, data=None, json=None, headers=None):
        if isinstance(data, dict):
            # 기기 requests2/__init__.py line 139와 같은 오류
            raise TypeError("object with buffer protocol required")
        self.calls.append((method, url, data, dict(headers or {})))
        r = self.routes.get((method, url.split("?")[0]), (404, "", {}))
        if callable(r):
            r = r(method, url, data, headers)
        resp = Response(r[0], r[1], r[2] if len(r) > 2 else None)
        self.responses.append(resp)
        return resp

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

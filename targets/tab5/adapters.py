# Tab5 어댑터: HTTP와 파일 저장.
# HTTP 모듈은 처음 요청할 때 고른다(import 시점에는 불러오지 않는다).
# 그래서 fake 소스는 HTTP 모듈이 없어도 동작한다.
import json

# 시도 순서. requests2는 UiFlow2 문서에 있는 모듈이다.
HTTP_MODULES = ("requests2", "urequests", "requests")
MSG_NO_HTTP = "HTTP 모듈 없음"

_SAFE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~"

_http = {"lib": None, "name": None, "log": None}


def _reset():
    # 테스트용: 고른 모듈과 로그 함수를 잊는다
    _http["lib"] = None
    _http["name"] = None
    _http["log"] = None


def set_log(fn):
    # 요청마다 "[http] GET host/path -> 200" 한 줄. 헤더, 본문, 쿼리는 찍지 않는다(토큰 보호).
    _http["log"] = fn


def _log(msg):
    fn = _http["log"]
    if fn:
        try:
            fn(msg)
        except Exception:
            pass


def http_lib():
    if _http["lib"] is not None:
        return _http["lib"], _http["name"]
    for name in HTTP_MODULES:
        try:
            lib = __import__(name)
        except ImportError:
            continue
        _http["lib"] = lib
        _http["name"] = name
        print("[http] " + name)
        return lib, name
    raise Exception(MSG_NO_HTTP)


def _quote(s):
    out = []
    for b in str(s).encode("utf-8"):
        c = chr(b)
        if c in _SAFE:
            out.append(c)
        elif c == " ":
            out.append("+")
        else:
            out.append("%%%02X" % b)
    return "".join(out)


def form_encode(data):
    # application/x-www-form-urlencoded. MicroPython에는 urllib.parse가 없을 수 있어 직접 만든다.
    return "&".join(_quote(k) + "=" + _quote(data[k]) for k in data)


def _lower_headers(r):
    # requests2는 소문자 키 dict(기기 확인), CPython requests는 대소문자 무관 dict.
    # 어느 쪽이든 소문자 키 dict로 맞춰 돌려준다.
    h = getattr(r, "headers", None) or {}
    return {str(k).lower(): v for k, v in h.items()}


def _finish(r):
    try:
        return r.status_code, r.text, _lower_headers(r)
    finally:
        r.close()


def _call(method, fn, url, data=None, headers=None):
    short = url.split("?")[0]
    try:
        if data is None:
            r = fn(url, headers=headers)
        else:
            r = fn(url, data=data, headers=headers)
    except Exception as e:
        # 인증서 문제, DNS, 연결 끊김 등은 여기서 예외 이름으로 보인다
        _log("[http] %s %s 실패: %s %s" % (method, short, type(e).__name__, str(e)[:80]))
        raise
    res = _finish(r)
    _log("[http] %s %s -> %s" % (method, short, res[0]))
    return res


def http_get(url, headers=None):
    lib, _name = http_lib()
    return _call("GET", lib.get, url, headers=headers or {})


def http_post(url, data=None, headers=None):
    lib, _name = http_lib()
    hdrs = {}
    if headers:
        hdrs.update(headers)
    if isinstance(data, dict):
        # requests2(UiFlow2 V2.5.5)에 dict를 넘기면 문서와 달리
        # "TypeError: object with buffer protocol required"가 난다(기기 확인).
        # 직접 URL 인코딩한 문자열을 넘기면 서버가 form으로 정상 수신한다(기기 확인).
        # 모든 HTTP 모듈에 같은 방식(str 본문 + form Content-Type)을 쓴다.
        body = form_encode(data)
        for k in list(hdrs):
            if k.lower() == "content-type":
                del hdrs[k]
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    else:
        body = data or ""
    return _call("POST", lib.post, url, data=body, headers=hdrs)


def store_read(path):
    try:
        with open(path, "r") as f:
            return json.loads(f.read())
    except Exception:
        return {}


def store_write(path, data):
    with open(path, "w") as f:
        f.write(json.dumps(data))

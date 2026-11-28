import json
from core.sources.base import Source
from core.model import make
from core.engine import RateLimited, AuthExpired

TOKEN_URL = "https://accounts.spotify.com/api/token"
API_URL = "https://api.spotify.com/v1/me/player/currently-playing?locale=ko-KR"


class SpotifySource(Source):
    id = "spotify"
    auth_kind = "oauth"

    def __init__(self, http, store_read, store_write, secrets_path="secrets/spotify.json",
                 clock=None, art_px=None):
        self._http = http
        self._clock = clock   # 있으면 fetched_at을 응답을 받은 시각으로 찍는다
        self._art_px = art_px  # 앨범 이미지 선호 너비(px). 없으면 가장 큰 것
        self._store_read = store_read
        self._store_write = store_write
        self._secrets_path = secrets_path
        self._token = None
        self._last_http_status = None
        self._last_retry_after = None

    def is_ready(self):
        data = self._store_read(self._secrets_path)
        return bool(data.get("refresh_token"))

    def fetch(self, now):
        self._last_retry_after = None
        if not self._token:
            self.refresh_auth()

        status, body, headers = self._http["get"](
            API_URL,
            headers={"Authorization": f"Bearer {self._token}"},
        )
        self._last_http_status = status

        if status == 401:
            self.refresh_auth()
            status, body, headers = self._http["get"](
                API_URL,
                headers={"Authorization": f"Bearer {self._token}"},
            )
            self._last_http_status = status

        # progress_ms는 응답 시점의 값이다. 엔진의 now는 요청(토큰 갱신 포함) 전이라
        # 기기에서는 1~2초 이르다.
        if self._clock:
            now = self._clock()

        if status == 204:
            return make(self.id, "idle", fetched_at=now)

        if status == 429:
            ra = _header(headers, "retry-after")
            wait = int(ra) if ra else 30
            self._last_retry_after = wait
            raise RateLimited(wait)

        if status != 200:
            raise Exception(f"spotify {status}")

        return _parse(body, self.id, now, self._art_px)

    def refresh_auth(self):
        data = self._store_read(self._secrets_path)
        status, body, _headers = self._http["post"](
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": data.get("refresh_token", ""),
                "client_id": data.get("client_id", ""),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if status != 200:
            # refresh token 만료·취소: 400 + {"error": "invalid_grant"}. 재시도해도 안 되니
            # 엔진이 조회를 멈추게 한다. 응답 본문(설명 문구 등)은 예외에 넣지 않는다.
            if status == 400 and _error_code(body) == "invalid_grant":
                raise AuthExpired("invalid_grant")
            raise Exception(f"token refresh {status}")

        resp = json.loads(body)
        self._token = resp["access_token"]

        if "refresh_token" in resp:
            data["refresh_token"] = resp["refresh_token"]
            self._store_write(self._secrets_path, data)


def _error_code(body):
    # 토큰 엔드포인트 오류 본문의 "error" 값. JSON이 아니면 None
    try:
        d = json.loads(body)
        if isinstance(d, dict):
            e = d.get("error")
            return e if isinstance(e, str) else None
    except Exception:
        pass
    return None


def _header(headers, name):
    # 대소문자 구분 없이 헤더 값을 찾는다. 어댑터마다 키 모양이 다를 수 있다
    # (requests2: 소문자 dict, CPython requests: 대소문자 무관 dict, 가짜 HTTP: 아무 모양).
    if not headers:
        return None
    v = headers.get(name)
    if v is not None:
        return v
    name = name.lower()
    for k in headers:
        if str(k).lower() == name:
            return headers[k]
    return None


def pick_image(images, want=None):
    # album.images 중 하나의 url. 순서는 보장되지 않으니 width로 고른다.
    # want가 있으면 width >= want 중 가장 작은 것, 없으면(또는 그런 게 없으면) 가장 큰 것.
    best = None
    best_w = -1
    fit = None
    fit_w = 0
    for im in images or []:
        url = im.get("url")
        if not url:
            continue
        w = im.get("width") or 0
        if w > best_w:
            best, best_w = url, w
        if want and w >= want and (fit is None or w < fit_w):
            fit, fit_w = url, w
    return fit or best or ""


def _parse(body, source_id, now, art_px=None):
    try:
        d = json.loads(body)
        item = d.get("item")
        if not item:
            return make(source_id, "idle", fetched_at=now)
        artists = item.get("artists") or [{}]
        album = item.get("album") or {}
        return make(
            source=source_id,
            state="playing" if d.get("is_playing") else "paused",
            track_id=item.get("id", ""),
            title=item.get("name", ""),
            artist=", ".join(a.get("name", "") for a in artists),
            album=album.get("name", ""),
            art_url=pick_image(album.get("images"), art_px),
            progress_ms=d.get("progress_ms", 0),
            duration_ms=item.get("duration_ms", 0),
            fetched_at=now,
        )
    except Exception as e:
        raise Exception(f"parse: {e}")

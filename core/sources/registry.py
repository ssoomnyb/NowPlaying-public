# 이름으로 음악 소스를 고른다. 쓰는 소스만 함수 안에서 import한다(기기 메모리 절약).
#
# deps(dict)에 들어갈 수 있는 어댑터:
#   clock        -> 현재 시각(초)을 돌려주는 함수
#   http         -> {"get": fn, "post": fn}
#   store_read   -> fn(path) -> dict
#   store_write  -> fn(path, dict)
#   secrets_path -> 토큰 파일 경로(선택)
#   art_px       -> 앨범 이미지 선호 너비(선택, 없으면 가장 큰 것)

NAMES = ("fake", "spotify")


def _need(deps, key, name):
    if key not in deps or deps[key] is None:
        raise Exception("소스 " + name + "에 필요한 어댑터 없음: " + key)
    return deps[key]


def load_source(name, deps):
    if name == "fake":
        from core.sources.fake import FakeSource
        return FakeSource(_need(deps, "clock", name))
    if name == "spotify":
        from core.sources.spotify import SpotifySource
        http = _need(deps, "http", name)
        sr = _need(deps, "store_read", name)
        sw = _need(deps, "store_write", name)
        path = deps.get("secrets_path") or "secrets/spotify.json"
        return SpotifySource(http, sr, sw, secrets_path=path, clock=deps.get("clock"),
                             art_px=deps.get("art_px"))
    raise Exception("알 수 없는 소스: " + str(name))

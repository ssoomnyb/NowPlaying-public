import json
import requests as _requests


def http_get(url, headers=None):
    r = _requests.get(url, headers=headers or {}, timeout=10)
    return r.status_code, r.text, {k.lower(): v for k, v in r.headers.items()}


def http_post(url, data=None, headers=None):
    r = _requests.post(url, data=data or {}, headers=headers or {}, timeout=10)
    return r.status_code, r.text, {k.lower(): v for k, v in r.headers.items()}


def store_read(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.loads(f.read())
    except Exception:
        return {}


def store_write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2))

import json

try:
    import urequests as _req
except ImportError:
    import requests as _req


def http_get(url, headers=None):
    r = _req.get(url, headers=headers or {})
    status, text = r.status_code, r.text
    hdrs = {k.lower(): v for k, v in r.headers.items()} if hasattr(r, 'headers') else {}
    r.close()
    return status, text, hdrs


def http_post(url, data=None, headers=None):
    hdrs = {"Content-Type": "application/x-www-form-urlencoded"}
    if headers:
        hdrs.update(headers)
    if isinstance(data, dict):
        body = "&".join(f"{k}={v}" for k, v in data.items()).encode()
    else:
        body = data or b""
    r = _req.post(url, data=body, headers=hdrs)
    status, text = r.status_code, r.text
    resp_hdrs = {k.lower(): v for k, v in r.headers.items()} if hasattr(r, 'headers') else {}
    r.close()
    return status, text, resp_hdrs


def store_read(path):
    try:
        with open(path, "r") as f:
            return json.loads(f.read())
    except Exception:
        return {}


def store_write(path, data):
    with open(path, "w") as f:
        f.write(json.dumps(data))

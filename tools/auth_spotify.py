"""
PKCE OAuth flow for Spotify.
Run once on PC to get a refresh token, then save to secrets/spotify.json.

Usage:
    python tools/auth_spotify.py
"""
import base64
import hashlib
import http.server
import json
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser

import requests

SECRETS_FILE = "secrets/spotify.json"

SCOPES = (
    "user-read-currently-playing "
    "user-read-playback-state"
)


def _make_pkce():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    return verifier, challenge


def _read_config():
    with open(SECRETS_FILE, encoding="utf-8") as f:
        return json.load(f)


def main():
    os.makedirs("secrets", exist_ok=True)

    config = _read_config()

    client_id = config["client_id"]
    redirect_uri = config["redirect_uri"]

    parsed_uri = urllib.parse.urlparse(redirect_uri)
    host = parsed_uri.hostname
    port = parsed_uri.port

    verifier, challenge = _make_pkce()

    code_box = []

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            params = urllib.parse.parse_qs(
                urllib.parse.urlparse(self.path).query
            )
            if "code" in params:
                code_box.append(params["code"][0])

            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(
                b"<html><body><p>OK. You can close this tab.</p></body></html>"
            )

        def log_message(self, *_):
            pass

    server = http.server.HTTPServer((host, port), _Handler)
    threading.Thread(
        target=server.serve_forever,
        daemon=True
    ).start()

    auth_url = (
        "https://accounts.spotify.com/authorize"
        f"?client_id={client_id}"
        "&response_type=code"
        f"&redirect_uri={urllib.parse.quote(redirect_uri, safe='')}"
        f"&scope={urllib.parse.quote(SCOPES, safe='')}"
        f"&code_challenge={challenge}"
        "&code_challenge_method=S256"
    )

    print("Opening browser for Spotify login…")
    webbrowser.open(auth_url)

    while not code_box:
        time.sleep(0.2)

    server.shutdown()

    r = requests.post(
        "https://accounts.spotify.com/api/token",
        data={
            "grant_type": "authorization_code",
            "code": code_box[0],
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
        },
        timeout=15,
    )

    if r.status_code != 200:
        print(f"Token request failed: {r.status_code}")
        return

    tokens = r.json()

    try:
        with open(SECRETS_FILE, encoding="utf-8") as f:
            data = json.loads(f.read())
    except Exception:
        data = {}

    data["client_id"] = client_id
    data["refresh_token"] = tokens["refresh_token"]

    with open(SECRETS_FILE, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2))

    print(f"Saved to {SECRETS_FILE}. Run the hub with --source spotify.")


if __name__ == "__main__":
    main()
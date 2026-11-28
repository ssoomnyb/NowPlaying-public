"""tools/_mpremote.ps1 (재시도), tools/upload_tab5_config.ps1 (config.json) 확인.

실제 기기와 secrets\\는 쓰지 않는다. 가짜 python(.cmd)과 가짜 토큰 파일만 쓴다.
"""
import json
import os
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
PS = shutil.which("powershell") or shutil.which("pwsh")

pytestmark = pytest.mark.skipif(PS is None or os.name != "nt", reason="Windows PowerShell 필요")

# targets/tab5/app.py와 core/sources/spotify.py가 읽는 키
CONFIG_KEYS = ["source", "ssid", "password", "client_id", "refresh_token", "secrets_path", "debug"]

FAKE_CID = "CID_FAKE_123"
FAKE_RT = "RT_FAKE+/=xyz"
FAKE_SSID = "아이폰 핫스팟"
FAKE_PW = "pw_FAKE_9876"


def _ps(command, env=None, timeout=60):
    # PowerShell 5.1은 파이프 출력을 OEM 코드페이지(cp949)로 쓰므로 UTF-8로 맞춘다
    command = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; " + command
    p = subprocess.run(
        [PS, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True, timeout=timeout, cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
    )
    out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    return p.returncode, out


def _write_cmd(path, body):
    path.write_bytes(("@echo off\r\n" + body.replace("\n", "\r\n")).encode("ascii"))
    return path


# ---- _mpremote.ps1: "could not enter raw repl"이면 한 번 재시도 ----

def _invoke(fake, extra=""):
    cmd = (". '%s'; $c = Invoke-Mpremote -Python '%s' -Arguments @('-m','mpremote','connect','COM9','resume','ls') "
           "-RetryDelaySec 0 %s; exit $c" % (TOOLS / "_mpremote.ps1", fake, extra))
    return _ps(cmd)


def test_retry_once_on_raw_repl_error(tmp_path):
    counter = tmp_path / "count.txt"
    fake = _write_cmd(tmp_path / "fakepy.cmd",
                      'echo x>> "%s"\n'
                      'if exist "%s.ok" (echo ok & exit /b 0)\n'
                      'type nul > "%s.ok"\n'
                      'echo mpremote: could not enter raw repl 1>&2\n'
                      'exit /b 1\n' % (counter, counter, counter))
    code, out = _invoke(fake)
    assert code == 0, out
    assert len(counter.read_text().split()) == 2
    assert "한 번 더 시도" in out


def test_no_retry_on_other_error(tmp_path):
    counter = tmp_path / "count.txt"
    fake = _write_cmd(tmp_path / "fakepy.cmd",
                      'echo x>> "%s"\necho mpremote: no device found 1>&2\nexit /b 1\n' % counter)
    code, out = _invoke(fake)
    assert code == 1
    assert len(counter.read_text().split()) == 1
    assert "no device found" in out


def test_gives_up_after_second_raw_repl_error(tmp_path):
    counter = tmp_path / "count.txt"
    fake = _write_cmd(tmp_path / "fakepy.cmd",
                      'echo x>> "%s"\necho could not enter raw repl 1>&2\nexit /b 1\n' % counter)
    code, _out = _invoke(fake)
    assert code == 1
    assert len(counter.read_text().split()) == 2


# ---- upload_tab5_config.ps1 ----

def _secrets(tmp_path, data=None):
    p = tmp_path / "spotify.json"
    p.write_text(json.dumps(data if data is not None else
                            {"client_id": FAKE_CID, "refresh_token": FAKE_RT, "extra": "x"}, indent=2),
                 encoding="utf-8")
    return p


def _upload(tmp_path, secrets, extra=""):
    capture = tmp_path / "captured.json"
    fake = _write_cmd(tmp_path / "fakepy.cmd",
                      'copy /y "%~8" "%CAPTURE%" >nul\n'
                      'echo %~8> "%CAPTURE%.path"\n'
                      'echo %*> "%CAPTURE%.args"\n'
                      'echo cp %~8 %~9\n'
                      'exit /b 0\n')
    env = dict(os.environ, CAPTURE=str(capture))
    # 매개변수 검증 오류(ValidateRange 등)는 $LASTEXITCODE를 바꾸지 않으므로 catch로 1을 돌려준다
    cmd = ("try { & '%s' -Port COM9 -SecretsPath '%s' -Python '%s' %s } catch { Write-Host $_; exit 1 }; exit $LASTEXITCODE"
           % (TOOLS / "upload_tab5_config.ps1", secrets, fake, extra))
    code, out = _ps(cmd, env=env)
    return code, out, capture


def _assert_no_values(out):
    for v in (FAKE_CID, FAKE_RT, FAKE_PW, "pw_FAKE"):
        assert v not in out, v


def test_config_dry_run_prints_keys_only(tmp_path):
    code, out, capture = _upload(tmp_path, _secrets(tmp_path), "-DryRun")
    assert code == 0, out
    assert "config.json 키: " + ", ".join(CONFIG_KEYS) in out
    assert "DryRun" in out
    assert not capture.exists()   # 업로드(가짜 python 호출) 없음
    _assert_no_values(out)


def test_config_missing_key_names_only(tmp_path):
    code, out, _ = _upload(tmp_path, _secrets(tmp_path, {"client_id": FAKE_CID}), "-DryRun")
    assert code != 0
    assert "refresh_token" in out
    _assert_no_values(out)


def test_config_missing_file(tmp_path):
    code, out, _ = _upload(tmp_path, tmp_path / "nope.json", "-DryRun")
    assert code != 0
    assert "auth_spotify.py" in out


def test_config_upload_writes_expected_json(tmp_path):
    extra = ("-Ssid '%s' -Password (ConvertTo-SecureString '%s' -AsPlainText -Force)" % (FAKE_SSID, FAKE_PW))
    code, out, capture = _upload(tmp_path, _secrets(tmp_path), extra)
    assert code == 0, out
    assert "업로드 완료" in out
    _assert_no_values(out)

    raw = capture.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")   # BOM 없음
    cfg = json.loads(raw.decode("utf-8"))
    assert list(cfg.keys()) == CONFIG_KEYS
    assert cfg == {
        "source": "spotify", "ssid": FAKE_SSID, "password": FAKE_PW,
        "client_id": FAKE_CID, "refresh_token": FAKE_RT,
        "secrets_path": "/flash/config.json", "debug": True,
    }
    # 임시 파일은 지워졌다
    tmp_file = pathlib.Path((tmp_path / "captured.json.path").read_text().strip())
    assert not tmp_file.exists()
    # mpremote 인자: resume, fs cp, :/flash/config.json
    args = (tmp_path / "captured.json.args").read_text()
    assert "-m mpremote connect COM9 resume fs cp " in args
    assert args.strip().endswith(":/flash/config.json")


def test_config_no_debug_switch(tmp_path):
    extra = ("-NoDebug -Ssid 'x' -Password (ConvertTo-SecureString '%s' -AsPlainText -Force)" % FAKE_PW)
    code, out, capture = _upload(tmp_path, _secrets(tmp_path), extra)
    assert code == 0, out
    assert json.loads(capture.read_text(encoding="utf-8"))["debug"] is False


def test_config_art_px_dry_run_lists_key(tmp_path):
    code, out, capture = _upload(tmp_path, _secrets(tmp_path), "-ArtPx 640 -DryRun")
    assert code == 0, out
    assert "config.json 키: " + ", ".join(CONFIG_KEYS + ["art_px"]) in out
    assert "art_px: 640" in out
    assert not capture.exists()
    _assert_no_values(out)


def test_config_art_px_written(tmp_path):
    extra = ("-ArtPx 640 -Ssid 'x' -Password (ConvertTo-SecureString '%s' -AsPlainText -Force)" % FAKE_PW)
    code, out, capture = _upload(tmp_path, _secrets(tmp_path), extra)
    assert code == 0, out
    cfg = json.loads(capture.read_text(encoding="utf-8"))
    assert list(cfg.keys()) == CONFIG_KEYS + ["art_px"]
    assert cfg["art_px"] == 640


def test_config_art_px_out_of_range(tmp_path):
    code, _out, capture = _upload(tmp_path, _secrets(tmp_path), "-ArtPx 2000 -DryRun")
    assert code != 0
    assert not capture.exists()


# ---- 스크립트가 만드는 config.json을 Tab5 앱이 그대로 쓰는지 ----

def test_tab5_app_reads_uploaded_config_keys():
    """스크립트 출력과 같은 키의 config로 spotify 소스가 토큰을 읽고, 갱신 토큰을 config.json에 다시 쓴다."""
    from targets.tab5 import app
    from tests.fake_lcd import FakeLcd

    files = {app.CONFIG_PATH: {
        "source": "spotify", "ssid": FAKE_SSID, "password": FAKE_PW,
        "client_id": FAKE_CID, "refresh_token": FAKE_RT,
        "secrets_path": "/flash/config.json", "debug": True,
    }}
    posts, wifi = [], []

    def post(url, data=None, headers=None):
        posts.append(dict(data))
        return 200, json.dumps({"access_token": "AT_FAKE", "refresh_token": "RT_NEW"}), {}

    def get(url, headers=None):
        return 204, "", {}

    env = {
        "lcd": FakeLcd(),
        "http": {"get": get, "post": post},
        "store_read": lambda p: dict(files.get(p, {})),
        "store_write": lambda p, d: files.__setitem__(p, dict(d)),
        "clock": lambda: 1000,
        "connect_wifi": lambda s, p: wifi.append((s, p)) or True,
        "loop": lambda engine, renderer, art=None: engine.tick(),
    }
    assert app.run(None, env) is not None
    assert wifi == [(FAKE_SSID, FAKE_PW)]
    assert posts[0]["client_id"] == FAKE_CID and posts[0]["refresh_token"] == FAKE_RT
    saved = files[app.CONFIG_PATH]
    assert saved["refresh_token"] == "RT_NEW"
    assert saved["ssid"] == FAKE_SSID and saved["password"] == FAKE_PW   # 다른 키는 그대로
    assert list(saved.keys()) == CONFIG_KEYS


# ---- run_tab5.ps1: 기기 메모리의 옛 모듈을 지우고 run() ----

def test_run_tab5_dry_run_purges_modules_before_run():
    code, out = _ps("& '%s' -Port COM9 -DryRun; exit $LASTEXITCODE" % (TOOLS / "run_tab5.ps1"))
    assert code == 0, out
    line = [l for l in out.splitlines() if l.startswith("CMD ")][0]
    assert "-m mpremote connect COM9 resume exec " in line
    py = line.split(' exec "', 1)[1].rsplit('"', 1)[0]
    assert '"' not in py
    purge, run_part = py.split("; from ", 1)
    assert run_part == "targets.tab5.app import run; run()"
    # 지우는 코드를 실제로 돌려서 core.*, targets.*만 빠지는지 본다
    import sys
    import targets.tab5.app   # noqa: F401
    import core.engine        # noqa: F401
    saved = dict(sys.modules)
    try:
        exec(purge, {})
        assert not [k for k in sys.modules if k.split(".")[0] in ("core", "targets")]
        assert "json" in sys.modules and "pytest" in sys.modules
    finally:
        sys.modules.clear()
        sys.modules.update(saved)

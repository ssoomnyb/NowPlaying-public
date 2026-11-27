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

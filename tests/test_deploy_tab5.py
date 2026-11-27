"""deploy_tab5.ps1 -DryRun 출력이 기기 import 경로와 맞는지 확인한다.

-DryRun은 mpremote를 부르기 전에 끝나므로 기기에 아무것도 올리지 않는다.
PowerShell이 없는 환경에서는 건너뛴다.
"""
import ast
import pathlib
import re
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "deploy_tab5.ps1"
PS = shutil.which("powershell") or shutil.which("pwsh")

pytestmark = pytest.mark.skipif(PS is None, reason="PowerShell 없음")

FORBIDDEN = ("targets/pc", "web/", "tools/", "tests/", "secrets", "lab/", "config", "__pycache__")


def _dry_run_text(*extra):
    p = subprocess.run(
        [PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
         "-Port", "COM9", "-DryRun"] + list(extra),
        capture_output=True, timeout=120,
    )
    assert p.returncode == 0, p.stderr.decode("latin-1")
    return p.stdout.decode("latin-1")   # 경로와 명령은 ASCII


def _dry_run(device_root=None):
    text = _dry_run_text(*(["-DeviceRoot", device_root] if device_root else []))
    pairs = re.findall(r"^\s+(\S+) -> :(\S+)\s*$", text, re.M)
    return {local.replace("\\", "/"): remote for local, remote in pairs}


def _cmd_lines(text):
    # "CMD ..." 한 명령은 " +" 로 끝나는 줄로 이어진다
    cmds, cur = [], None
    for line in text.splitlines():
        if line.startswith("CMD "):
            cur = line[4:]
            cmds.append(cur)
        elif cur is not None and line.startswith("    "):
            cmds[-1] += " " + line.strip()
    return [c.replace(" + ", " + ") for c in cmds]


def _expected():
    exp = {}
    for p in sorted((ROOT / "core").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        rel = p.relative_to(ROOT).as_posix()
        exp[rel] = rel
    exp["targets/__init__.py"] = "targets/__init__.py"
    for p in sorted((ROOT / "targets" / "tab5").glob("*.py")):
        rel = p.relative_to(ROOT).as_posix()
        exp[rel] = "main.py" if p.name == "boot_main.py" else rel
    return exp


def _imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):   # 함수 안의 지연 import도 포함
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name, []
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module, [a.name for a in node.names]


def _resolvable(module, device_files):
    base = module.replace(".", "/")
    return base + ".py" in device_files or base + "/__init__.py" in device_files


@pytest.mark.parametrize("device_root, prefix", [("/", "/"), ("/flash", "/flash/")])
def test_dry_run_file_list(device_root, prefix):
    got = _dry_run(device_root)
    exp = {k: prefix + v for k, v in _expected().items()}
    assert got == exp


def test_default_device_root_is_flash():
    got = _dry_run()
    assert got["targets/tab5/boot_main.py"] == "/flash/main.py"
    assert all(r.startswith("/flash/") for r in got.values())


def test_dry_run_commands_use_python_m_mpremote_with_resume():
    cmds = _cmd_lines(_dry_run_text())
    assert len(cmds) == 1   # -Reset 없으면 업로드 명령 하나뿐
    for c in cmds:
        assert c.startswith("python -m mpremote connect COM9 resume ")
    assert " reset" not in cmds[0]


def test_reset_only_with_switch():
    cmds = _cmd_lines(_dry_run_text("-Reset"))
    assert len(cmds) == 2
    assert cmds[1] == "python -m mpremote connect COM9 resume reset"


def test_dry_run_cp_args_match_file_list():
    text = _dry_run_text()
    listed = {r for r in _dry_run().values()}
    upload = _cmd_lines(text)[0]
    cps = re.findall(r"\+ cp (\S+) :(\S+)", upload)
    assert {remote for _local, remote in cps} == listed
    for local, _remote in cps:
        assert pathlib.Path(local).is_file()


def test_mkdir_code_has_no_double_quotes_or_newlines():
    upload = _cmd_lines(_dry_run_text())[0]
    m = re.search(r' exec "(.*?)" \+', upload)
    assert m, upload
    code = m.group(1)
    assert '"' not in code and "\n" not in code
    assert code.startswith("import os; ")
    for d in ("/flash/core", "/flash/core/sources", "/flash/targets", "/flash/targets/tab5"):
        assert "'" + d + "'" in code


def test_script_has_single_utf8_bom():
    # Windows PowerShell 5.1은 BOM 없는 UTF-8을 ANSI로 읽어 한글이 깨진다
    head = SCRIPT.read_bytes()[:6]
    assert head[:3] == b"\xef\xbb\xbf" and head[3:6] != b"\xef\xbb\xbf"


def test_dry_run_excludes_forbidden_paths():
    got = _dry_run("/")
    for local, remote in got.items():
        for bad in FORBIDDEN:
            assert bad not in local and bad not in remote, (local, remote)


def test_device_imports_resolve():
    got = _dry_run("/")
    device_files = {r[1:] for r in got.values()}   # 앞의 "/" 제거
    # 패키지마다 __init__.py가 있어야 한다
    for f in device_files:
        parts = f.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            assert "/".join(parts[:i]) + "/__init__.py" in device_files, f
    # 올라간 파일이 import하는 core.* / targets.* 가 기기에 모두 있어야 한다
    for local in got:
        for module, names in _imports(ROOT / local):
            if not module.split(".")[0] in ("core", "targets"):
                continue
            assert _resolvable(module, device_files), (local, module)
            for n in names:
                sub = module + "." + n
                if (ROOT / (sub.replace(".", "/") + ".py")).exists():
                    assert _resolvable(sub, device_files), (local, sub)

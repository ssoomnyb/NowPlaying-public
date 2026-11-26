# Tab5에 core/와 targets/tab5/를 저장소와 같은 경로로 올린다 (mpremote 사용).
# 준비: pip install mpremote
#
# 사용:
#   .\tools\deploy_tab5.ps1 -Port COM3                 # 기본 DeviceRoot("/") 사용
#   .\tools\deploy_tab5.ps1 -Port COM3 -DeviceRoot /flash
#   .\tools\deploy_tab5.ps1 -Port COM3 -DryRun         # 올리지 않고 할 일만 출력
#
# DeviceRoot: 기기에서 코드를 둘 폴더. sys.path에 들어 있는 위치여야
#   "from targets.tab5.app import run"이 된다. UiFlow2에서 "/"인지 "/flash"인지는
#   확인하지 않았다. 먼저 아래 명령 결과를 보고 정한다.
#     mpremote connect COM3 exec "import sys, os; print(sys.path); print(os.getcwd()); print(os.listdir('/'))"
#
# 올리는 것:  core/**/*.py, targets/__init__.py, targets/tab5/*.py
#            targets/tab5/boot_main.py -> <DeviceRoot>/main.py
# 올리지 않는 것: targets/pc/, web/, tools/, tests/, secrets/, lab/, __pycache__

param(
    [string]$Port = "auto",
    [string]$DeviceRoot = "/",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
$root = $DeviceRoot.TrimEnd("/")   # "/" -> "", "/flash" -> "/flash"

function Get-Remote([string]$rel) {
    return ":" + $root + "/" + ($rel -replace "\\", "/")
}

# 올릴 파일: 로컬 상대 경로 -> 기기 상대 경로
$files = [ordered]@{}
Get-ChildItem -Path (Join-Path $repo "core") -Recurse -Filter *.py |
    Where-Object { $_.FullName -notmatch "\\__pycache__\\" } |
    Sort-Object FullName |
    ForEach-Object { $rel = $_.FullName.Substring($repo.Length + 1); $files[$rel] = $rel }
$files["targets\__init__.py"] = "targets\__init__.py"
Get-ChildItem -Path (Join-Path $repo "targets\tab5") -Filter *.py |
    Where-Object { $_.Name -ne "boot_main.py" } |
    Sort-Object Name |
    ForEach-Object { $rel = $_.FullName.Substring($repo.Length + 1); $files[$rel] = $rel }
$files["targets\tab5\boot_main.py"] = "main.py"

# 만들 폴더 (상위부터)
$dirs = @("core", "core/sources", "targets", "targets/tab5") | ForEach-Object { "$root/$_" }

# MicroPython에는 os.makedirs가 없어서 하나씩 만들고, 이미 있으면 넘어간다
$dirList = ($dirs | ForEach-Object { "'" + $_ + "'" }) -join ","
$mkdirCode = "import os`nfor d in [$dirList]:`n try:`n  os.mkdir(d)`n except OSError:`n  pass"

# mpremote 명령을 "+"로 이어서 한 번만 연결한다
$cmd = @("connect", $Port, "exec", $mkdirCode)
foreach ($k in $files.Keys) {
    $cmd += @("+", "cp", (Join-Path $repo $k), (Get-Remote $files[$k]))
}

Write-Host "=== Tab5 배포 (port=$Port, DeviceRoot=$DeviceRoot) ==="
Write-Host "폴더: $($dirs -join ', ')"
foreach ($k in $files.Keys) { Write-Host ("  {0} -> {1}" -f $k, (Get-Remote $files[$k])) }

if ($DryRun) {
    Write-Host "=== DryRun: 올리지 않음 ==="
    exit 0
}

& mpremote @cmd
if ($LASTEXITCODE -ne 0) { Write-Error "업로드 실패 (mpremote exit $LASTEXITCODE)"; exit 1 }

Write-Host "=== 완료. 기기를 리셋합니다 ==="
mpremote connect $Port reset

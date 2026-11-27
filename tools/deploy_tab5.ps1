# Tab5에 core/와 targets/tab5/를 저장소와 같은 경로로 올린다 (mpremote 사용).
# 준비: python -m pip install mpremote   (venv를 켠 상태라면 그 python)
#
# 사용:
#   .\tools\deploy_tab5.ps1 -Port COM4 -DryRun      # 올리지 않고 할 일과 mpremote 인자만 출력
#   .\tools\deploy_tab5.ps1 -Port COM4              # 올리기 (리셋하지 않음)
#   .\tools\deploy_tab5.ps1 -Port COM4 -Reset       # 올린 뒤 기기 리셋
#
# 기기에서 확인한 사실 (UiFlow2 V2.5.5, MicroPython v1.27.0):
#   - cwd는 /flash, / 아래에는 flash와 system만 있다.
#     sys.path = ['', '.frozen', '/lib', '/system', '/flash/libs']  -> DeviceRoot 기본값 /flash
#   - mpremote가 기본으로 소프트 리셋을 하면 UiFlow2가 재부팅되면서 "could not enter raw repl"이 난다.
#     그래서 모든 호출에 "resume"을 붙인다.
#       python -m mpremote connect COM4 resume exec "import sys, os; print(sys.path); print(os.getcwd())"
#   - /flash/boot.py는 UiFlow2 파일이라 건드리지 않는다. /flash/main.py는 이 스크립트가 덮어쓴다.
#
# 올리는 것:  core/**/*.py, targets/__init__.py, targets/tab5/*.py
#            targets/tab5/boot_main.py -> <DeviceRoot>/main.py
# 올리지 않는 것: targets/pc/, web/, tools/, tests/, secrets/, lab/, __pycache__

param(
    [string]$Port = "auto",
    [string]$DeviceRoot = "/flash",
    [string]$Python = "python",
    [switch]$Reset,
    [switch]$DryRun,
    [int]$RetryDelaySec = 5   # 첫 접속이 "could not enter raw repl"이면 이만큼 기다렸다가 한 번 재시도
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_mpremote.ps1")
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

# MicroPython에는 os.makedirs가 없어서 하나씩 만들고, 이미 있으면 넘어간다.
# PowerShell 5.1이 네이티브 인자에 큰따옴표와 줄바꿈을 넣을 때 생기는 문제를 피하려고
# 작은따옴표만 쓰는 한 줄 코드로 만든다.
$dirList = ($dirs | ForEach-Object { "'" + $_ + "'" }) -join ","
$mkdirCode = 'import os; [os.mkdir(d) for d in [' + $dirList + "] if d[d.rfind('/')+1:] not in os.listdir(d[:d.rfind('/')] or '/')]"

# mpremote 명령을 "+"로 이어서 한 번만 연결한다. resume: 연결할 때 소프트 리셋하지 않음
$base = @("-m", "mpremote", "connect", $Port, "resume")
$upload = $base + @("exec", $mkdirCode)
foreach ($k in $files.Keys) {
    $upload += @("+", "cp", (Join-Path $repo $k), (Get-Remote $files[$k]))
}
$resetCmd = $base + @("reset")

function Format-Args([string[]]$a) {
    # 보기용: 공백이 있는 인자만 큰따옴표로 감싸고, "+" 앞에서 줄을 나눈다
    $parts = $a | ForEach-Object { if ($_ -match "\s") { '"' + $_ + '"' } else { $_ } }
    return ($Python + " " + ($parts -join " ")) -replace " \+ ", " +`n    "
}

Write-Host "=== Tab5 배포 (port=$Port, DeviceRoot=$DeviceRoot) ==="
Write-Host "폴더: $($dirs -join ', ')"
foreach ($k in $files.Keys) { Write-Host ("  {0} -> {1}" -f $k, (Get-Remote $files[$k])) }

if ($DryRun) {
    Write-Host "=== DryRun: 올리지 않음. 실행할 명령 ==="
    Write-Host ("CMD " + (Format-Args $upload))
    if ($Reset) { Write-Host ("CMD " + (Format-Args $resetCmd)) }
    exit 0
}

$code = Invoke-Mpremote -Python $Python -Arguments $upload -RetryDelaySec $RetryDelaySec
if ($code -ne 0) { Write-Error "업로드 실패 (mpremote exit $code)"; exit 1 }
Write-Host "=== 업로드 완료 ==="

if ($Reset) {
    Write-Host "=== 기기를 리셋합니다 ==="
    $code = Invoke-Mpremote -Python $Python -Arguments $resetCmd -RetryDelaySec $RetryDelaySec
    if ($code -ne 0) { Write-Error "리셋 실패 (mpremote exit $code)"; exit 1 }
} else {
    Write-Host "리셋하지 않았습니다. 기기 메모리에는 부팅 때 불러온 옛 모듈이 남아 있습니다."
    Write-Host "새 코드로 실행: .\tools\run_tab5.ps1 -Port $Port  (또는 기기를 다시 켜거나 -Reset)"
}

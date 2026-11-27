# Tab5에서 targets.tab5.app.run()을 새로 불러와 실행하고 로그를 본다. Ctrl+C로 멈춘다.
#
# 왜 필요한가: mpremote "resume"은 기기를 리셋하지 않는다. 부팅 때 main.py가 불러온
# core.*, targets.* 모듈이 sys.modules에 그대로 남아 있어서, 파일을 새로 올린 뒤
#   mpremote ... exec "from targets.tab5.app import run; run()"
# 을 하면 새 파일이 아니라 메모리의 옛 모듈이 돈다. 그래서 먼저 그 모듈들을 지운다.
#
# 사용:
#   .\tools\run_tab5.ps1 -Port COM4
#   .\tools\run_tab5.ps1 -Port COM4 -DryRun     # 실행할 mpremote 인자만 출력

param(
    [string]$Port = "auto",
    [string]$Python = "python",
    [int]$RetryDelaySec = 5,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_mpremote.ps1")

# 작은따옴표만 쓰는 한 줄 코드 (PowerShell 5.1 네이티브 인자 따옴표 문제 회피)
$code = "import sys; [sys.modules.pop(k) for k in list(sys.modules) if k.split('.')[0] in ('core', 'targets')]; " +
        "from targets.tab5.app import run; run()"
$mpArgs = @("-m", "mpremote", "connect", $Port, "resume", "exec", $code)

if ($DryRun) {
    Write-Host ("CMD " + $Python + " " + (($mpArgs | ForEach-Object { if ($_ -match "\s") { '"' + $_ + '"' } else { $_ } }) -join " "))
    exit 0
}

Write-Host "=== Tab5 run() (port=$Port). 멈추려면 Ctrl+C ==="
$rc = Invoke-Mpremote -Python $Python -Arguments $mpArgs -RetryDelaySec $RetryDelaySec
exit $rc

# mpremote 실행 공용 함수. deploy_tab5.ps1, upload_tab5_config.ps1이 dot-source로 쓴다.
#   . (Join-Path $PSScriptRoot "_mpremote.ps1")
#
# Tab5를 막 켰을 때 UiFlow2 시작 화면 때문에 첫 접속이 "could not enter raw repl"로
# 자주 실패한다. 그 경우에만 몇 초 기다렸다가 한 번 더 시도한다.

$RawReplError = "could not enter raw repl"

function Invoke-Mpremote {
    param(
        [Parameter(Mandatory = $true)][string]$Python,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [int]$RetryDelaySec = 5
    )
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        # PowerShell 5.1에서 네이티브 stderr를 2>&1로 받으면 ErrorRecord가 되므로
        # 이 함수 안에서만 Continue로 두고 문자열로 바꿔 출력한다.
        # 줄마다 바로 보여주면서(끝나지 않는 run()의 로그도 보이게) 재시도 판단용으로 모은다.
        # PYTHONUNBUFFERED: 파이프로 받을 때 mpremote 출력이 버퍼에 쌓이지 않게 한다.
        # 한글 로그: PowerShell 5.1은 네이티브 출력을 OEM 코드페이지(cp949)로 읽고,
        # 파이프로 받는 python도 cp949로 쓴다. 이 함수 안에서만 둘 다 UTF-8로 맞춘다.
        $prev = $ErrorActionPreference
        $prevUnbuf = $env:PYTHONUNBUFFERED
        $prevIoEnc = $env:PYTHONIOENCODING
        $prevOutEnc = [Console]::OutputEncoding
        $ErrorActionPreference = "Continue"
        $env:PYTHONUNBUFFERED = "1"
        $env:PYTHONIOENCODING = "utf-8"
        try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding($false) } catch { }
        try {
            $out = @(& $Python @Arguments 2>&1 | ForEach-Object { $s = "$_"; Write-Host $s; $s })
            $code = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prev
            $env:PYTHONUNBUFFERED = $prevUnbuf
            $env:PYTHONIOENCODING = $prevIoEnc
            try { [Console]::OutputEncoding = $prevOutEnc } catch { }
        }
        if ($code -eq 0) { return 0 }
        $text = ($out -join "`n")
        if ($attempt -eq 1 -and $text -match [regex]::Escape($RawReplError)) {
            Write-Host "첫 접속 실패($RawReplError). $RetryDelaySec 초 뒤 한 번 더 시도합니다."
            Start-Sleep -Seconds $RetryDelaySec
            continue
        }
        return $code
    }
    return $code
}

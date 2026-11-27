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
        $prev = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $out = & $Python @Arguments 2>&1 | ForEach-Object { "$_" }
            $code = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prev
        }
        $out | ForEach-Object { Write-Host $_ }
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

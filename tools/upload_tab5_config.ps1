# Tab5용 /flash/config.json을 만들어 올린다 (spotify 소스).
# 준비: python -m pip install -r requirements-dev.txt,  python tools\auth_spotify.py (토큰 저장)
#
# 사용:
#   .\tools\upload_tab5_config.ps1 -Port COM4 -DryRun   # 키 이름만 확인 (Wi-Fi 입력 없음, 업로드 없음)
#   .\tools\upload_tab5_config.ps1 -Port COM4           # SSID, 비밀번호를 물어본 뒤 업로드
#   .\tools\upload_tab5_config.ps1 -Port COM4 -ArtPx 640 -DryRun   # art_px 키가 들어가는지 확인
#
# 값(토큰, client_id, SSID, 비밀번호)은 어디에도 출력하지 않는다. 키 이름과 결과만 출력한다.
# Spotify 값은 PC 허브와 같은 secrets\spotify.json에서 읽는다(tools\auth_spotify.py가 만드는 파일).
# 기기에서는 config.json 하나에 모두 넣고 secrets_path를 config.json 자신으로 둔다.
# 그래서 기기가 토큰을 갱신하면 새 refresh_token이 config.json에 다시 저장된다.

param(
    [string]$Port = "auto",
    [string]$SecretsPath = "",
    [string]$Python = "python",
    [switch]$NoDebug,          # config.json에 "debug": false (기기 로그 끄기)
    # 앨범 이미지 선호 너비(px). 0이면 키를 넣지 않고 기기 기본값(app.py ART_PX=300)을 쓴다.
    # Spotify가 주는 크기는 64, 300, 640. 기기는 이 값 이상 중 가장 작은 것을 고른다(없으면 가장 큰 것).
    [ValidateRange(0, 640)][int]$ArtPx = 0,
    [switch]$DryRun,
    [int]$RetryDelaySec = 5,
    # 주지 않으면 물어본다. Password는 SecureString만 받으므로 명령줄에 평문으로 적을 수 없다.
    [string]$Ssid = "",
    [SecureString]$Password = $null
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_mpremote.ps1")

$repo = Split-Path $PSScriptRoot -Parent
if (-not $SecretsPath) { $SecretsPath = Join-Path $repo "secrets\spotify.json" }
$DevicePath = "/flash/config.json"

# core/sources/spotify.py가 읽는 키, targets/tab5/app.py가 읽는 키
$SpotifyKeys = @("client_id", "refresh_token")
$Keys = @("source", "ssid", "password") + $SpotifyKeys + @("secrets_path", "debug")
if ($ArtPx -gt 0) { $Keys += "art_px" }

if (-not (Test-Path -LiteralPath $SecretsPath)) {
    Write-Error "토큰 파일이 없습니다: $SecretsPath (먼저 python tools\auth_spotify.py 실행)"
    exit 1
}
$secrets = Get-Content -LiteralPath $SecretsPath -Raw -Encoding UTF8 | ConvertFrom-Json
$missing = @($SpotifyKeys | Where-Object { -not $secrets.$_ })
if ($missing.Count -gt 0) {
    Write-Error ("토큰 파일에 없는 키: " + ($missing -join ", "))
    exit 1
}

Write-Host ("config.json 키: " + ($Keys -join ", "))
Write-Host "올릴 위치: :$DevicePath (port=$Port)"
if ($ArtPx -gt 0) { Write-Host "art_px: $ArtPx" }
if ($DryRun) {
    Write-Host "DryRun: 올리지 않음"
    exit 0
}

$ssid = if ($Ssid) { $Ssid } else { Read-Host "Wi-Fi SSID" }
if (-not $ssid) { Write-Error "SSID가 비어 있습니다"; exit 1 }
$secure = if ($Password) { $Password } else { Read-Host "Wi-Fi 비밀번호" -AsSecureString }

$bstr = [IntPtr]::Zero
$tmp = $null
$json = $null
$cfg = $null
try {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    $cfg = [ordered]@{
        source        = "spotify"
        ssid          = [string]$ssid
        password      = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
        client_id     = [string]$secrets.client_id
        refresh_token = [string]$secrets.refresh_token
        secrets_path  = $DevicePath
        debug         = (-not $NoDebug)
    }
    if ($ArtPx -gt 0) { $cfg["art_px"] = $ArtPx }
    $json = $cfg | ConvertTo-Json -Compress

    $tmp = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($tmp, $json, (New-Object Text.UTF8Encoding($false)))   # BOM 없는 UTF-8

    $mpArgs = @("-m", "mpremote", "connect", $Port, "resume", "fs", "cp", $tmp, (":" + $DevicePath))
    $code = Invoke-Mpremote -Python $Python -Arguments $mpArgs -RetryDelaySec $RetryDelaySec
    if ($code -ne 0) { Write-Error "업로드 실패 (mpremote exit $code)"; exit 1 }
    Write-Host "업로드 완료"
} finally {
    if ($bstr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    if ($tmp -and (Test-Path -LiteralPath $tmp)) { Remove-Item -LiteralPath $tmp -Force }
    $json = $null
    $cfg = $null
    $secrets = $null
}

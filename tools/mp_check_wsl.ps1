# WSL에 빌드한 MicroPython unix 포트로 tools/mp_check.py를 버전마다 돌린다.
# 기기(Tab5, UiFlow2 V2.5.5)는 MicroPython v1.27.0이다.
#
# 사용:
#   .\tools\mp_check_wsl.ps1                       # 기본: v1.27.0, v1.29.0
#   .\tools\mp_check_wsl.ps1 -Versions v1.27.0
#
# 빌드 위치: WSL의 ~/mp-build/<버전>/ports/unix/build-standard/micropython
# 빌드되지 않은 버전은 건너뛰고 빌드 명령을 보여준다. 이 스크립트는 빌드하지 않는다.

param(
    [string[]]$Versions = @("v1.27.0", "v1.29.0"),
    [string]$Distro = "Ubuntu"
)

$repoWsl = "/mnt/c/dev/NowPlaying"
$failed = 0

foreach ($v in $Versions) {
    $bin = "~/mp-build/$v/ports/unix/build-standard/micropython"
    wsl.exe -d $Distro -- bash -c "test -x $bin"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "=== $v : 빌드 없음, 건너뜀 ==="
        Write-Host "    빌드: wsl.exe -d $Distro -- bash -c `"cd ~/mp-build && git clone --depth 1 --branch $v https://github.com/micropython/micropython.git $v && make -C $v/mpy-cross -j8 && make -C $v/ports/unix submodules && make -C $v/ports/unix -j8`""
        continue
    }
    Write-Host "=== $v ==="
    wsl.exe -d $Distro -- bash -c "cd $repoWsl && $bin tools/mp_check.py"
    if ($LASTEXITCODE -ne 0) { $failed += 1 }
}

if ($failed -gt 0) { Write-Error "mp_check 실패: $failed 개 버전"; exit 1 }

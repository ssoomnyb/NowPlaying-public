# Deploy core/ and targets/tab5/ to M5Stack Tab5 via mpremote.
# Requires: pip install mpremote
#
# Usage:
#   .\tools\deploy_tab5.ps1              # auto-detect port
#   .\tools\deploy_tab5.ps1 COM3         # explicit port

param([string]$Port = "auto")

$connect = if ($Port -eq "auto") { "auto" } else { $Port }

function Upload($local, $remote) {
    Write-Host "  $local -> :/$remote"
    $dir = Split-Path $remote -Parent
    if ($dir -and $dir -ne ".") {
        mpremote connect $connect exec "import os; os.makedirs('/$dir', exist_ok=True)" 2>$null
    }
    mpremote connect $connect cp $local ":/$remote"
    if ($LASTEXITCODE -ne 0) { Write-Error "Failed: $local"; exit 1 }
}

Write-Host "=== Deploying to Tab5 (port=$connect) ==="

# core/
Upload "core\__init__.py"       "core/__init__.py"
Upload "core\model.py"          "core/model.py"
Upload "core\engine.py"         "core/engine.py"
Upload "core\layout.py"         "core/layout.py"
Upload "core\sources\__init__.py" "core/sources/__init__.py"
Upload "core\sources\base.py"   "core/sources/base.py"
Upload "core\sources\spotify.py" "core/sources/spotify.py"

# targets/tab5/ -> device root
Upload "targets\tab5\adapters.py"  "adapters.py"
Upload "targets\tab5\renderer.py"  "renderer.py"
Upload "targets\tab5\main.py"      "main.py"

Write-Host "=== Done. Resetting device… ==="
mpremote connect $connect reset

param()

$ErrorActionPreference = "Stop"

function Convert-ToWslPath([string]$WindowsPath) {
    $full = [System.IO.Path]::GetFullPath($WindowsPath)
    $drive = $full.Substring(0, 1).ToLower()
    $rest = $full.Substring(2).Replace("\", "/")
    return "/mnt/$drive$rest"
}

$projectRoot = Split-Path $PSScriptRoot -Parent
$stopScript = Join-Path $projectRoot "project2\demo_stop.sh"
$stopScriptWsl = Convert-ToWslPath $stopScript

Write-Host "Stopping SeekDB demo server..."
& wsl.exe bash $stopScriptWsl
Start-Sleep -Seconds 1
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:5000/login" -UseBasicParsing -TimeoutSec 2
    Write-Host "Server still responds (status $($r.StatusCode)). Check WSL manually."
} catch {
    Write-Host "Server stopped."
}

param(
    [ValidateSet("pair", "student", "teacher")]
    [string]$Role = "pair",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$BaseUrl = "http://127.0.0.1:5000"

function Test-App {
    try {
        $r = Invoke-WebRequest -Uri "$BaseUrl/login" -UseBasicParsing -TimeoutSec 2
        return ($r.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Convert-ToWslPath([string]$WindowsPath) {
    $full = [System.IO.Path]::GetFullPath($WindowsPath)
    $drive = $full.Substring(0, 1).ToLower()
    $rest = $full.Substring(2).Replace("\", "/")
    return "/mnt/$drive$rest"
}

function Find-Browser {
    $candidates = @(
        "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
        "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe"
    )
    foreach ($p in $candidates) {
        if ($p -and (Test-Path $p)) { return $p }
    }
    return $null
}

function Open-RoleWindow([string]$Name, [string]$Url, [int]$X, [int]$Width, [int]$Height) {
    $profile = Join-Path $env:TEMP ("seekdb_demo_" + $Name + "_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    $args = @(
        "--new-window",
        "--no-first-run",
        "--no-default-browser-check",
        "--user-data-dir=$profile",
        "--window-position=$X,0",
        "--window-size=$Width,$Height",
        $Url
    )
    if ($DryRun) {
        Write-Host "[dry-run] $Name -> $Url"
        Write-Host "          profile: $profile"
        return
    }
    Start-Process -FilePath $script:Browser -ArgumentList $args | Out-Null
}

$projectRoot = Split-Path $PSScriptRoot -Parent
$serverScriptWin = Join-Path $projectRoot "project2\demo_server.sh"
$serverScriptWsl = Convert-ToWslPath $serverScriptWin

Write-Host "SeekDB demo launcher"
Write-Host "project: $projectRoot"

if (-not (Test-App)) {
    if ($DryRun) {
        Write-Host "[dry-run] server is not running; would start (detached):"
        Write-Host "          wsl.exe bash $serverScriptWsl"
    } else {
        Write-Host "Starting Flask in WSL (detached)..."
        $started = $false
        try {
            $cmd = "wsl.exe bash `"$serverScriptWsl`""
            $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd }
            if ($r.ReturnValue -eq 0) { $started = $true }
        } catch {
            $started = $false
        }
        if (-not $started) {
            Write-Host "WMI detach failed; falling back to a minimized WSL window."
            Start-Process -FilePath "wsl.exe" -ArgumentList @("bash", $serverScriptWsl) -WindowStyle Minimized | Out-Null
        }
        $ready = $false
        for ($i = 0; $i -lt 45; $i++) {
            Start-Sleep -Seconds 1
            if (Test-App) { $ready = $true; break }
        }
        if (-not $ready) {
            Write-Host ""
            Write-Host "Server did not become ready within 45 seconds."
            Write-Host "Check /tmp/seekdb_demo_server.log in WSL."
            Read-Host "Press Enter to close"
            exit 1
        }
    }
} else {
    Write-Host "Flask is already running; reusing it."
}

$browser = Find-Browser
if (-not $browser) {
    Write-Host "Edge/Chrome not found; falling back to the default browser."
    Write-Host "NOTE: default-browser windows share cookies, so teacher/student sessions may conflict."
}

if ($DryRun -and -not $browser) {
    Write-Host "[dry-run] no Edge/Chrome found; would use default browser."
}

if ($browser) {
    $script:Browser = $browser
    Add-Type -AssemblyName System.Windows.Forms
    $screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $half = [int]($screen.Width / 2) - 4
    $height = [int]($screen.Height * 0.92)
} else {
    $half = 0
    $height = 0
}

if ($Role -eq "student" -or $Role -eq "pair") {
    if ($browser) {
        Open-RoleWindow "student" "$BaseUrl/login/student" 0 $half $height
    } elseif (-not $DryRun) {
        Start-Process "$BaseUrl/login/student" | Out-Null
    }
}

if ($Role -eq "teacher" -or $Role -eq "pair") {
    if ($browser) {
        $x = if ($Role -eq "pair") { $half + 8 } else { 0 }
        Open-RoleWindow "teacher" "$BaseUrl/login/teacher" $x $half $height
    } elseif (-not $DryRun) {
        Start-Process "$BaseUrl/login/teacher" | Out-Null
    }
}

Write-Host ""
Write-Host "Ready. Student: 202700130103 / q103"
Write-Host "       Teacher: T1002 / q002"
Write-Host "Run this launcher again to open another independent pair of windows."
Write-Host "To stop the server, double-click the stop .bat in the project root."

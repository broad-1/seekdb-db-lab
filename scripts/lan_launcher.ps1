param(
    [int]$Port = 5000,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

function Test-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not $DryRun -and -not (Test-Admin)) {
    Write-Host "需要管理员权限配置端口转发和防火墙，正在申请..."
    $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"", "-Port", "$Port")
    Start-Process -FilePath "powershell.exe" -Verb RunAs -ArgumentList $argList
    exit
}

function Get-LanIp {
    $cfg = Get-NetIPConfiguration -ErrorAction SilentlyContinue | Where-Object {
        $_.IPv4DefaultGateway -ne $null -and $_.NetAdapter.Status -eq "Up"
    } | Select-Object -First 1
    if ($cfg) {
        $addr = @($cfg.IPv4Address) | Select-Object -First 1
        if ($addr) { return $addr.IPAddress }
    }
    return $null
}

function Get-WslIp {
    $raw = (& wsl.exe -e bash -lc "hostname -I" 2>$null) -join " "
    $ips = $raw -split "\s+" | Where-Object { $_ -match "^\d{1,3}(\.\d{1,3}){3}$" }
    return ($ips | Select-Object -First 1)
}

function Test-App {
    try {
        $r = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/login" -f $Port) -UseBasicParsing -TimeoutSec 2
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

$lanIp = Get-LanIp
if (-not $lanIp) {
    Write-Host "没有找到可用的局域网 IPv4 地址，请先连接 Wi-Fi 或网线。"
    if (-not $DryRun) { Read-Host "按回车退出" }
    exit 1
}

$wslIp = Get-WslIp
if (-not $wslIp) {
    Write-Host "没有拿到 WSL 的 IP，请确认 WSL 已安装并能运行。"
    if (-not $DryRun) { Read-Host "按回车退出" }
    exit 1
}

$projectRoot = Split-Path $PSScriptRoot -Parent
$serverScriptWsl = Convert-ToWslPath (Join-Path $projectRoot "project2\demo_server.sh")

Write-Host "Windows 局域网 IP : $lanIp"
Write-Host "WSL IP           : $wslIp"
Write-Host "端口             : $Port"

if (-not (Test-App)) {
    if ($DryRun) {
        Write-Host "[dry-run] 会启动 WSL 服务：wsl.exe bash `"$serverScriptWsl`""
    } else {
        Write-Host "正在启动 WSL 里的 Flask 服务..."
        $cmd = "wsl.exe bash `"$serverScriptWsl`""
        $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd }
        if ($r.ReturnValue -ne 0) {
            Write-Host "启动服务失败，请手动运行：wsl.exe bash `"$serverScriptWsl`""
            Read-Host "按回车退出"
            exit 1
        }
        $ready = $false
        for ($i = 0; $i -lt 60; $i++) {
            Start-Sleep -Seconds 1
            if (Test-App) { $ready = $true; break }
        }
        if (-not $ready) {
            Write-Host "服务 60 秒内没有就绪，请查看 WSL 里的 /tmp/seekdb_demo_server.log"
            Read-Host "按回车退出"
            exit 1
        }
    }
} else {
    Write-Host "Flask 已经在运行，直接复用。"
}

if ($wslIp -eq $lanIp) {
    Write-Host "检测到 WSL 与 Windows 使用同一 IP（mirrored 模式），不需要端口转发。"
} else {
    $deleteArgs = @("interface", "portproxy", "delete", "v4tov4", "listenaddress=$lanIp", "listenport=$Port")
    $addArgs = @("interface", "portproxy", "add", "v4tov4", "listenaddress=$lanIp", "listenport=$Port", "connectaddress=$wslIp", "connectport=$Port")
    if ($DryRun) {
        Write-Host ("[dry-run] netsh " + ($deleteArgs -join " "))
        Write-Host ("[dry-run] netsh " + ($addArgs -join " "))
    } else {
        & netsh @deleteArgs 2>$null | Out-Null
        & netsh @addArgs | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Host "端口转发配置失败。可以改用 WSL mirrored 模式，或手动执行 netsh 命令。"
        }
    }
}

$ruleName = "SeekDB_Course_Lab_$Port"
$fwDelete = @("advfirewall", "firewall", "delete", "rule", "name=$ruleName")
$fwAdd = @("advfirewall", "firewall", "add", "rule", "name=$ruleName", "dir=in", "action=allow", "protocol=TCP", "localport=$Port", "remoteip=localsubnet", "profile=any")
if ($DryRun) {
    Write-Host ("[dry-run] netsh " + ($fwDelete -join " "))
    Write-Host ("[dry-run] netsh " + ($fwAdd -join " "))
} else {
    & netsh @fwDelete 2>$null | Out-Null
    & netsh @fwAdd | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "防火墙规则配置失败，请检查是否有管理员权限。"
    }
}

Write-Host ""
Write-Host "=============================================="
Write-Host ("  局域网访问地址: http://{0}:{1}" -f $lanIp, $Port)
Write-Host "  学生示例账号: 202700130103 / q103"
Write-Host "  教师示例账号: T1002 / q002"
Write-Host "=============================================="
Write-Host "同一 Wi-Fi/局域网内的设备用上面的地址访问。"
Write-Host "校园网如果开了 AP 隔离，设备之间可能互相访问不了。"
Write-Host "不要把 5000 端口直接映射到公网。"
Write-Host ""

if (-not $DryRun) {
    Read-Host "按回车关闭这个窗口（服务会继续在 WSL 后台运行）"
}

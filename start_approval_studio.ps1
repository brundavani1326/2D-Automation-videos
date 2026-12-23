<#
.SYNOPSIS
    Starts the StoryToon Production Readiness & Human Approval Studio server on 127.0.0.1,
    verifies HTTP connectivity and API health, and opens Microsoft Edge.
#>
[CmdletBinding()]
param(
    [int]$Port = 8765,
    [switch]$NoBrowser,
    [switch]$KeepExisting
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$StudioRel = "assets\themes\panchatantra\previews\production_readiness_studio.html"
$StudioFile = Join-Path $ProjectRoot $StudioRel
$StudioUrl = "http://127.0.0.1:$Port/assets/themes/panchatantra/previews/production_readiness_studio.html"
$HealthUrl = "http://127.0.0.1:$Port/api/health"
$ApprovalsUrl = "http://127.0.0.1:$Port/api/approvals"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Virtual environment Python not found at: $PythonExe"
    exit 1
}
if (-not (Test-Path $StudioFile)) {
    Write-Error "Studio HTML file not found at: $StudioFile"
    exit 1
}

function Test-StudioHttp {
    param([string]$Url)
    try {
        if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
            $code = & curl.exe --noproxy "*" -s -o NUL -w "%{http_code}" --max-time 3 $Url
            return [int]$code
        }
        $prevProxy = [System.Net.WebRequest]::DefaultWebProxy
        [System.Net.WebRequest]::DefaultWebProxy = $null
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            return [int]$resp.StatusCode
        }
        finally {
            [System.Net.WebRequest]::DefaultWebProxy = $prevProxy
        }
    }
    catch {
        return 0
    }
}

# Check for any existing listener on the target port
$existingConns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($existingConns) {
    $ownerPids = $existingConns | Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($ownerPid in $ownerPids) {
        if ($ownerPid -le 0) { continue }
        $procInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $ownerPid" -ErrorAction SilentlyContinue
        $cmdLine = if ($procInfo) { [string]$procInfo.CommandLine } else { "" }
        $procName = if ($procInfo) { [string]$procInfo.Name } else { "unknown" }

        if ($cmdLine -match "human_approval_workflow") {
            if ($KeepExisting) {
                $existingCode = Test-StudioHttp -Url $HealthUrl
                if ($existingCode -eq 200) {
                    Write-Host "Reusing existing StoryToon Approval Server (PID $ownerPid) at $StudioUrl" -ForegroundColor Green
                    if (-not $NoBrowser) {
                        Start-Process "msedge.exe" $StudioUrl -ErrorAction SilentlyContinue
                    }
                    exit 0
                }
            }
            Write-Host "Stopping stale StoryToon Approval Server process (PID $ownerPid) on port $Port..." -ForegroundColor Yellow
            Stop-Process -Id $ownerPid -Force -ErrorAction SilentlyContinue
            Start-Sleep -Milliseconds 600
        }
        else {
            Write-Error "Port $Port is already in use by PID $ownerPid ($procName): $cmdLine. Free port $Port or pass -Port <other>."
            exit 2
        }
    }
}

$LogDir = Join-Path $ProjectRoot "output\logs"
if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}
$StdoutLog = Join-Path $LogDir "approval_studio_stdout.log"
$StderrLog = Join-Path $LogDir "approval_studio_stderr.log"

Write-Host "Starting StoryToon Production Readiness Studio server on 127.0.0.1:$Port..." -ForegroundColor Cyan
$srvProc = Start-Process -FilePath $PythonExe `
    -ArgumentList "-u", "-W", "error::RuntimeWarning", "-m", "storytoon.automation.human_approval_workflow", "serve", "--host", "127.0.0.1", "--port", "$Port" `
    -WorkingDirectory $ProjectRoot `
    -RedirectStandardOutput $StdoutLog `
    -RedirectStandardError $StderrLog `
    -WindowStyle Hidden `
    -PassThru

$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 300
    if ($srvProc.HasExited) {
        $errTxt = if (Test-Path $StderrLog) { Get-Content $StderrLog -Raw } else { "" }
        Write-Error "Approval server exited early (code $($srvProc.ExitCode)): $errTxt"
        exit 3
    }
    if ((Test-StudioHttp -Url $HealthUrl) -eq 200) {
        $ready = $true
        break
    }
}

if (-not $ready) {
    if (-not $srvProc.HasExited) {
        Stop-Process -Id $srvProc.Id -Force -ErrorAction SilentlyContinue
    }
    Write-Error "Timed out waiting for HTTP 200 on $HealthUrl"
    exit 4
}

$htmlCode = Test-StudioHttp -Url $StudioUrl
$apiCode = Test-StudioHttp -Url $ApprovalsUrl
$envCode = Test-StudioHttp -Url "http://127.0.0.1:$Port/.env"

if ($htmlCode -ne 200 -or $apiCode -ne 200) {
    Write-Error "Connectivity check failed (HTML=$htmlCode, API=$apiCode)"
    exit 5
}
if ($envCode -eq 200) {
    Stop-Process -Id $srvProc.Id -Force -ErrorAction SilentlyContinue
    Write-Error "SECURITY FAILURE: /.env was accessible (HTTP 200). Server aborted."
    exit 6
}

$listenPid = (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess)
if (-not $listenPid) { $listenPid = $srvProc.Id }
Write-Host "Server running (Listener PID $listenPid): HTML=$htmlCode, API=$apiCode, /.env=$envCode (blocked)" -ForegroundColor Green
Write-Host "Studio URL: $StudioUrl" -ForegroundColor Green
Write-Host "To stop server later: Stop-Process -Id $listenPid" -ForegroundColor DarkGray

if (-not $NoBrowser) {
    try {
        Start-Process "msedge.exe" $StudioUrl -ErrorAction Stop
    }
    catch {
        Start-Process $StudioUrl
    }
}

<#
.SYNOPSIS
    Starts the StoryToon Phase 10A FastAPI backend on loopback 127.0.0.1:8000,
    runs idempotent DB migrations on startup, and verifies /api/health.
#>
[CmdletBinding()]
param(
    [int]$Port = 8000,
    [switch]$OpenDocs,
    [switch]$Foreground
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$HealthUrl = "http://127.0.0.1:$Port/api/health"
$DocsUrl = "http://127.0.0.1:$Port/docs"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Virtual environment Python not found at: $PythonExe"
    exit 1
}

if ($Foreground) {
    Write-Host "Starting StoryToon Phase 10A Backend in foreground on http://127.0.0.1:$Port ..." -ForegroundColor Cyan
    & $PythonExe -u -W error::RuntimeWarning -m storytoon.backend.server --host 127.0.0.1 --port $Port
    exit $LASTEXITCODE
}

$existing = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    Write-Error "Port $Port is already in use. Stop the existing process or pass -Port <other>."
    exit 2
}

$LogDir = Join-Path $ProjectRoot "output\logs"
if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}
$StdoutLog = Join-Path $LogDir "backend_phase10a_stdout.log"
$StderrLog = Join-Path $LogDir "backend_phase10a_stderr.log"

$proc = Start-Process -FilePath $PythonExe `
    -ArgumentList "-u", "-W", "error::RuntimeWarning", "-m", "storytoon.backend.server", "--host", "127.0.0.1", "--port", "$Port" `
    -WorkingDirectory $ProjectRoot `
    -RedirectStandardOutput $StdoutLog `
    -RedirectStandardError $StderrLog `
    -WindowStyle Hidden `
    -PassThru

$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 300
    if ($proc.HasExited) {
        $errTxt = if (Test-Path $StderrLog) { Get-Content $StderrLog -Raw } else { "" }
        Write-Error "Backend exited early (code $($proc.ExitCode)): $errTxt"
        exit 3
    }
    try {
        if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
            $code = & curl.exe --noproxy "*" -s -o NUL -w "%{http_code}" --max-time 2 $HealthUrl
            if ([int]$code -eq 200) { $ready = $true; break }
        }
    }
    catch {}
}

if (-not $ready) {
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
    Write-Error "Timed out waiting for HTTP 200 on $HealthUrl"
    exit 4
}

$listenPid = (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess)
if (-not $listenPid) { $listenPid = $proc.Id }
Write-Host "StoryToon Backend running (Listener PID $listenPid) at http://127.0.0.1:$Port" -ForegroundColor Green
Write-Host "OpenAPI Docs: $DocsUrl" -ForegroundColor Green
Write-Host "Stop command: Stop-Process -Id $listenPid" -ForegroundColor DarkGray

if ($OpenDocs) {
    Start-Process $DocsUrl
}

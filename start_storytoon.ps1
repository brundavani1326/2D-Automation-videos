<#
.SYNOPSIS
    Starts or safely reuses the StoryToon Phase 10A Backend (127.0.0.1:8000) and
    Phase 10B React Frontend (127.0.0.1:5173), verifies HTTP health & logs,
    and opens the website in the default browser once verified.
#>
[CmdletBinding()]
param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173,
    [switch]$NoOpen
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $ProjectRoot "frontend"
$NodeModulesDir = Join-Path $FrontendDir "node_modules"
$LogDir = Join-Path $ProjectRoot "output\logs"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Python virtual environment not found at: $PythonExe"
    exit 1
}
if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Error "Node.js and npm must be installed and available on PATH."
    exit 1
}
if (-not (Test-Path $NodeModulesDir)) {
    Write-Error "Frontend dependencies not installed ($NodeModulesDir missing). Run 'npm install' inside frontend\ first."
    exit 1
}

if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}

$BackendHealthUrl = "http://127.0.0.1:$BackendPort/api/health"
$FrontendUrl = "http://127.0.0.1:$FrontendPort/"

function Test-StoryToonBackend {
    param([string]$Url)
    try {
        if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
            $body = & curl.exe --noproxy "*" -s -f --max-time 2 $Url
            if ($LASTEXITCODE -eq 0 -and $body -match '"service"\s*:\s*"storytoon-phase10a-backend"') {
                return $true
            }
        }
    }
    catch {}
    return $false
}

function Test-StoryToonFrontend {
    param([string]$Url)
    try {
        if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
            $body = & curl.exe --noproxy "*" -s -f --max-time 2 $Url
            if ($LASTEXITCODE -eq 0 -and $body -match 'StoryToon AI Studio') {
                return $true
            }
        }
    }
    catch {}
    return $false
}

# 1. Start or verify Backend (127.0.0.1:$BackendPort)
$backendListener = Get-NetTCPConnection -LocalPort $BackendPort -State Listen -ErrorAction SilentlyContinue
if ($backendListener) {
    if (Test-StoryToonBackend -Url $BackendHealthUrl) {
        Write-Host "Reusing healthy StoryToon Backend on $BackendHealthUrl" -ForegroundColor Green
    }
    else {
        $ownerPid = ($backendListener | Select-Object -First 1 -ExpandProperty OwningProcess)
        Write-Error "Port $BackendPort is occupied by another process (PID $ownerPid), not StoryToon backend. Refusing to terminate unrelated process."
        exit 2
    }
}
else {
    $beOut = Join-Path $LogDir "storytoon_backend_stdout.log"
    $beErr = Join-Path $LogDir "storytoon_backend_stderr.log"
    $beProc = Start-Process -FilePath $PythonExe `
        -ArgumentList "-u", "-W", "error::RuntimeWarning", "-m", "storytoon.backend.server", "--host", "127.0.0.1", "--port", "$BackendPort" `
        -WorkingDirectory $ProjectRoot `
        -RedirectStandardOutput $beOut `
        -RedirectStandardError $beErr `
        -WindowStyle Hidden `
        -PassThru

    $beReady = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 350
        if ($beProc.HasExited) {
            $errContent = if (Test-Path $beErr) { Get-Content $beErr -Raw } else { "" }
            Write-Error "Backend exited early (code $($beProc.ExitCode)): $errContent"
            exit 3
        }
        if (Test-StoryToonBackend -Url $BackendHealthUrl) {
            $beReady = $true
            break
        }
    }
    if (-not $beReady) {
        if (-not $beProc.HasExited) { Stop-Process -Id $beProc.Id -Force -ErrorAction SilentlyContinue }
        Write-Error "Timed out waiting for StoryToon backend health at $BackendHealthUrl"
        exit 4
    }
    Write-Host "Started StoryToon Backend (PID $($beProc.Id)) on http://127.0.0.1:$BackendPort" -ForegroundColor Green
}

# 2. Start or verify Frontend (127.0.0.1:$FrontendPort)
$feListener = Get-NetTCPConnection -LocalPort $FrontendPort -State Listen -ErrorAction SilentlyContinue
if ($feListener) {
    if (Test-StoryToonFrontend -Url $FrontendUrl) {
        Write-Host "Reusing running StoryToon Frontend on $FrontendUrl" -ForegroundColor Green
    }
    else {
        $ownerPid = ($feListener | Select-Object -First 1 -ExpandProperty OwningProcess)
        Write-Error "Port $FrontendPort is occupied by another process (PID $ownerPid), not StoryToon frontend. Refusing to terminate unrelated process."
        exit 5
    }
}
else {
    $feOut = Join-Path $LogDir "storytoon_frontend_stdout.log"
    $feErr = Join-Path $LogDir "storytoon_frontend_stderr.log"
    $feProc = Start-Process -FilePath "npm.cmd" `
        -ArgumentList "run", "dev", "--", "--host", "127.0.0.1", "--port", "$FrontendPort", "--strictPort" `
        -WorkingDirectory $FrontendDir `
        -RedirectStandardOutput $feOut `
        -RedirectStandardError $feErr `
        -WindowStyle Hidden `
        -PassThru

    $feReady = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 350
        if ($feProc.HasExited) {
            $errContent = if (Test-Path $feErr) { Get-Content $feErr -Raw } else { "" }
            Write-Error "Frontend exited early (code $($feProc.ExitCode)): $errContent"
            exit 6
        }
        if (Test-StoryToonFrontend -Url $FrontendUrl) {
            $feReady = $true
            break
        }
    }
    if (-not $feReady) {
        if (-not $feProc.HasExited) { Stop-Process -Id $feProc.Id -Force -ErrorAction SilentlyContinue }
        Write-Error "Timed out waiting for StoryToon frontend HTTP connectivity at $FrontendUrl"
        exit 7
    }
    Write-Host "Started StoryToon Frontend (PID $($feProc.Id)) on $FrontendUrl" -ForegroundColor Green
}

Write-Host "Backend Health: Verified ($BackendHealthUrl)" -ForegroundColor Cyan
Write-Host "Frontend URL:   $FrontendUrl" -ForegroundColor Cyan
Write-Host "Startup Logs:   $LogDir" -ForegroundColor DarkGray

if (-not $NoOpen) {
    Start-Process $FrontendUrl
}

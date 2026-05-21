$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Error "uv was not found on PATH. Install uv or run this from an environment where uv is available."
}

$Port = if ($env:CREWAI_DASHBOARD_PORT) { [int]$env:CREWAI_DASHBOARD_PORT } else { 8765 }
while (Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -ErrorAction SilentlyContinue) {
    Write-Host "Port $Port is already in use; trying $($Port + 1)."
    $Port += 1
}

Write-Host "Starting Crew Studio dashboard at http://127.0.0.1:$Port"
uv run python dashboard/server.py --host 127.0.0.1 --port $Port --open

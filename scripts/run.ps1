# ─────────────────────────────────────────────────────────────────────────────
# scripts/run.ps1
# Start the full Regent AI app locally on Windows PowerShell.
#   1. Validates .env (Azure vars if provider=azure_openai).
#   2. Ensures Postgres is running (docker compose up -d).
#   3. Runs `regent ingest` to build per-role FAISS indexes (idempotent).
#   4. Starts the FastAPI backend in the background on 127.0.0.1:8000,
#      waits for /health, then starts Streamlit in the FOREGROUND on
#      0.0.0.0:8501 (so it can be tunneled with .\scripts\host.ps1).
#   5. On Ctrl+C / streamlit exit: stops the backend.
#
# IMPORTANT: this script runs TWO processes. The UI is a thin HTTP client --
# it talks to the backend at REGENT_API_URL (default http://127.0.0.1:8000).
#
# Mirrors scripts/run.sh (bash / WSL / Linux).
# ─────────────────────────────────────────────────────────────────────────────
$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$ApiHost = '127.0.0.1'
$ApiPort = '8000'
$UiPort  = '8501'
$LogDir     = Join-Path $RepoRoot '.run_logs'
$ApiLog     = Join-Path $LogDir 'api.log'
$ApiOutLog  = Join-Path $LogDir 'api.out.log'
$ApiErrLog  = Join-Path $LogDir 'api.err.log'

if (-not (Test-Path $LogDir)) {
  New-Item -ItemType Directory -Path $LogDir | Out-Null
}

# ── Helpers ──────────────────────────────────────────────────────────────────
function Get-EnvValue {
  # Read a value from .env (returns empty if not set).
  param([Parameter(Mandatory = $true)] [string] $Key)
  $envPath = Join-Path $RepoRoot '.env'
  if (-not (Test-Path $envPath)) { return '' }
  $line = Select-String -Path $envPath -Pattern ('^' + [regex]::Escape($Key) + '=') |
          Select-Object -Last 1
  if ($null -eq $line) { return '' }
  $raw = $line.Line
  # Strip "KEY=" prefix.
  $raw = $raw.Substring($Key.Length + 1)
  # Strip surrounding quotes, if any.
  $raw = $raw.Trim()
  if (($raw.StartsWith('"') -and $raw.EndsWith('"')) -or
      ($raw.StartsWith("'") -and $raw.EndsWith("'"))) {
    $raw = $raw.Substring(1, $raw.Length - 2)
  }
  return $raw
}

# ── 0. Activate venv ─────────────────────────────────────────────────────────
$Activate = Join-Path $RepoRoot '.venv\Scripts\Activate.ps1'
if (-not (Test-Path $Activate)) {
  Write-Host "ERROR: No .venv found at $RepoRoot\.venv"
  Write-Host '  Run .\scripts\setup.ps1 first.'
  exit 1
}
. $Activate

# ── 1. .env validation ───────────────────────────────────────────────────────
$EnvPath = Join-Path $RepoRoot '.env'
if (-not (Test-Path $EnvPath)) {
  Write-Host "ERROR: .env not found at $EnvPath"
  Write-Host '  Run .\scripts\setup.ps1 (it copies .env.example -> .env), then fill it in.'
  exit 1
}

$Provider = Get-EnvValue -Key 'REGENT_EMBEDDING_PROVIDER'
# Default matches pyproject / .env.example; treat unset as azure_openai.
if ([string]::IsNullOrWhiteSpace($Provider)) { $Provider = 'azure_openai' }

if ($Provider -eq 'azure_openai') {
  $Endpoint = Get-EnvValue -Key 'AZURE_OPENAI_ENDPOINT'
  $ApiKey   = Get-EnvValue -Key 'AZURE_OPENAI_API_KEY'

  if ([string]::IsNullOrWhiteSpace($Endpoint) -or [string]::IsNullOrWhiteSpace($ApiKey)) {
    $keyStatus = if ([string]::IsNullOrWhiteSpace($ApiKey)) { '(empty)' } else { '(set -- value hidden)' }
    Write-Host ''
    Write-Host "ERROR: REGENT_EMBEDDING_PROVIDER=azure_openai but Azure is not fully configured."
    Write-Host ''
    Write-Host "  AZURE_OPENAI_ENDPOINT = '$Endpoint'"
    Write-Host "  AZURE_OPENAI_API_KEY  = $keyStatus"
    Write-Host ''
    Write-Host '  Either:'
    Write-Host '    (a) Edit .env and set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY, plus'
    Write-Host '        AZURE_OPENAI_EMBEDDING_DEPLOYMENT, and make REGENT_EMBEDDING_DIM match'
    Write-Host '        the deployment (1536 for -small, 3072 for -large).'
    Write-Host '    (b) Run offline (deterministic fake embeddings, no Azure spend):'
    Write-Host "            `$env:REGENT_EMBEDDING_PROVIDER='fake'"
    Write-Host '        and re-run .\scripts\run.ps1.'
    Write-Host ''
    exit 1
  }
  Write-Host '-> Embedding provider: azure_openai (endpoint and key present, not printing them)'
} else {
  Write-Host "-> Embedding provider: $Provider (offline mode -- no Azure calls)"
}

# ── 2. Postgres ──────────────────────────────────────────────────────────────
if (Get-Command docker -ErrorAction SilentlyContinue) {
  $ComposeV2 = $false
  try { docker compose version | Out-Null; $ComposeV2 = $true } catch { $ComposeV2 = $false }
  if ($ComposeV2) {
    Write-Host '-> Ensuring Postgres is running (docker compose up -d)'
    docker compose up -d
  } else {
    Write-Host 'WARNING: docker compose (v2) not available.'
    Write-Host '  Make sure the Postgres in REGENT_DATABASE_URL is reachable,'
    Write-Host '  or ingestion/retrieval will fail when they try to read metadata.'
  }
} else {
  Write-Host 'WARNING: docker not found on PATH.'
  Write-Host '  Make sure the Postgres in REGENT_DATABASE_URL is reachable,'
  Write-Host '  or ingestion/retrieval will fail when they try to read metadata.'
}

# ── 3. Ingest (build per-role FAISS indexes) ─────────────────────────────────
Write-Host '-> Building per-role FAISS indexes (regent ingest)'
regent ingest

# ── 4. Start FastAPI backend in the background ───────────────────────────────
Write-Host "-> Starting FastAPI backend on ${ApiHost}:${ApiPort} (logs: $LogDir\api.out.log, api.err.log)"

# Start-Process redirecting stdout+stderr to the log file. We use -PassThru
# to get a process object and then capture its Id (the PID) so we can kill
# it on exit. cmd.exe is used as the launcher so PATH/venv state is honored
# the same way it would be from a fresh interactive shell.
$Backend = Start-Process -FilePath 'cmd.exe' `
                         -ArgumentList @('/c', 'regent', 'serve', '--host', $ApiHost, '--port', $ApiPort) `
                         -RedirectStandardOutput $ApiOutLog `
                         -RedirectStandardError  $ApiErrLog `
                         -NoNewWindow `
                         -PassThru
$BackendPid = $Backend.Id
Write-Host "-> Backend PID: $BackendPid  (logs: $LogDir)"

# ── Wait for /health ─────────────────────────────────────────────────────────
$HealthUrl = "http://${ApiHost}:${ApiPort}/health"
Write-Host -NoNewline "-> Waiting for $HealthUrl "
$Deadline = (Get-Date).AddSeconds(30)
$Ready = $false
while ((Get-Date) -lt $Deadline) {
  try {
    $resp = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 2
    if ($resp.StatusCode -eq 200) { $Ready = $true; break }
  } catch { }
  Write-Host -NoNewline '.'
  Start-Sleep -Seconds 1
}
Write-Host ''
if (-not $Ready) {
  Write-Host "ERROR: Backend did not become healthy within 30s. Tail of the backend logs:"
  foreach ($lf in @($ApiErrLog, $ApiOutLog)) {
    if (Test-Path $lf) {
      Write-Host "---- $lf ----"
      Get-Content $lf -Tail 50
    }
  }
  # Stop the backend we started before exiting.
  try { Stop-Process -Id $BackendPid -Force -ErrorAction SilentlyContinue } catch { }
  exit 1
}
Write-Host '-> Backend healthy.'

# ── 5. Start Streamlit in the FOREGROUND on 0.0.0.0 (tunnelable) ─────────────
$env:REGENT_API_URL = "http://${ApiHost}:${ApiPort}"
Write-Host "-> Starting Streamlit UI on 0.0.0.0:${UiPort} (REGENT_API_URL=$($env:REGENT_API_URL))"
Write-Host ''
Write-Host "  Local URL:  http://localhost:${UiPort}"
Write-Host '  To expose publicly, run .\scripts\host.ps1 in another terminal.'
Write-Host '  Press Ctrl+C to stop both the UI and the backend.'
Write-Host ''

try {
  streamlit run ui/regent_ui.py `
    --server.port $UiPort `
    --server.address 0.0.0.0 `
    --server.headless true `
    --server.enableCORS false `
    --server.enableXsrfProtection false
}
finally {
  # Kill the backend we started, regardless of how we got here.
  Write-Host ''
  Write-Host '-> Shutting down: stopping backend (if running)'
  try {
    Stop-Process -Id $BackendPid -Force -ErrorAction SilentlyContinue
  } catch { }
  Write-Host '-> Done.'
}

# ─────────────────────────────────────────────────────────────────────────────
# scripts/setup.ps1
# One-shot environment setup for Regent AI on native Windows PowerShell.
#   - Creates .venv, installs the project (dev+ui+api extras).
#   - Copies .env.example to .env if missing (does NOT overwrite).
#   - Starts the Postgres metadata store via docker compose (if docker exists).
# Safe to re-run: skips anything already done.
#
# Mirrors scripts/setup.sh (bash / WSL / Linux).
# ─────────────────────────────────────────────────────────────────────────────
$ErrorActionPreference = 'Stop'

# Resolve repo root as the parent of the directory holding this script, so the
# script works no matter where you invoke it from.
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

# ── 1. Virtualenv ────────────────────────────────────────────────────────────
if (-not (Test-Path (Join-Path $RepoRoot '.venv'))) {
  Write-Host '-> Creating .venv with python'
  python -m venv (Join-Path $RepoRoot '.venv')
} else {
  Write-Host '-> .venv already exists, reusing'
}

# Activate the venv. (No-op for the current process's PATH of new commands
# beyond what the activation script sets; the .ps1 mutates $env:PATH in-process.)
$Activate = Join-Path $RepoRoot '.venv\Scripts\Activate.ps1'
if (-not (Test-Path $Activate)) {
  throw "Activation script not found at $Activate. venv creation may have failed."
}
. $Activate

Write-Host '-> Upgrading pip'
python -m pip install --upgrade pip | Out-Null

Write-Host '-> Installing project (editable) with [dev,ui,api] extras'
pip install -e ".[dev,ui,api]"

# ── 2. .env ───────────────────────────────────────────────────────────────────
$EnvPath = Join-Path $RepoRoot '.env'
if (-not (Test-Path $EnvPath)) {
  Write-Host '-> No .env found; copying .env.example -> .env'
  Copy-Item (Join-Path $RepoRoot '.env.example') $EnvPath
  Write-Host ''
  Write-Host '─────────────────────────────────────────────────────────────────────────'
  Write-Host '  ACTION REQUIRED: edit .env before running anything that hits Azure.'
  Write-Host '─────────────────────────────────────────────────────────────────────────'
  Write-Host '  Fill in at minimum:'
  Write-Host '    AZURE_OPENAI_ENDPOINT          (e.g. https://YOUR-RESOURCE.openai.azure.com)'
  Write-Host '    AZURE_OPENAI_API_KEY            (your key -- keep it secret)'
  Write-Host '    AZURE_OPENAI_EMBEDDING_DEPLOYMENT  (the *deployment name* from Azure portal)'
  Write-Host '    REGENT_EMBEDDING_DIM            MUST match the deployment:'
  Write-Host '        text-embedding-3-small  -> 1536'
  Write-Host '        text-embedding-3-large  -> 3072'
  Write-Host '      (And the dim MUST match what you ingest with later -- re-ingest if you'
  Write-Host '       change it, or the FAISS index will be the wrong shape.)'
  Write-Host ''
  Write-Host '  For generated answers, also set AZURE_OPENAI_CHAT_DEPLOYMENT (default gpt-4o).'
  Write-Host ''
  Write-Host '  Offline / no-Azure dev?  Set:'
  Write-Host '        REGENT_EMBEDDING_PROVIDER=fake'
  Write-Host '  and skip the Azure vars. Retrieval will use a deterministic fake embedder'
  Write-Host '  (used by the test suite).'
  Write-Host '─────────────────────────────────────────────────────────────────────────'
} else {
  Write-Host '-> .env already exists, leaving it alone'
}

# ── 3. Postgres via docker compose ───────────────────────────────────────────
# `docker compose` (v2) PROVISIONS Postgres automatically -- the user does
# NOT need PostgreSQL installed; they only need Docker Desktop running.
if (Get-Command docker -ErrorAction SilentlyContinue) {
  $ComposeV2 = $false
  try { docker compose version | Out-Null; $ComposeV2 = $true } catch { $ComposeV2 = $false }
  if ($ComposeV2) {
    Write-Host '-> Starting Postgres via docker compose (this provisions Postgres automatically; you do not need PostgreSQL installed)'
    docker compose up -d

    Write-Host '-> Waiting for Postgres to become healthy (timeout 60s)'
    $Deadline = (Get-Date).AddSeconds(60)
    $Ready = $false
    while ((Get-Date) -lt $Deadline) {
      try {
        $Status = docker inspect -f "{{.State.Health.Status}}" regent-postgres 2>$null
        if ($Status -eq 'healthy') { $Ready = $true; break }
      } catch { }
      Start-Sleep -Seconds 2
    }

    if ($Ready) {
      Write-Host '-> Postgres is healthy'
    } else {
      Write-Host 'WARNING: Postgres did not report healthy within 60s. Check: docker compose ps'
    }
  } else {
    Write-Host "WARNING: 'docker compose' (v2) not available; install Docker Desktop or the compose plugin."
    Write-Host '  Continuing without Postgres -- run.ps1 will try to start it again.'
  }
} else {
  Write-Host 'WARNING: docker not found on PATH.'
  Write-Host '  Postgres is required for the metadata store. Install Docker Desktop, or point'
  Write-Host '  REGENT_DATABASE_URL in .env at a Postgres you can reach.'
  Write-Host '  Continuing anyway -- the test suite is hermetic and does not need Postgres.'
}

# ── Next steps ───────────────────────────────────────────────────────────────
Write-Host ''
Write-Host '─────────────────────────────────────────────────────────────────────────'
Write-Host '  Setup complete. Suggested next steps:'
Write-Host '─────────────────────────────────────────────────────────────────────────'
Write-Host '  1. Edit .env (Azure vars, REGENT_EMBEDDING_DIM).'
Write-Host '  2. Run the test suite (hermetic, no Azure needed):'
Write-Host '         .\scripts\test.ps1'
Write-Host '  3. Build the retrieval indexes:'
Write-Host '         regent ingest'
Write-Host '  4. Start the app (backend + Streamlit UI):'
Write-Host '         .\scripts\run.ps1'
Write-Host '  5. In a *second* terminal, expose the UI via ngrok:'
Write-Host '         .\scripts\host.ps1'
Write-Host '─────────────────────────────────────────────────────────────────────────'

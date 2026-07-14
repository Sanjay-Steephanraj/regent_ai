# ─────────────────────────────────────────────────────────────────────────────
# scripts/host.ps1
# Expose the already-running Streamlit UI (port 8501) to the public internet
# via ngrok. Assumes .\scripts\run.ps1 is already running in another terminal.
#
# ngrok will print a public https URL (e.g. https://xxxx.ngrok-free.app) that
# you can share. That URL forwards traffic to your local Streamlit on 8501,
# which in turn calls the FastAPI backend on 127.0.0.1:8000.
#
# Mirrors scripts/host.sh (bash / WSL / Linux).
# ─────────────────────────────────────────────────────────────────────────────
$ErrorActionPreference = 'Stop'

if (-not (Get-Command ngrok -ErrorAction SilentlyContinue)) {
  Write-Host ''
  Write-Host "ERROR: ngrok is not installed (or not on PATH)."
  Write-Host ''
  Write-Host '  Install:'
  Write-Host '    1. Download from https://ngrok.com/download'
  Write-Host '       (or, if you use a package manager:'
  Write-Host '            choco install ngrok'
  Write-Host '         or'
  Write-Host '            winget install ngrok.ngrok'
  Write-Host '       )'
  Write-Host '    2. Create a free account at https://dashboard.ngrok.com/signup'
  Write-Host '    3. Copy your authtoken from the dashboard and run:'
  Write-Host '         ngrok config add-authtoken <YOUR_TOKEN>'
  Write-Host '    4. Re-run .\scripts\host.ps1'
  Write-Host ''
  exit 1
}

Write-Host ''
Write-Host '======================================================================'
Write-Host '  SECURITY WARNING -- READ BEFORE SHARING THE URL'
Write-Host '======================================================================'
Write-Host '  * The Regent AI "admin" role is SELF-ASSERTED. There is no password.'
Write-Host '    Anyone who reaches the Login page can pick "admin" and act as admin'
Write-Host '    (uploads, role-switching, etc.).'
Write-Host '  * When the embedding provider is azure_openai, the backend will hit'
Write-Host '    Azure on every query. A malicious visitor can rack up Azure spend'
Write-Host '    against your account.'
Write-Host '  * Only share the ngrok URL with people you trust (e.g. the manager'
Write-Host '    reviewing the report). Stop the tunnel (Ctrl+C) the moment you are'
Write-Host '    done.'
Write-Host '  * If you do not want Azure spend exposed publicly, restart run.ps1 with:'
Write-Host "         `$env:REGENT_EMBEDDING_PROVIDER='fake'"
Write-Host '    and re-attach the tunnel.'
Write-Host '======================================================================'
Write-Host ''

# Give the user a beat to read the warning.
Start-Sleep -Seconds 3

Write-Host '-> Starting ngrok tunnel to local Streamlit on port 8501'
Write-Host '  (ngrok will print a public https URL -- that is the link to share)'
Write-Host ''

# Replace the current process with ngrok so Ctrl+C forwards cleanly to it.
& ngrok http 8501

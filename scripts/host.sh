#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# scripts/host.sh
# Expose the already-running Streamlit UI (port 8501) to the public internet
# via ngrok. Assumes scripts/run.sh is already running in another terminal.
#
# ngrok will print a public https URL (e.g. https://xxxx.ngrok-free.app) that
# you can share. That URL forwards traffic to your local Streamlit on 8501,
# which in turn calls the FastAPI backend on 127.0.0.1:8000.
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

if ! command -v ngrok >/dev/null 2>&1; then
  cat <<'EOF'
✗ ngrok is not installed (or not on PATH).

  Install:
    1. Download from https://ngrok.com/download
       (or: `sudo snap install ngrok` on some distros,
             `brew install ngrok` if you have Homebrew on WSL)
    2. Create a free account at https://dashboard.ngrok.com/signup
    3. Copy your authtoken from the dashboard and run:
         ngrok config add-authtoken <YOUR_TOKEN>
    4. Re-run scripts/host.sh
EOF
  exit 1
fi

cat <<'EOF'
════════════════════════════════════════════════════════════════════
  SECURITY WARNING — READ BEFORE SHARING THE URL
════════════════════════════════════════════════════════════════════
  • The Regent AI "admin" role is SELF-ASSERTED. There is no password.
    Anyone who reaches the Login page can pick "admin" and act as admin
    (uploads, role-switching, etc.).
  • When the embedding provider is azure_openai, the backend will hit
    Azure on every query. A malicious visitor can rack up Azure spend
    against your account.
  • Only share the ngrok URL with people you trust (e.g. the manager
    reviewing the report). Stop the tunnel (Ctrl+C) the moment you're
    done.
  • If you don't want Azure spend exposed publicly, restart run.sh with:
        export REGENT_EMBEDDING_PROVIDER=fake
    and re-attach the tunnel.
════════════════════════════════════════════════════════════════════
EOF

# Give the user a beat to read the warning.
sleep 3

echo "→ Starting ngrok tunnel to local Streamlit on port 8501"
echo "  (ngrok will print a public https URL — that's the link to share)"
echo

exec ngrok http 8501

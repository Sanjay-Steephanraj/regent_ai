#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# scripts/setup.sh
# One-shot environment setup for Regent AI.
#   - Creates .venv, installs the project (dev+ui+api extras).
#   - Copies .env.example to .env if missing (does NOT overwrite).
#   - Starts the Postgres metadata store via docker compose (if docker exists).
# Safe to re-run: skips anything already done.
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

# Resolve repo root as the parent of the directory holding this script, so the
# script works no matter where you invoke it from.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

# ── 1. Virtualenv ────────────────────────────────────────────────────────────
if [[ ! -d "${REPO_ROOT}/.venv" ]]; then
  echo "→ Creating .venv with python3"
  python3 -m venv "${REPO_ROOT}/.venv"
else
  echo "→ .venv already exists, reusing"
fi

# shellcheck disable=SC1091
source "${REPO_ROOT}/.venv/bin/activate"

echo "→ Upgrading pip"
python -m pip install --upgrade pip >/dev/null

echo "→ Installing project (editable) with [dev,ui,api] extras"
pip install -e ".[dev,ui,api]"

# ── 2. .env ───────────────────────────────────────────────────────────────────
if [[ ! -f "${REPO_ROOT}/.env" ]]; then
  echo "→ No .env found; copying .env.example → .env"
  cp "${REPO_ROOT}/.env.example" "${REPO_ROOT}/.env"
  cat <<'EOF'

──────────────────────────────────────────────────────────────────────────
  ACTION REQUIRED: edit .env before running anything that hits Azure.
──────────────────────────────────────────────────────────────────────────
  Fill in at minimum:
    AZURE_OPENAI_ENDPOINT          (e.g. https://YOUR-RESOURCE.openai.azure.com)
    AZURE_OPENAI_API_KEY            (your key — keep it secret)
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT  (the *deployment name* from Azure portal)
    REGENT_EMBEDDING_DIM            MUST match the deployment:
        text-embedding-3-small  → 1536
        text-embedding-3-large  → 3072
      (And the dim MUST match what you ingest with later — re-ingest if you
       change it, or the FAISS index will be the wrong shape.)

  For generated answers, also set AZURE_OPENAI_CHAT_DEPLOYMENT (default gpt-4o).

  Offline / no-Azure dev?  Set:
        REGENT_EMBEDDING_PROVIDER=fake
  and skip the Azure vars. Retrieval will use a deterministic fake embedder
  (used by the test suite).
──────────────────────────────────────────────────────────────────────────
EOF
else
  echo "→ .env already exists, leaving it alone"
fi

# ── 3. Postgres via docker compose ───────────────────────────────────────────
if command -v docker >/dev/null 2>&1; then
  if docker compose version >/dev/null 2>&1; then
    echo "→ Starting Postgres via docker compose"
    docker compose up -d

    echo "→ Waiting for Postgres to become healthy (timeout 60s)"
    DEADLINE=$(( $(date +%s) + 60 ))
    READY=0
    while [[ $(date +%s) -lt ${DEADLINE} ]]; do
      # Prefer the structured health status from `docker inspect` if available.
      STATUS="$(docker inspect -f '{{.State.Health.Status}}' regent-postgres 2>/dev/null || true)"
      if [[ "${STATUS}" == "healthy" ]]; then
        READY=1
        break
      fi
      # Fallback: ask `docker compose ps` for a healthy marker.
      if docker compose ps --format json 2>/dev/null | grep -q '"Health":"healthy"'; then
        READY=1
        break
      fi
      sleep 2
    done

    if [[ "${READY}" -eq 1 ]]; then
      echo "→ Postgres is healthy"
    else
      echo "⚠ Postgres did not report healthy within 60s. Check: docker compose ps"
    fi
  else
    echo "⚠ 'docker compose' (v2) not available; install Docker Desktop or the compose plugin."
    echo "  Continuing without Postgres — run.sh will try to start it again."
  fi
else
  echo "⚠ docker not found on PATH."
  echo "  Postgres is required for the metadata store. Install Docker, or point"
  echo "  REGENT_DATABASE_URL in .env at a Postgres you can reach."
  echo "  Continuing anyway — the test suite is hermetic and doesn't need Postgres."
fi

# ── Next steps ───────────────────────────────────────────────────────────────
cat <<'EOF'

──────────────────────────────────────────────────────────────────────────
  Setup complete. Suggested next steps:
──────────────────────────────────────────────────────────────────────────
  1. Edit .env (Azure vars, REGENT_EMBEDDING_DIM).
  2. Run the test suite (hermetic, no Azure needed):
         scripts/test.sh
  3. Build the retrieval indexes:
         regent ingest
  4. Start the app (backend + Streamlit UI):
         scripts/run.sh
  5. In a *second* terminal, expose the UI via ngrok:
         scripts/host.sh
──────────────────────────────────────────────────────────────────────────
EOF

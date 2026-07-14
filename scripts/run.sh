#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# scripts/run.sh
# Start the full Regent AI app locally.
#   1. Validates .env (Azure vars if provider=azure_openai).
#   2. Ensures Postgres is running (docker compose up -d).
#   3. Runs `regent ingest` to build per-role FAISS indexes (idempotent).
#   4. Starts the FastAPI backend in the background on 127.0.0.1:8000,
#      waits for /health, then starts Streamlit in the FOREGROUND on
#      0.0.0.0:8501 (so it can be tunneled with scripts/host.sh).
#   5. On Ctrl+C / TERM: kills the backend and removes the pidfile.
#
# IMPORTANT: this script runs TWO processes. The UI is a thin HTTP client —
# it talks to the backend at REGENT_API_URL (default http://127.0.0.1:8000).
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

API_HOST="127.0.0.1"
API_PORT="8000"
UI_PORT="8501"
API_PIDFILE="/tmp/regent-api.pid"
LOG_DIR="${REPO_ROOT}/.run_logs"
API_LOG="${LOG_DIR}/api.log"

mkdir -p "${LOG_DIR}"

# ── Helpers ──────────────────────────────────────────────────────────────────
cleanup() {
  echo
  echo "→ Shutting down: stopping backend (if running)"
  if [[ -f "${API_PIDFILE}" ]]; then
    local pid
    pid="$(cat "${API_PIDFILE}" || true)"
    if [[ -n "${pid:-}" ]] && kill -0 "${pid}" 2>/dev/null; then
      kill "${pid}" 2>/dev/null || true
      # Give it a moment, then force if needed.
      sleep 1
      kill -9 "${pid}" 2>/dev/null || true
    fi
    rm -f "${API_PIDFILE}"
  fi
  echo "→ Done."
}
trap cleanup EXIT INT TERM

# Read a value from .env (returns empty if not set).
env_value() {
  local key="$1"
  [[ -f "${REPO_ROOT}/.env" ]] || return 0
  # Match `KEY=...`, strip optional surrounding quotes, ignore comments.
  grep -E "^${key}=" "${REPO_ROOT}/.env" \
    | tail -n 1 \
    | sed -E "s/^${key}=//; s/^[\"']//; s/[\"']$//"
}

# ── 0. Activate venv ─────────────────────────────────────────────────────────
if [[ ! -f "${REPO_ROOT}/.venv/bin/activate" ]]; then
  echo "✗ No .venv found at ${REPO_ROOT}/.venv"
  echo "  Run scripts/setup.sh first."
  exit 1
fi
# shellcheck disable=SC1091
source "${REPO_ROOT}/.venv/bin/activate"

# ── 1. .env validation ───────────────────────────────────────────────────────
if [[ ! -f "${REPO_ROOT}/.env" ]]; then
  echo "✗ .env not found at ${REPO_ROOT}/.env"
  echo "  Run scripts/setup.sh (it copies .env.example → .env), then fill it in."
  exit 1
fi

PROVIDER="$(env_value REGENT_EMBEDDING_PROVIDER)"
# Default matches pyproject / .env.example; treat unset as azure_openai.
PROVIDER="${PROVIDER:-azure_openai}"

if [[ "${PROVIDER}" == "azure_openai" ]]; then
  ENDPOINT="$(env_value AZURE_OPENAI_ENDPOINT)"
  APIKEY="$(env_value AZURE_OPENAI_API_KEY)"

  if [[ -z "${ENDPOINT}" || -z "${APIKEY}" ]]; then
    cat <<EOF
✗ REGENT_EMBEDDING_PROVIDER=azure_openai but Azure is not fully configured.

  AZURE_OPENAI_ENDPOINT = '${ENDPOINT}'
  AZURE_OPENAI_API_KEY  = $( [[ -z "${APIKEY}" ]] && echo "(empty)" || echo "(set — value hidden)" )

  Either:
    (a) Edit .env and set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY, plus
        AZURE_OPENAI_EMBEDDING_DEPLOYMENT, and make REGENT_EMBEDDING_DIM match
        the deployment (1536 for -small, 3072 for -large).
    (b) Run offline (deterministic fake embeddings, no Azure spend):
            export REGENT_EMBEDDING_PROVIDER=fake
        and re-run scripts/run.sh.
EOF
    exit 1
  fi
  echo "→ Embedding provider: azure_openai (endpoint and key present, not printing them)"
else
  echo "→ Embedding provider: ${PROVIDER} (offline mode — no Azure calls)"
fi

# ── 2. Postgres ──────────────────────────────────────────────────────────────
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  echo "→ Ensuring Postgres is running (docker compose up -d)"
  docker compose up -d
else
  echo "⚠ docker / docker compose not available."
  echo "  Make sure the Postgres in REGENT_DATABASE_URL is reachable,"
  echo "  or ingestion/retrieval will fail when they try to read metadata."
fi

# ── 3. Ingest (build per-role FAISS indexes) ─────────────────────────────────
echo "→ Building per-role FAISS indexes (regent ingest)"
regent ingest

# ── 4. Start FastAPI backend in the background ───────────────────────────────
echo "→ Starting FastAPI backend on ${API_HOST}:${API_PORT} (logs: ${API_LOG})"
# Use nohup + setsid so the API survives the Streamlit foreground process
# being attached to the terminal.
nohup regent serve --host "${API_HOST}" --port "${API_PORT}" \
  >"${API_LOG}" 2>&1 &
API_PID=$!
echo "${API_PID}" > "${API_PIDFILE}"
echo "→ Backend PID: ${API_PID}  (pidfile: ${API_PIDFILE})"

# ── Wait for /health ─────────────────────────────────────────────────────────
echo -n "→ Waiting for http://${API_HOST}:${API_PORT}/health "
DEADLINE=$(( $(date +%s) + 30 ))
READY=0
while [[ $(date +%s) -lt ${DEADLINE} ]]; do
  if curl -fsS "http://${API_HOST}:${API_PORT}/health" >/dev/null 2>&1; then
    READY=1
    break
  fi
  echo -n "."
  sleep 1
done
echo
if [[ "${READY}" -ne 1 ]]; then
  echo "✗ Backend did not become healthy within 30s. Tail of ${API_LOG}:"
  tail -n 50 "${API_LOG}" || true
  exit 1
fi
echo "→ Backend healthy."

# ── 5. Start Streamlit in the FOREGROUND on 0.0.0.0 (tunnelable) ─────────────
export REGENT_API_URL="http://${API_HOST}:${API_PORT}"
echo "→ Starting Streamlit UI on 0.0.0.0:${UI_PORT} (REGENT_API_URL=${REGENT_API_URL})"
echo
echo "  Local URL:  http://localhost:${UI_PORT}"
echo "  To expose publicly, run scripts/host.sh in another terminal."
echo "  Press Ctrl+C to stop both the UI and the backend."
echo

streamlit run ui/regent_ui.py \
  --server.port "${UI_PORT}" \
  --server.address 0.0.0.0 \
  --server.headless true \
  --server.enableCORS false \
  --server.enableXsrfProtection false

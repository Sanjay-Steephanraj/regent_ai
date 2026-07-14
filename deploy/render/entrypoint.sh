#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# Regent AI — Render container entrypoint.
#
# Responsibilities (in order):
#   1. Normalize REGENT_DATABASE_URL to the SQLAlchemy+psycopg driver form
#      (Render hands us "postgresql://" or "postgres://"; the app needs
#      "postgresql+psycopg://").
#   2. Generate the Basic Auth htpasswd file from BASIC_AUTH_USER /
#      BASIC_AUTH_PASSWORD — FAIL LOUDLY if either is missing (we must never
#      serve the admin-role app on the public internet without a gate).
#   3. Render /etc/nginx/nginx.conf from the template, substituting $PORT.
#      We pass the explicit envsubst filter '${PORT}' so nginx's own $host,
#      $remote_addr, $http_upgrade, $scheme, $proxy_add_x_forwarded_for,
#      $connection_upgrade variables survive untouched.
#   4. Run `regent ingest` to rebuild the FAISS indexes. On failure we print
#      a clear warning and continue — /health must still come up so the
#      operator can debug from the dashboard.
#   5. Start the FastAPI backend on 127.0.0.1:8000 and wait for /health.
#   6. Start Streamlit on 127.0.0.1:8501 pointing at the backend.
#   7. exec nginx in the foreground so the container stays alive on PID 1.
# ─────────────────────────────────────────────────────────────────────────────

set -euo pipefail

# ── Configuration knobs (with safe defaults) ─────────────────────────────────
: "${PORT:=10000}"
export PORT

# Marker lines make the boot log easy to scan in the Render dashboard.
step() { printf '\n=== [entrypoint] %s ===\n' "$*"; }

# ── 1. Normalize the database URL ────────────────────────────────────────────
# Render injects either REGENT_DATABASE_URL (if you set it explicitly) or
# DATABASE_URL (auto-bound from `fromDatabase`). We prefer the explicit one.
RAW_DB_URL="${REGENT_DATABASE_URL:-${DATABASE_URL:-}}"

if [[ -z "${RAW_DB_URL}" ]]; then
    step "WARNING: no REGENT_DATABASE_URL or DATABASE_URL set — backend will fall back to its built-in default (likely a local SQLite path). Set REGENT_DATABASE_URL in the Render dashboard or wire `fromDatabase` in render.yaml."
else
    # Rewrite scheme to the SQLAlchemy+psycopg driver form.
    NORMALIZED_DB_URL="${RAW_DB_URL/postgresql+psycopg:\/\//placeholder://}"   # idempotency
    NORMALIZED_DB_URL="${NORMALIZED_DB_URL/postgresql:\/\//postgresql+psycopg://}"
    NORMALIZED_DB_URL="${NORMALIZED_DB_URL/postgres:\/\//postgresql+psycopg://}"
    NORMALIZED_DB_URL="${NORMALIZED_DB_URL/placeholder:\/\//postgresql+psycopg://}"
    export REGENT_DATABASE_URL="${NORMALIZED_DB_URL}"
    step "Database URL normalized: ${REGENT_DATABASE_URL}"
fi

# ── 2. Basic Auth credentials (REQUIRED) ─────────────────────────────────────
if [[ -z "${BASIC_AUTH_USER:-}" || -z "${BASIC_AUTH_PASSWORD:-}" ]]; then
    printf '\n[FATAL] BASIC_AUTH_USER and BASIC_AUTH_PASSWORD must both be set.\n' >&2
    printf 'The app exposes an admin role with no password of its own, so this\n' >&2
    printf 'HTTP Basic Auth wall is the ONLY thing keeping the public from\n' >&2
    printf 'acting as admin and spending your Azure credits. Set both env vars\n' >&2
    printf 'in the Render dashboard before deploying.\n\n' >&2
    exit 1
fi

mkdir -p /etc/nginx
htpasswd -bc /etc/nginx/.htpasswd "${BASIC_AUTH_USER}" "${BASIC_AUTH_PASSWORD}"
# World-readable so nginx's unprivileged worker processes can read it.
# (It contains only a bcrypt/APR1 hash inside the container, not the plaintext.)
chmod 644 /etc/nginx/.htpasswd
step "Basic Auth credentials written for user '${BASIC_AUTH_USER}'."

# ── 3. Render the nginx config from the template ────────────────────────────
# Use envsubst with an explicit filter so only ${PORT} is substituted; nginx's
# own $host, $remote_addr, $http_upgrade, $connection_upgrade, $scheme,
# $proxy_add_x_forwarded_for etc. are NOT touched.
TEMPLATE="/app/deploy/render/nginx.conf.template"
OUT="/etc/nginx/nginx.conf"

if [[ ! -f "${TEMPLATE}" ]]; then
    printf '\n[FATAL] nginx template not found at %s\n' "${TEMPLATE}" >&2
    exit 1
fi

envsubst '${PORT}' < "${TEMPLATE}" > "${OUT}"
step "Nginx config rendered to ${OUT} (PORT=${PORT})."

# Quick smoke test: nginx -t parses the generated config without loading it.
# Non-fatal config sanity check — a failure here shouldn't abort boot,
# since the real `nginx -g 'daemon off;'` below will surface config errors.
if nginx -t -c "${OUT}"; then
    step "Nginx config test passed."
else
    step "WARNING: 'nginx -t' reported an issue; continuing to the real start (see any error above)."
fi

# ── 4. Build FAISS indexes via `regent ingest` ──────────────────────────────
# Best-effort: if it fails we keep going so /health still answers and the
# operator can read the error in the dashboard logs.
step "Running 'regent ingest' to build FAISS indexes (best-effort)…"
if regent ingest; then
    step "'regent ingest' completed successfully."
else
    step "WARNING: 'regent ingest' failed — the UI will return no answers until this is fixed. See the trace above."
fi

# ── 5. Start the FastAPI backend on loopback ────────────────────────────────
step "Starting FastAPI backend on 127.0.0.1:8000…"
regent serve --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!
step "Backend PID: ${BACKEND_PID}"

# Wait up to ~40 s for /health. Render's own health check hits /health too.
HEALTH_URL="http://127.0.0.1:8000/health"
DEADLINE=$(( $(date +%s) + 40 ))
HEALTHY=0
while [[ $(date +%s) -lt ${DEADLINE} ]]; do
    if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
        step "FATAL: backend process exited before becoming healthy. Check Azure / Postgres env vars in the dashboard."
        exit 1
    fi
    if curl -fsS -o /dev/null "${HEALTH_URL}"; then
        HEALTHY=1
        break
    fi
    sleep 1
done

if [[ "${HEALTHY}" -ne 1 ]]; then
    step "WARNING: backend did not respond on ${HEALTH_URL} within 40s. Continuing so the rest of the stack starts; check the backend stdout above."
else
    step "Backend is healthy at ${HEALTH_URL}."
fi

# ── 6. Start Streamlit on loopback ───────────────────────────────────────────
# REGENT_API_URL tells the UI where to find the backend. The default in the
# UI is http://127.0.0.1:8000, which is exactly what we want here, so we
# export it explicitly to make it self-documenting.
export REGENT_API_URL="http://127.0.0.1:8000"

step "Starting Streamlit UI on 127.0.0.1:8501 (REGENT_API_URL=${REGENT_API_URL})…"
streamlit run ui/regent_ui.py \
    --server.port 8501 \
    --server.address 127.0.0.1 \
    --server.headless true \
    --server.enableCORS false \
    --server.enableXsrfProtection false \
    &
UI_PID=$!
step "Streamlit PID: ${UI_PID}"

# Make sure the children get cleaned up if nginx ever exits.
cleanup() {
    step "Shutting down (backend=${BACKEND_PID}, streamlit=${UI_PID})…"
    kill "${UI_PID}" 2>/dev/null || true
    kill "${BACKEND_PID}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# ── 7. Run nginx in the foreground so the container stays alive on PID 1 ────
step "Handing over to nginx (foreground, daemon off)…"
exec nginx -g 'daemon off;'

#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# scripts/test.sh
# Run the full quality gate locally: ruff → mypy → pytest (with coverage).
#   - Forces REGENT_EMBEDDING_PROVIDER=fake so the suite is hermetic (no Azure,
#     no Postgres needed) — exactly what CI does.
#   - Continues through all stages even if one fails, then exits non-zero if
#     anything failed. Prints a summary at the end.
#   - Headline test: tests/test_acl_isolation.py (access-control red-team).
#
# Usage:
#   scripts/test.sh                # run everything
#   scripts/test.sh -k acl         # pass extra args to pytest
#   scripts/test.sh tests/test_retrieval.py -x
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

if [[ ! -f "${REPO_ROOT}/.venv/bin/activate" ]]; then
  echo "✗ No .venv found at ${REPO_ROOT}/.venv"
  echo "  Run scripts/setup.sh first to create the virtualenv and install deps."
  exit 1
fi

# shellcheck disable=SC1091
source "${REPO_ROOT}/.venv/bin/activate"

# Hermetic: no network, no Azure, no Postgres. Matches CI.
export REGENT_EMBEDDING_PROVIDER=fake

PYTEST_EXTRA_ARGS=("$@")
if [[ ${#PYTEST_EXTRA_ARGS[@]} -eq 0 ]]; then
  PYTEST_CMD=(pytest -q --cov=regent --cov-report=term-missing)
else
  # When the user passes their own args, still keep coverage on by default
  # unless they explicitly disabled it.
  PYTEST_CMD=(pytest -q --cov=regent --cov-report=term-missing "${PYTEST_EXTRA_ARGS[@]}")
fi

# Per-stage pass/fail tracking.
FAILED_STAGES=()

run_stage() {
  local name="$1"; shift
  echo
  echo "════════════════════════════════════════════════════════════════════"
  echo "  $name"
  echo "════════════════════════════════════════════════════════════════════"
  if "$@"; then
    echo "  ✓ $name  PASSED"
  else
    local rc=$?
    echo "  ✗ $name  FAILED (exit $rc)"
    FAILED_STAGES+=("${name} (exit ${rc})")
  fi
}

# ── 1. ruff ──────────────────────────────────────────────────────────────────
# We don't `set -e` out of run_stage, so lint failures don't mask test runs.
run_stage "ruff check src tests" \
  ruff check src tests

# ── 2. mypy ──────────────────────────────────────────────────────────────────
run_stage "mypy" \
  mypy

# ── 3. pytest + coverage ─────────────────────────────────────────────────────
# Emphasize the access-control red-team suite in the header.
echo
echo "────────────────────────────────────────────────────────────────────"
echo "  pytest (incl. ACL red-team: tests/test_acl_isolation.py)"
echo "────────────────────────────────────────────────────────────────────"
run_stage "pytest" "${PYTEST_CMD[@]}"

# ── Summary ──────────────────────────────────────────────────────────────────
echo
echo "════════════════════════════════════════════════════════════════════"
echo "  TEST SUMMARY"
echo "════════════════════════════════════════════════════════════════════"
if [[ ${#FAILED_STAGES[@]} -eq 0 ]]; then
  echo "  All stages passed: ruff, mypy, pytest (incl. ACL red-team)."
  exit 0
else
  echo "  FAILED STAGES:"
  for s in "${FAILED_STAGES[@]}"; do
    echo "    - ${s}"
  done
  exit 1
fi

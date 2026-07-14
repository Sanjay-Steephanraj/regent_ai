# ─────────────────────────────────────────────────────────────────────────────
# scripts/test.ps1
# Run the full quality gate locally: ruff -> mypy -> pytest (with coverage).
#   - Forces REGENT_EMBEDDING_PROVIDER=fake so the suite is hermetic (no Azure,
#     no Postgres needed) -- exactly what CI does.
#   - Continues through all stages even if one fails, then exits non-zero if
#     anything failed. Prints a summary at the end.
#   - Headline test: tests/test_acl_isolation.py (access-control red-team).
#
# Usage:
#   .\scripts\test.ps1                  # run everything
#   .\scripts\test.ps1 -k acl           # pass extra args to pytest
#   .\scripts\test.ps1 tests\test_retrieval.py -x
#
# Mirrors scripts/test.sh (bash / WSL / Linux).
# ─────────────────────────────────────────────────────────────────────────────
# We do NOT set $ErrorActionPreference = 'Stop' at the top: a stage failure
# should not abort the script before the other stages and the summary run.
$ErrorActionPreference = 'Continue'

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$Activate = Join-Path $RepoRoot '.venv\Scripts\Activate.ps1'
if (-not (Test-Path $Activate)) {
  Write-Host "ERROR: No .venv found at $RepoRoot\.venv"
  Write-Host '  Run .\scripts\setup.ps1 first to create the virtualenv and install deps.'
  exit 1
}
. $Activate

# Hermetic: no network, no Azure, no Postgres. Matches CI.
$env:REGENT_EMBEDDING_PROVIDER = 'fake'

# Accept optional extra args forwarded to pytest (e.g. -k acl, a path, -x, ...).
# $args is automatic and contains all unbound positional args.
$PytestExtra = @()
if ($args -and $args.Count -gt 0) {
  $PytestExtra = @($args)
}

# Per-stage pass/fail tracking.
$Script:FailedStages = New-Object System.Collections.Generic.List[string]

function Invoke-Stage {
  param(
    [Parameter(Mandatory = $true)] [string] $Name,
    [Parameter(Mandatory = $true)] [string] $Command,
    [Parameter(Mandatory = $true)] [string[]] $CommandArgs
  )
  Write-Host ''
  Write-Host '===================================================================='
  Write-Host "  $Name"
  Write-Host '===================================================================='
  # Run via & (call operator) so $LASTEXITCODE is captured.
  & $Command @CommandArgs
  $rc = $LASTEXITCODE
  if ($rc -eq 0 -or $null -eq $rc) {
    Write-Host "  PASS  $Name"
  } else {
    Write-Host "  FAIL  $Name (exit $rc)"
    $Script:FailedStages.Add("$Name (exit $rc)") | Out-Null
  }
}

# ── 1. ruff ──────────────────────────────────────────────────────────────────
Invoke-Stage -Name 'ruff check src tests' -Command 'ruff' -CommandArgs @('check', 'src', 'tests')

# ── 2. mypy ──────────────────────────────────────────────────────────────────
Invoke-Stage -Name 'mypy' -Command 'mypy' -CommandArgs @()

# ── 3. pytest + coverage ─────────────────────────────────────────────────────
# Emphasize the access-control red-team suite in the header.
Write-Host ''
Write-Host '--------------------------------------------------------------------'
Write-Host '  pytest (incl. ACL red-team: tests\test_acl_isolation.py)'
Write-Host '--------------------------------------------------------------------'
$PytestArgs = @('-q', '--cov=regent', '--cov-report=term-missing') + $PytestExtra
Invoke-Stage -Name 'pytest' -Command 'pytest' -CommandArgs $PytestArgs

# ── Summary ──────────────────────────────────────────────────────────────────
Write-Host ''
Write-Host '===================================================================='
Write-Host '  TEST SUMMARY'
Write-Host '===================================================================='
if ($Script:FailedStages.Count -eq 0) {
  Write-Host '  All stages passed: ruff, mypy, pytest (incl. ACL red-team).'
  exit 0
} else {
  Write-Host '  FAILED STAGES:'
  foreach ($s in $Script:FailedStages) {
    Write-Host "    - $s"
  }
  exit 1
}

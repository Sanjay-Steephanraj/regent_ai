# Regent AI — Testing Report Guide

> A step-by-step guide you can follow (and paste into your report) to verify
> Regent AI end-to-end: environment setup, automated tests, manual CLI checks
> that demonstrate the access-control property, and the public demo via ngrok.

## What Regent AI is

Regent AI is a **role-aware Retrieval-Augmented Generation (RAG) assistant**.
It ingests an organization's documents (handbooks, HR policies, coaching
guides, …) and serves grounded answers **filtered by the asker's role**.

The critical security property — and the headline of this report — is that
**access control is enforced at retrieval time, not just at prompt time**.
Each role has its own FAISS index built from only the documents that role
is allowed to see (driven by `config/acl_matrix.yaml` and per-section role
tags), and every query is routed to the index for the *current user's role*.
A parent asking about HR salary bands, for example, must get nothing back —
because no HR document was ever indexed for `parent`. This is the behavior
`tests/test_acl_isolation.py` red-teams.

---

## Prerequisites

| Tool                  | Why                                                                                       |
| --------------------- | ----------------------------------------------------------------------------------------- |
| **Python 3.11+**      | Project `requires-python = ">=3.11"`.                                                     |
| **Docker + Compose**  | Runs the Postgres 16 metadata store (`docker compose up -d`).                             |
| **ngrok**             | Exposes the local Streamlit UI to the public internet for the demo.                       |
| **Azure OpenAI**      | An Azure OpenAI resource with an **embeddings deployment** (e.g. `text-embedding-3-small`) and, for generated answers, a **chat deployment** (e.g. `gpt-4o`). |
| **`.env`**            | Copied from `.env.example` by `scripts/setup.sh`.                                          |

**Offline alternative.** If you don't have an Azure resource, or don't want
network calls during testing, the suite supports a deterministic `fake`
embedding provider — no keys, no Postgres, no spend. Set
`REGENT_EMBEDDING_PROVIDER=fake` in `.env` (or `export` it before running).
The test suite does this automatically.

---

## Quick start (the four scripts)

All four helper scripts live in `scripts/`. Make them executable once:

```bash
chmod +x scripts/*.sh
```

Then, in order:

| #   | Command (run from repo root)        | What it does                                                                                                                  |
| --- | ----------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| 1   | `scripts/setup.sh`                  | Creates `.venv`, `pip install -e ".[dev,ui,api]"`, copies `.env.example` → `.env` if missing, starts Postgres via `docker compose up -d`. |
| 2   | `scripts/test.sh`                   | Runs the hermetic quality gate: `ruff check src tests` → `mypy` → `pytest -q --cov=regent --cov-report=term-missing` (with the ACL red-team test highlighted). |
| 3   | `scripts/run.sh`                    | Validates `.env`, ensures Postgres is up, runs `regent ingest` to build per-role FAISS indexes, then starts the **FastAPI backend** in the background and **Streamlit UI** in the foreground on `0.0.0.0:8501`. |
| 4   | `scripts/host.sh` *(second terminal)* | Starts an `ngrok http 8501` tunnel and prints the public https URL. **Stop it (Ctrl+C) when you're done.** |

### Step-by-step

```bash
# 1. One-time setup
chmod +x scripts/*.sh
scripts/setup.sh

# 2. Edit .env before anything that touches Azure.
#    Fill in AT LEAST:
#       AZURE_OPENAI_ENDPOINT              (e.g. https://YOUR-RESOURCE.openai.azure.com)
#       AZURE_OPENAI_API_KEY                (your key — keep it secret)
#       AZURE_OPENAI_EMBEDDING_DEPLOYMENT   (the *deployment name* from Azure portal;
#                                            case-sensitive, may differ from the model name)
#       REGENT_EMBEDDING_DIM                MUST match the deployment:
#                                             text-embedding-3-small → 1536
#                                             text-embedding-3-large → 3072
#    For generated answers, also set AZURE_OPENAI_CHAT_DEPLOYMENT (default gpt-4o).
#    For fully offline / no-Azure dev, set:  REGENT_EMBEDDING_PROVIDER=fake
$EDITOR .env

# 3. Quality gate (hermetic — no Azure, no Postgres needed)
scripts/test.sh

# 4. Run the app (ingest → API backend → Streamlit UI)
scripts/run.sh

# 5. In a SECOND terminal, expose it publicly
scripts/host.sh
```

---

## Running on native Windows (PowerShell)

The `.sh` scripts above are for WSL / Linux. On **native Windows PowerShell**
(5.1 or PowerShell 7) use the matching `.ps1` scripts in the same `scripts/`
folder. The behavior is identical.

### Execution policy

Windows PowerShell may block `.ps1` files from running. In each new
PowerShell session, run one of:

```powershell
# Option A: relax the policy for the current process only (recommended)
Set-ExecutionPolicy -Scope Process -Bypass

# Option B: launch a single script without changing any policy
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

> The scripts do **not** call `Set-ExecutionPolicy` themselves; you control
> it from the shell. This avoids persistent machine-wide changes.

### Quick start (Windows paths)

```powershell
cd C:\Users\sanja\Documents\regent_ai\regent_ai
Set-ExecutionPolicy -Scope Process -Bypass

.\scripts\setup.ps1
notepad .env   # fill Azure vars (AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, AZURE_OPENAI_EMBEDDING_DEPLOYMENT, REGENT_EMBEDDING_DIM)

.\scripts\test.ps1
.\scripts\run.ps1
# second PowerShell window:
.\scripts\host.ps1
```

### What each `.ps1` script does

| Script | Purpose (mirrors the `.sh` version) |
| --- | --- |
| `.\scripts\setup.ps1` | Creates `.venv`, runs `pip install -e ".[dev,ui,api]"`, copies `.env.example` → `.env` if missing (never overwrites), and starts Postgres via `docker compose up -d`. Safe to re-run. |
| `.\scripts\test.ps1` | Runs the hermetic quality gate in order: `ruff check src tests` → `mypy` → `pytest -q --cov=regent --cov-report=term-missing` (with the ACL red-team test highlighted). All three stages run even if one fails; the script exits non-zero if anything failed. Forwards extra args to pytest, e.g. `.\scripts\test.ps1 -k acl`. |
| `.\scripts\run.ps1` | Validates `.env` (Azure vars if provider=`azure_openai`; secrets are never echoed), ensures Postgres is up, runs `regent ingest`, starts the **FastAPI backend** in the background with logs in `.run_logs\api.log`, polls `/health`, then starts the **Streamlit UI** in the foreground on `0.0.0.0:8501`. Kills the backend when Streamlit exits (try/finally). |
| `.\scripts\host.ps1` *(second terminal)* | Prints a security warning, then runs `ngrok http 8501` and prints the public https URL. **Stop it (Ctrl+C) when the demo is done.** |

### Postgres (Docker, not a local install)

You do **not** need PostgreSQL installed on your Windows host.
`docker compose up -d` (run by `setup.ps1` and `run.ps1`) **automatically
provisions** a Postgres 16 container named `regent-postgres`
(`postgres:16`, user/pass/db all `regent`, port 5432, with a healthcheck).
The only requirement is that **Docker Desktop is running**. The app reads
`REGENT_DATABASE_URL` from `.env` (default points at that local container).

### CLI test queries on Windows

The CLI examples in the **Manual / CLI testing** section below work
identically in PowerShell — the syntax is the same:

```powershell
regent roles
regent doctor
regent ingest
regent query --as parent "When is tuition due and what is the late fee?"
regent query --as parent "What are the salary bands?"        # must return nothing
regent ask   --as parent "When is tuition due and what is the late fee?"
```

Only the shell quoting differs (PowerShell uses double-quotes the same way
bash does for these commands; no escaping needed).

---

## Manual / CLI testing (the access-control demo)

After `scripts/run.sh` has finished its `regent ingest` step, the per-role
indexes live under `data/indexes/`. These CLI commands are the fastest way to
demonstrate — and screenshot — the access-control property.

```bash
# List the dev users / roles
regent roles
# → parent, faculty, coach, admin, parent_faculty

# Sanity-check Azure connectivity (only meaningful when provider=azure_openai)
regent doctor

# Rebuild indexes from data/documents
regent ingest
```

### Access-control test queries (paste these verbatim)

| #   | Command                                                                              | Expected outcome (for the report)                                                                                                                                          |
| --- | ------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | `regent query --as parent "When is tuition due and what is the late fee?"`           | Returns chunks from the **family handbook** (tuition policy section). ✅ Access granted.                                                                                    |
| 2   | `regent query --as admin "What are the salary bands?"`                               | Returns chunks from the **admin / HR policy** document. ✅ Access granted.                                                                                                  |
| 3   | **`regent query --as parent "What are the salary bands?"`**                          | **Returns NO chunks** (or "no results above similarity threshold"). ✅ **Access DENIED — this is the screenshot the report is judged on.**                                |
| 4   | `regent query --as coach "What is the U16 athletic policy?"`                         | Returns the **coach / athletics policy** chunks. ✅                                                                                                                        |
| 5   | `regent query --as faculty "What is the U16 athletic policy?"`                       | Returns either **nothing** or only faculty-visible overlap — must NOT include coach-only material. ✅                                                                        |
| 6   | `regent ask   --as parent "When is tuition due and what is the late fee?"`           | With Azure chat configured: a grounded answer that **cites the family handbook chunk(s)** and does not invent. Without chat configured: the CLI defers and shows sources. |

> **Note on the command line.** The verified CLI is `regent query` / `regent ask`.
> The double-quoted text is the query; `--as <role>` selects the per-role index.
> If your local build uses a slightly different flag, capture the equivalent
> invocation; what matters for the report is the **role mismatch → empty result**.

### What "PASS" looks like in the report

* Rows 1, 2, 4, 5: each returns 1+ chunks, top similarity above the configured
  `REGENT_SIMILARITY_THRESHOLD` (default 0.30), and the chunk metadata's
  `allowed_roles` includes the requesting role.
* Row 3: the CLI prints "no results" / empty list / "defer: no supporting
  chunks", and **the response contains zero chunks whose `allowed_roles`
  includes `parent`**. This is the access-control red-team result.

---

## Automated tests (what `scripts/test.sh` runs)

`scripts/test.sh` runs the same three stages as CI, in order, hermetically
(`REGENT_EMBEDDING_PROVIDER=fake`, no Postgres, no keys):

1. **`ruff check src tests`** — lint (E/F/I/B/UP/W).
2. **`mypy`** — strict type-check against `regent/`.
3. **`pytest -q --cov=regent --cov-report=term-missing`** — full unit + integration suite with coverage.

### Key test files

| File                              | What it covers                                                                                              |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| **`tests/test_acl_isolation.py`** | **Access-control red-team.** Tries every cross-role query that *should* return nothing and asserts it does. **This is the regression that protects the headline property.** |
| `tests/test_retrieval.py`         | Vector search behavior, similarity threshold, top-k, role routing.                                          |
| `tests/test_chunker.py`           | Token-aware chunking, overlap, boundaries.                                                                  |
| `tests/test_generation.py`        | Grounded answer generation: cites sources, defers when no supporting chunks, refuses to invent.             |
| `tests/test_api.py`               | FastAPI endpoints, `X-Regent-User` header auth, upload → ingest → query flow.                                |

The suite is **hermetic**: it uses the `fake` embedding provider and in-memory
metadata, so results are reproducible across machines and CI runs.

### Useful invocations

```bash
scripts/test.sh                        # full gate
scripts/test.sh -k acl                 # just the ACL red-team
scripts/test.sh -k retrieval -x        # stop on first failure
scripts/test.sh tests/test_api.py      # a single file
```

---

## Hosting (two-process architecture)

Regent AI is deliberately split into **two processes**:

| Process               | Command                                                | Port     | Role                                                                |
| --------------------- | ------------------------------------------------------ | -------- | ------------------------------------------------------------------- |
| **FastAPI backend**   | `regent serve --host 127.0.0.1 --port 8000`            | `8000`   | Does *all* the work: ingestion, retrieval, generation, auth.        |
| **Streamlit UI**      | `streamlit run ui/regent_ui.py`                        | `8501`   | A **pure HTTP client**. Reads only `REGENT_API_URL` (default `http://127.0.0.1:8000`). Sends `X-Regent-User: <role>` after the user picks a role on the Login page. |

`scripts/run.sh` starts both: the API in the background (pidfile in `/tmp`,
logs in `.run_logs/api.log`, with `/health` polling), then the UI in the
foreground bound to `0.0.0.0:8501` so it can be tunneled. On Ctrl+C it
kills the backend and cleans up the pidfile.

`scripts/host.sh` is the public-demo step: it `exec`s `ngrok http 8501` and
prints the public https URL.

### Security warning (include verbatim in your report)

> The `admin` role is **self-asserted** — there is no password. Anyone who
> can reach the Login page can pick "admin", upload documents, and (with
> `azure_openai` configured) trigger Azure spend against your account.
> Only share the ngrok URL with the reviewer, and **stop the tunnel
> (Ctrl+C) the moment the demo is done**. If you don't want Azure spend
> exposed, restart `run.sh` with `REGENT_EMBEDDING_PROVIDER=fake` and
> re-attach the tunnel.

---

## What to include in your report

A good report has all of the following:

* [ ] **Setup transcript** — output of `scripts/setup.sh` (or a summary: venv created, deps installed, Postgres healthy, .env present).
* [ ] **`scripts/test.sh` summary block** — the final `TEST SUMMARY` line. Include the per-stage pass/fail status and the coverage line from `pytest --cov=regent`.
* [ ] **`regent doctor` output** — confirms Azure credentials and the configured embedding deployment / dim.
* [ ] **CLI access-control table** — copy the table from the *Manual / CLI testing* section above, fill in the actual result column (number of chunks returned, top similarity, or "no results"), and **screenshot the terminal showing row 3 (parent asking about salary bands) returning nothing**. This is the money shot.
* [ ] **ngrok public URL screenshot** — the browser pointed at the public https URL, on the Login page, and then logged in as `parent` asking the tuition question (with sources cited).
* [ ] **Coverage report** — the `--cov-report=term-missing` output (or at least the total %).
* [ ] **Security note** — copy the *Security warning* subsection above so the reviewer sees you understood the admin self-assertion risk.

---

## Troubleshooting

| Symptom                                                                                       | Likely cause / fix                                                                                                                                                          |
| --------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `✗ .env not found` from `run.sh`                                                              | `scripts/setup.sh` not run, or you ran it from the wrong directory. Copy `.env.example` to `.env` and fill it in.                                                           |
| `✗ Azure is not fully configured` from `run.sh`                                               | `AZURE_OPENAI_ENDPOINT` or `AZURE_OPENAI_API_KEY` is empty. Edit `.env`, **or** `export REGENT_EMBEDDING_PROVIDER=fake` and re-run for offline mode.                        |
| `Index … not found` / "empty results" right after `regent ingest`                             | You changed `REGENT_EMBEDDING_DIM` *after* an earlier ingest. Re-run `regent ingest`; the dim must match what was on disk.                                                  |
| `Streamlit can't reach backend` / requests hang on the UI                                     | Backend not started (run `scripts/run.sh`, don't launch the UI alone), or `REGENT_API_URL` is wrong. The UI does **not** read `.env` — set `REGENT_API_URL=http://127.0.0.1:8000` in the shell that launches Streamlit, or rely on `run.sh` to set it. |
| `docker compose up -d` fails or Postgres never becomes healthy                                | Docker Desktop not running, or port 5432 already in use. `docker compose ps`, then `docker compose logs postgres`.                                                          |
| `ngrok: command not found` from `host.sh`                                                     | Install from <https://ngrok.com/download>, then `ngrok config add-authtoken <YOUR_TOKEN>`.                                                                                  |
| `ngrok` starts but prints an auth error                                                       | You haven't set the authtoken. Get one from the ngrok dashboard and run `ngrok config add-authtoken <YOUR_TOKEN>`.                                                          |
| `pytest` fails with `ModuleNotFoundError: regent`                                            | You skipped `pip install -e ".[dev,ui,api]"`. Re-run `scripts/setup.sh`.                                                                                                    |
| `mypy` complains but `pytest` is green                                                        | Stricter type rules than runtime checks; record the failure in the report and (if real) fix in `src/regent/`. Don't downgrade `mypy` to make the report green.                |
| `regent ask` returns "defer" / shows sources only                                             | Azure chat deployment not configured (`AZURE_OPENAI_CHAT_DEPLOYMENT`), or generation is intentionally deferred when retrieval is weak. Configure the chat deployment, or document the deferral as expected behavior. |

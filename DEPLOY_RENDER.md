# Deploying Regent AI to Render.com

A weekend-friendly guide to put the whole app on the public internet behind
HTTP Basic Auth, with zero changes to the source code.

---

## What you get

- One Render **web service** running a single Docker image that contains:
  - **Nginx** as the public entrypoint (binds to `0.0.0.0:$PORT`, plain
    HTTP — Render terminates TLS at the edge).
  - **FastAPI backend** (`regent.api.main:app`) on loopback `127.0.0.1:8000`.
  - **Streamlit UI** (`ui/regent_ui.py`) on loopback `127.0.0.1:8501`.
- One Render **managed Postgres** database.
- An always-on public HTTPS URL, gated by HTTP Basic Auth.
- The Streamlit UI's normal in-app "pick a role" login sits **behind** the
  Basic Auth wall.

> **Free-tier caveats** (acceptable for a weekend test):
> - The web service **sleeps after ~15 minutes of no traffic**. First hit
>   after idle takes 30-60 s to spin back up.
> - The free Postgres **expires in ~30 days** and its data is deleted.
> - The filesystem is **ephemeral** — the FAISS index is rebuilt on every
>   cold start by the entrypoint running `regent ingest`. Postgres holds
>   the metadata.

---

## Prerequisites

- This repo pushed to **GitHub** (Render deploys from Git).
- A free [Render.com](https://render.com) account.
- An **Azure OpenAI** resource with at least one embedding deployment and
  one chat deployment, plus the endpoint URL and API key. *(Or plan to run
  with `REGENT_EMBEDDING_PROVIDER=fake` — see "Offline option" below.)*

---

## Step 1 — Push the repo to GitHub

```bash
cd regent_ai
git add .
git commit -m "Add Render deploy files (Dockerfile, nginx template, render.yaml)"
git push origin main
```

> **DO NOT commit your `.env` file.** It holds the Azure key. Confirm it is
> in `.gitignore` (it already is in this repo). On Render, secrets come
> from the dashboard, not from `.env`.

---

## Step 2 — Create the Blueprint

1. In the Render dashboard: **New +** → **Blueprint**.
2. Connect your GitHub account and pick the `regent_ai` repo.
3. Render reads `render.yaml` and previews one web service and one Postgres.
4. Click **Apply**. Render will:
   - Create the Postgres (`regent-db`, free plan).
   - Create the web service (`regent-ai`, free plan, Docker runtime).
   - Wire `REGENT_DATABASE_URL` automatically via `fromDatabase`.

---

## Step 3 — Enter the secret env vars in the dashboard

Open the `regent-ai` service → **Environment** tab. For each of these,
click **Add Secret** and paste the value:

| Variable                              | What to put                                                  |
| ------------------------------------- | ------------------------------------------------------------ |
| `AZURE_OPENAI_ENDPOINT`               | `https://<your-resource>.openai.azure.com/`                   |
| `AZURE_OPENAI_API_KEY`                | the Azure key (treat like a password)                        |
| `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`   | the **deployment name** (not the model name), e.g. `text-embedding-3-small` |
| `AZURE_OPENAI_CHAT_DEPLOYMENT`        | e.g. `gpt-4o` (or your chat deployment's name)               |
| `BASIC_AUTH_PASSWORD`                 | a strong password — the manager will type this in their browser |

The other env vars (`REGENT_EMBEDDING_PROVIDER`, `AZURE_OPENAI_API_VERSION`,
`REGENT_EMBEDDING_DIM`, `BASIC_AUTH_USER`, `REGENT_LOG_LEVEL`) are already
populated from `render.yaml` and editable but not secret.

> **`REGENT_EMBEDDING_DIM` must match your embedding deployment:**
> - `text-embedding-3-small` → **1536**
> - `text-embedding-3-large` → **3072**
>
> If they don't match, `regent ingest` will fail with a dim error.

**Save changes** — Render redeploys automatically.

---

## Step 4 — Watch it boot

Open the service's **Logs** tab. You should see the entrypoint print, in order:

```
=== [entrypoint] Database URL normalized: postgresql+psycopg://… ===
=== [entrypoint] Basic Auth credentials written for user 'manager'. ===
=== [entrypoint] Nginx config rendered … ===
=== [entrypoint] Running 'regent ingest' to build FAISS indexes … ===
=== [entrypoint] Starting FastAPI backend on 127.0.0.1:8000 … ===
=== [entrypoint] Backend is healthy at http://127.0.0.1:8000/health. ===
=== [entrypoint] Starting Streamlit UI on 127.0.0.1:8501 … ===
=== [entrypoint] Handing over to nginx (foreground, daemon off) … ===
```

Once `nginx -t` passes and `Backend is healthy` shows, the public URL works.

---

## Step 5 — Open the URL and log in

1. The public URL looks like `https://regent-ai.onrender.com`.
2. Your browser pops the **HTTP Basic Auth** prompt:
   - Username: `manager` (or whatever you set `BASIC_AUTH_USER` to)
   - Password: the `BASIC_AUTH_PASSWORD` you set in the dashboard
3. You land on the **Streamlit Login page** — pick a role (e.g. *manager*,
   *employee*, *admin*). The app sends the role via the `X-Regent-User`
   header to the backend.
4. Use **Ask** to query the knowledge base.

> **Hand-off:** give the manager the `https://regent-ai.onrender.com` URL
> plus the Basic Auth username + password. The in-app "admin" role is
> still self-asserted (no app-level password), but it's now safely behind
> the Basic Auth wall, so only someone who already passed Basic Auth can
> pick it.

---

## Security notes

- **Basic Auth is the gate.** The app's own `admin` role has no password —
  that's why the Nginx-level Basic Auth exists. If you remove it, anyone
  on the internet can pick "admin" and burn your Azure credits.
- **Rotate the Azure key** after testing. Azure portal → your resource →
  Keys and Endpoint → regenerate.
- **Suspend the service** when you're done (Settings → Suspend Service)
  to stop any cold-start / health-check spend.
- **The Azure key must never be in the repo.** It goes only into the
  Render dashboard, encrypted at rest.

---

## Offline option (zero Azure spend)

You can run the whole stack with a deterministic fake embedder — retrieval
and ACL enforcement still work exactly the same, only the final answer
generation is deferred/sourced.

In the Render dashboard, set:

```
REGENT_EMBEDDING_PROVIDER = fake
```

Save. No Azure env vars are required in this mode. (The key/idempotent
code paths in the entrypoint will tolerate having the Azure env vars
empty.)

---

## Troubleshooting

| Symptom                                    | Likely cause / fix                                                                                  |
| ------------------------------------------ | --------------------------------------------------------------------------------------------------- |
| **Build fails** in Render logs             | Check the Dockerfile logs — usually a missing system dep or a pip resolver hiccup. Rebuild from the **Manual Deploy** button. |
| **Health check failing** (`/health` 5xx)   | The backend didn't start. Scroll up in the logs for the Azure / Postgres error. The entrypoint continues past failed ingest — that won't block `/health`. |
| **DB connection errors**                   | Scheme normalization. Confirm `render.yaml` still has `fromDatabase` wired to `regent-db`. The entrypoint rewrites `postgres://` / `postgresql://` to `postgresql+psycopg://` automatically. |
| **Browser keeps asking for Basic Auth**    | Wrong `BASIC_AUTH_USER` / `BASIC_AUTH_PASSWORD`. Re-enter in the dashboard and save.                |
| **Streamlit page is blank**                | Almost always a missing WebSocket upgrade — but this is already handled by the `map $http_upgrade $connection_upgrade` block in the nginx template. If it persists, force a redeploy. |
| **`regent ingest` fails / empty answers**  | Usually a dim/deployment-name mismatch. Verify `REGENT_EMBEDDING_DIM` matches your Azure deployment (1536 vs 3072) and that `AZURE_OPENAI_EMBEDDING_DEPLOYMENT` matches the deployment **name**, not the model name. |
| **First request is slow**                  | Free-tier cold start. Subsequent requests are fast. Upgrade to a paid plan for always-on.            |
| **`psql: command not found` errors**       | Render CLI's `psql` connects via the dashboard. Locally use `psql "$(render services list --output json …)"` or the dashboard's "Connect" → "External Connection" string. |

---

## File map (what got added)

| Path                                   | Purpose                                                                                  |
| -------------------------------------- | ---------------------------------------------------------------------------------------- |
| `Dockerfile`                           | `python:3.11-slim` + nginx + htpasswd + envsubst. `pip install -e ".[api,ui]"`.          |
| `deploy/render/entrypoint.sh`          | Normalizes the DB URL, writes `.htpasswd`, renders the nginx template, runs `regent ingest`, starts FastAPI + Streamlit, execs nginx in foreground. |
| `deploy/render/nginx.conf.template`    | Public Nginx config. Binds `0.0.0.0:${PORT}`. Basic Auth on everything except `/health`. Routes `/api/` → FastAPI, `/` → Streamlit (with WebSocket upgrade). |
| `render.yaml`                          | Render Blueprint: one `web` service (Docker) + one `free` Postgres.                      |
| `DEPLOY_RENDER.md`                     | This guide.                                                                              |

No files under `src/`, `tests/`, `ui/`, `config/`, `pyproject.toml`, or
`docker-compose.yml` were modified.

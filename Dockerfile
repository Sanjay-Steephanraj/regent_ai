# ─────────────────────────────────────────────────────────────────────────────
# Regent AI — Render.com production image
#
# Runs three processes under one container:
#   1. FastAPI backend  (regent.api.main:app) on 127.0.0.1:8000
#   2. Streamlit UI     (ui/regent_ui.py)      on 127.0.0.1:8501
#   3. Nginx reverse-proxy + HTTP Basic Auth on 0.0.0.0:$PORT
#
# Render injects $PORT (commonly 10000) at runtime. Nginx is the only public
# listener; FastAPI and Streamlit are loopback-only.
# ─────────────────────────────────────────────────────────────────────────────

FROM python:3.11-slim

# System packages. faiss-cpu ships manylinux wheels but links against libgomp;
# nginx + apache2-utils for the reverse proxy and htpasswd; gettext-base for
# envsubst (to render the nginx config template at container start); curl for
# health-check polling in the entrypoint.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        nginx \
        apache2-utils \
        gettext-base \
        curl \
        libgomp1 \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# App lives at /app — matches what the entrypoint expects when it runs
# `streamlit run ui/regent_ui.py` (the UI script is a loose file at repo root).
WORKDIR /app

# Copy the whole repo. pyproject uses hatchling with packages=["src/regent"],
# so a plain `pip install -e .` from /app picks up src/regent correctly and
# exposes the `regent` console script defined in [project.scripts].
COPY . /app

# Editable install with the two extras the stack needs at runtime.
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -e ".[api,ui]"

# Make sure the FAISS index output dir exists (it is ephemeral on Render free
# tier, so the entrypoint rebuilds it via `regent ingest` on every cold start).
RUN mkdir -p /app/data/indexes

# Make sure the entrypoint is executable. We chmod in the image because the
# host filesystem here is Windows-mounted and cannot preserve +x reliably.
RUN chmod +x /app/deploy/render/entrypoint.sh

# Informational only — Render overrides the port via $PORT at runtime.
EXPOSE 10000

ENTRYPOINT ["/app/deploy/render/entrypoint.sh"]

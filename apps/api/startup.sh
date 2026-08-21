#!/usr/bin/env bash
# Azure App Service (Linux, code-based/Oryx deployment) startup command for
# the API. Paste the single gunicorn line below into the App Service's
# Configuration > General settings > "Startup Command" field, or point the
# App Service at this file directly (it runs from the app's deployed root,
# apps/api, after Oryx's build step has installed dependencies from
# pyproject.toml).
#
# Worker sizing is for a Basic B1 plan (1 core / 1.75 GB RAM): 2 Uvicorn
# workers is the practical ceiling for that plan (each worker is a full
# Python/FastAPI process) - going higher risks memory pressure/OOM kills
# under B1's limit, not a throughput win. --timeout 120 gives slower
# Azure SQL calls headroom beyond gunicorn's 30s default without masking a
# genuinely hung worker forever.
#
# Migrations are NOT run here - see database/migrations (Alembic) and the
# operator command in the deployment report; running them on every
# instance start/scale-out would race multiple instances against the same
# schema change.
set -euo pipefail

exec gunicorn app.main:app \
    --worker-class uvicorn.workers.UvicornWorker \
    --workers 2 \
    --bind 0.0.0.0:8000 \
    --timeout 120 \
    --access-logfile - \
    --error-logfile -

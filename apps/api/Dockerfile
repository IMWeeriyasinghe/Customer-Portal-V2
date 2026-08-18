FROM python:3.12-slim AS base

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl gnupg gcc g++ unixodbc-dev \
    && curl https://packages.microsoft.com/keys/microsoft.asc | tee /etc/apt/trusted.gpg.d/microsoft.asc \
    && curl https://packages.microsoft.com/config/debian/12/prod.list > /etc/apt/sources.list.d/mssql-release.list \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY app ./app

RUN pip install --no-cache-dir .

COPY . .

ENV ENVIRONMENT=prod \
    PYTHONUNBUFFERED=1

EXPOSE 8000

# Migrations are applied by a separate release step (see docs/DEPLOYMENT_RUNBOOK.md),
# not automatically on container start — a controlled, auditable release job
# applies the matching Alembic revision before/with the matching API release
# (FLOW.md §15).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

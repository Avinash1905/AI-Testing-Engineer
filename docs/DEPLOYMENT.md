# Deployment

## Local Development

```bash
python -m aite.cli serve --host 127.0.0.1 --port 8000 --reload
```

Frontend dev server:

```bash
cd frontend
npm install
npm run dev
```

## Docker Compose

```bash
docker compose -f infra/docker-compose.yml up --build
```

This initializes PostgreSQL 16 with `infra/sql/001_schema.sql` and starts the API on `http://localhost:8000`.

## Kubernetes / Helm

1. Create secret `aite-secrets` with key `database-url`.
2. Apply `infra/k8s/deployment.yaml` or configure chart values from `infra/helm/values.yaml`.
3. Verify `/health` and `/ready` probes report HTTP `200`.

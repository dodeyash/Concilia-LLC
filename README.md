# Expense Splitting Platform

Production-oriented expense splitting and repayment coordination, built as a web-first modular monorepo.

## Repository layout

```text
apps/web/          Next.js host and recipient experience
services/core/     FastAPI transactional core API
workers/receipt/   Python asynchronous receipt-processing worker
compose.yaml       Local PostgreSQL and Valkey services
```

The Python core API owns financial rules and authoritative state. The Python receipt worker proposes extracted data asynchronously; it never calculates allocations or marks payments complete.

## Prerequisites

- Node.js 22+
- npm 11+
- Python 3.12+
- Docker Desktop or another Compose-compatible runtime for PostgreSQL and Valkey

## First-time setup

```bash
cp .env.example .env
make install
docker compose up -d
```

`make install` creates `.venv.nosync` so macOS/iCloud does not offload Python
dependencies from the project environment.

## Run the components

In separate terminals:

```bash
make dev-web
make dev-api
make worker-health
```

- Web: [http://localhost:3000](http://localhost:3000)
- Web health: [http://localhost:3000/api/health](http://localhost:3000/api/health)
- Core API health: [http://localhost:8000/api/v1/health](http://localhost:8000/api/v1/health)
- OpenAPI docs: [http://localhost:8000/docs](http://localhost:8000/docs)

## Verification

```bash
make test
make lint
```

## Vercel preview

Import the repository as a Next.js project and set the root directory to
`apps/web`. Keep the default install and build commands so Vercel can use the
repository's npm workspace and lockfile.

Set these server-side environment variables for the deployment.

| Variable | Value |
| --- | --- |
| `CORE_API_URL` | HTTPS origin of the Python receipt API gateway |
| `CORE_API_TOKEN` | Bearer token accepted by the gateway |
| `HOST_PREVIEW_PASSWORD` | Password for the host preview, with username `preview` |

The gateway must accept the token on `/api/v1/receipts` routes and keep the
Python service private. Host pages require the preview password. Personalized
`/invite#…` links are accessible to guests without that password. The preview
supports receipt uploads up to 4 MB. Use the app's **Copy link** action to test a
guest flow before enabling automatic SMS.

Vercel hosts the frontend. Split records still live on the Python host, which
needs persistent storage for the invitation database.

## Current slice

The repository foundation is in place, along with the first financial domain feature: an
exact allocation preview API at `POST /api/v1/allocations/preview`. It supports equal and
percentage splits, assigns every minor currency unit, and applies stable largest-remainder
rounding to positive charges and negative discounts.

Authentication, receipt ingestion, persistence, and saved allocation snapshots remain
separate follow-up slices.

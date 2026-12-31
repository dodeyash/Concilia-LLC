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

## Current slice

The repository foundation is in place, along with the first financial domain feature: an
exact allocation preview API at `POST /api/v1/allocations/preview`. It supports equal and
percentage splits, assigns every minor currency unit, and applies stable largest-remainder
rounding to positive charges and negative discounts.

Authentication, receipt ingestion, persistence, and saved allocation snapshots remain
separate follow-up slices.

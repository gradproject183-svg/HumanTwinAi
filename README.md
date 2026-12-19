# HumanTwin AI

A mobile app (React Native + Expo) and a Python backend (FastAPI) that keep a **versioned digital twin** of a person,
recommend meals through a **fixed-rule safety gate**, and **simulate** the effect of food choices with validated models.
Graduation project, AASTMT College of Computing and IT.

- Rules for everyone working on the code: [`CLAUDE.md`](CLAUDE.md)
- Plan and specs: [`docs/plan/`](docs/plan), [`docs/increments/`](docs/increments)
- Where the work stands: [`docs/handoff/LATEST.md`](docs/handoff/LATEST.md)

## Layout
```
services/api      FastAPI app, Alembic migrations, tests (Python 3.12)
services/kg       Knowledge graph v5 (Ladybug, read-only; humantwin.lbug stored with Git LFS)
apps/mobile       Expo app (TypeScript, Expo Router)
apps/portal       Dietitian web portal (React, Vite); run it with: npm --workspace portal run dev
packages/api-client  TypeScript client generated from the API's OpenAPI schema
data/             FoodData Central scripts, meal catalogue, science tables (from Increment 2)
scripts/          make_env.py, generate_api_client.sh, ...
docs/             plan, increments, handoff reports, reference documentation
```

## 1. Install the tools (once)
macOS (Apple Silicon):
```bash
brew install git-lfs gh uv
git lfs install
brew install --cask docker-desktop      # then open Docker once and accept its terms
uv python install 3.12
```
Node.js: version in `.nvmrc` (26). Phone: install **Expo Go** from the Play Store (Android) or App Store (iPhone).

Windows: install Docker Desktop (with WSL2), Git for Windows with Git LFS, Python 3.12 (or `uv`), Node.js 26, then run
the same commands below in PowerShell or a WSL shell. Use `py scripts\make_env.py` to create `.env`.

## 2. Get the code and configure it
```bash
git clone <repository URL> humantwin && cd humantwin
git lfs pull                 # downloads services/kg/humantwin.lbug (71 MB)
python3 scripts/make_env.py  # creates .env with random development secrets (never committed)
```

## 3. Start the backend (one command)
```bash
docker compose up --build
```
This starts PostgreSQL 18 (with pgvector), Redis, MinIO (private bucket created by `minio-init`), the API and the RQ
worker. The API runs the database migrations on start.

- Health: <http://localhost:8000/api/v1/health> (status of every service and the knowledge graph counts)
- API docs: <http://localhost:8000/docs>
- MinIO console: <http://localhost:9001> (user and password: `S3_ACCESS_KEY` / `S3_SECRET_KEY` in `.env`)

Optional local photo model (Increment 3): `docker compose --profile local-vlm up`.

## 4. Run the app on a real phone
```bash
npm install
npm run mobile
```
Scan the QR code with Expo Go (Android) or the Camera app (iPhone). The phone must be on the **same Wi-Fi** as the
computer. The app finds the API automatically on port 8000 of the computer that serves it; to point it somewhere else
set `EXPO_PUBLIC_API_URL=http://<ip>:8000` before `npm run mobile`. The Today tab shows **"API connected"**, and
"See service details" lists every service and the knowledge graph counts.

## 5. Tests and checks
Backend (from `services/api`):
```bash
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy app
uv run pytest                      # unit + knowledge graph tests; integration tests run when the stack is up
```
The integration tests need the services from step 3; they read connection settings from the environment:
```bash
set -a; source ../../.env; set +a; uv run pytest -m integration
```
App (from the repository root):
```bash
npm --workspace mobile run typecheck
npm --workspace mobile run lint
npm --workspace mobile test
```
After changing an API endpoint, regenerate the client: `npm run generate:api` (commit `packages/api-client/src/schema.d.ts`).
CI (GitHub Actions) runs all of this on every push and pull request.

## Database migrations
```bash
cd services/api && set -a && source ../../.env && set +a
uv run alembic upgrade head        # apply
uv run alembic downgrade base      # remove everything
uv run alembic revision --autogenerate -m "describe the change"
```

## Troubleshooting
| Problem | Fix |
|---|---|
| App says "API not reachable" | Phone and computer on the same Wi-Fi; `docker compose ps` shows `api` healthy; allow incoming connections for Docker in the macOS firewall; or set `EXPO_PUBLIC_API_URL` to the computer's LAN IP. |
| Health shows `kg: down` | Run `git lfs pull`: without it `humantwin.lbug` is a small pointer file. |
| `port is already allocated` | Another PostgreSQL/Redis is running; stop it or change the port in `docker-compose.yml`. |
| Start from an empty database | `docker compose down -v` (deletes all local data), then `docker compose up --build`. |
| Expo Go says the project needs a newer SDK | Update Expo Go from the store. |

## Privacy rules in short
Personal data never goes in logs; photos only in the private bucket; `.env` is never committed; external model calls
receive only the minimum fields. See `CLAUDE.md` and `docs/plan/10_TESTING_QUALITY_SECURITY.md`.

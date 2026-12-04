---
name: run-vectorx
description: Build, run, test, and drive VectorX (FastAPI + Vue dashboard + Postgres). Use when asked to start/run VectorX, bring up the demo stack, seed demo data, screenshot the dashboard, or smoke-test the API.
---

VectorX is a Python (FastAPI + SQLAlchemy/Alembic) research platform with a Vue 3 dashboard, backed by Postgres in Docker. Agent path: `stack.sh` brings the stack up, `curl` hits the API, `driver.mjs` drives the dashboard in headless Chrome and saves screenshots.

All paths are relative to the repo root (`VectorX/`).

## Prerequisites

Docker + Compose, Python 3.12+ with `.venv` (`pip install -e ".[postgres,api,dev]"`), Node >= 22 with `npm ci` done in `web/`, and `google-chrome` on PATH. (All were already present in this environment.)

## Run (agent path)

```bash
.claude/skills/run-vectorx/stack.sh up      # Postgres + migrations + API :8001 + Vite :5173 + seed demo data
.claude/skills/run-vectorx/stack.sh smoke   # prints "N experiments; ... completed" and "web 200"
node .claude/skills/run-vectorx/driver.mjs /tmp   # opens dashboard, screenshots list + first experiment detail
.claude/skills/run-vectorx/stack.sh down    # stops everything (docker volume with data is kept)
```

`driver.mjs [outDir] [baseUrl]` writes `vectorx-experiments.png` and `vectorx-experiment-detail.png` and prints the count of JS exceptions (expect 0). Look at the PNGs; the list should show a table of experiments. The driver uses `data-testid` selectors, so extend it by adding `waitFor`/`ev` calls (see `web/src/components/*.vue` for testids).

Tests: `source .venv/bin/activate && pytest -q` (389 passed, ~5 s; no DB needed).

## Run (human path)

`./scripts/demo-up.sh` then `./scripts/seed_demo.sh`, open http://localhost:5173. `stack.sh` is just those scripts plus the env fixes below.

## Gotchas

- **A system `http_proxy` breaks everything.** With `http_proxy=http://127.0.0.1:12334` set, `curl` to localhost returns 502, so `demo-up.sh` reports "API не поднялся" even though uvicorn is healthy, and aborts before starting Vite. `stack.sh` exports `no_proxy`; for manual curl do the same. Chrome gets `--no-proxy-server` in the driver.
- **Port 5432 is often taken** by a host Postgres (`bind: address already in use`). `stack.sh` defaults `VECTORX_POSTGRES_PORT=55432` and a matching `VECTORX_DATABASE_URL`. Export both yourself if you run alembic/`vectorx run` manually.
- **`seed_demo.sh` is not idempotent**: the Postgres volume survives `down`, so every `up` adds another copy of the demo experiments (38 after two seeds; ids shift). Don't hardcode experiment ids; the driver clicks the first row.
- **If `demo-up.sh` fails midway**, uvicorn may stay alive without being tracked by `.demo/api.pid`, so `down` won't kill it and the next `up` fails with "address already in use" on 8001. Free it: `kill $(ss -ltnp | grep ':8001' | grep -o 'pid=[0-9]*' | cut -d= -f2)`.
- Vite started by plain `npm run dev` binds only to `[::1]:5173`; `demo-up.sh` starts it with `--host 127.0.0.1`. Use the scripts, or open `http://localhost:5173`.
- `[data-testid="analysis-section"]` is not present on the detail page of every experiment (it did not appear for the first historical one); wait on `back-button` instead.

## Troubleshooting

- `ports are not available: ... 5432 ... address already in use` -> use `stack.sh` (port 55432).
- `GET /` returns 502 with empty body from localhost -> proxy; set `no_proxy=127.0.0.1,localhost,::1`.
- `ERROR: [Errno 98] ... ('127.0.0.1', 8001): address already in use` -> stale uvicorn, see Gotchas.

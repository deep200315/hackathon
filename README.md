# Hackstack

A production-ready hackathon starter: **Next.js** frontend, **FastAPI** backend, **Supabase** for auth/data, deployable to **Cloudflare** (Workers for the frontend, Containers for the API).

The UI follows the principles in [docs/design-guide.md](docs/design-guide.md): one teal accent, system font stack, 600-weight tight headings, pill buttons, paired hairline plus soft shadows, alternating white/grey sections. Tokens are mapped into the shadcn CSS variables in `frontend/src/app/globals.css`.

## Structure

```
.
├── docs/design-guide.md        # UI design guide
├── frontend/                   # Next.js (App Router, TS, Tailwind, shadcn/ui)
│   ├── src/app/                # layout, page, globals.css
│   ├── src/components/         # status-section, generate-card, ui/*
│   ├── src/lib/                # api.ts, supabase/{client,server}.ts
│   ├── wrangler.toml           # Cloudflare Workers (OpenNext)
│   └── open-next.config.ts
└── backend/                    # FastAPI
    ├── app/                    # main, config, db, schemas
    ├── Dockerfile
    ├── src/index.ts            # Cloudflare Worker fronting the container
    └── wrangler.toml           # Cloudflare Containers config
```

## Prerequisites

- Node 20+ and npm
- Python 3.11+
- Docker (only for deploying the backend to Cloudflare Containers or any Docker host)
- A Cloudflare account (Workers Paid plan required for Containers)

## Local development

```bash
# 1. Backend (http://localhost:8000, docs at /docs)
cd backend
cp .env.example .env
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000

# 2. Frontend (http://localhost:3000), in another terminal
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

With no keys set, everything still runs: Supabase shows "Not configured" and `/api/generate` returns a mocked response.

## Environment variables

| Variable | Where | Purpose |
|---|---|---|
| `NEXT_PUBLIC_SUPABASE_URL` | frontend | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | frontend | Supabase anon (public) key |
| `NEXT_PUBLIC_API_URL` | frontend | Backend base URL (default `http://localhost:8000`) |
| `NEXT_PUBLIC_INTERNAL_API_KEY` | frontend | Sent as `X-API-Key`. Public in the browser bundle, so treat it as a light gate, not a secret |
| `SUPABASE_URL` | backend | Supabase project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | backend | Service role key (server only, bypasses RLS) |
| `INTERNAL_API_KEY` | backend | If set, `/api/*` requires a matching `X-API-Key` |
| `OPENAI_API_KEY` | backend | Enables live structured generation; empty means mocked |
| `OPENAI_MODEL` | backend | Default `gpt-4o-mini` |

## Deploy: frontend to Cloudflare Workers

Uses [`@opennextjs/cloudflare`](https://opennext.js.org/cloudflare).

```bash
cd frontend
npx wrangler login
npm run preview   # build and run locally in the workerd runtime
npm run deploy    # build and deploy
```

`NEXT_PUBLIC_*` values are inlined at build time, so set them (in `.env.local` or the shell) before `npm run deploy`; changing them in the dashboard later has no effect on the built bundle. Server-only secrets can be set with `npx wrangler secret put NAME`, or with `[vars]` in `wrangler.toml` for non-secret values. Set `NEXT_PUBLIC_API_URL` to your deployed API URL.

## Deploy: backend to Cloudflare Containers

The container runs the FastAPI image; a small Worker (`backend/src/index.ts`) routes all requests to one named container instance.

```bash
cd backend
npm install
npx wrangler secret put INTERNAL_API_KEY
npx wrangler secret put SUPABASE_URL
npx wrangler secret put SUPABASE_SERVICE_ROLE_KEY
npx wrangler secret put OPENAI_API_KEY      # optional
npx wrangler deploy
```

Requires Docker running locally (wrangler builds and pushes the image) and a Workers Paid plan. Secrets are forwarded to the container as environment variables by the `Api` class. Check `https://<worker>.workers.dev/health` after the first request (cold start takes a few seconds). Containers are in beta; check Cloudflare docs for current limits.

## Alternative: any Docker host

```bash
cd backend
docker build -t hackstack-api .
docker run -p 8080:8080 --env-file .env hackstack-api
```

Works on Fly.io, Render, Railway, Cloud Run, etc. (they set `PORT`, which the image honours). Point `NEXT_PUBLIC_API_URL` at it and rebuild the frontend.

## Scripts

Frontend: `npm run dev | build | lint | preview | deploy | cf-typegen`. Backend Worker: `npm run dev | deploy | typecheck`.

# Deploying this fork to Vercel (free tier, $0)

Deploy target: the Next.js web app in `apps/web/` (`@opencut/web`).
No Vercel account connection exists yet — that OAuth step is Anthony's, in the Vercel app/dashboard.

## What was prepared in the fork

- `apps/web/vercel.json` (new, minimal — 3 fields, see below).
- No code changes, no `output: "standalone"` change, no new secrets.
- Known build blocker is being fixed separately: `apps/web/src/actions/keybindings/persistence.ts`
  imports `isShortcutKey` from `@/actions/keybinding` (fix in progress by another worker;
  this doc assumes it lands — do not deploy until `bun run build` passes in `apps/web/`).

## Why `apps/web/vercel.json` exists

| Field | Value | Why |
|---|---|---|
| `framework` | `"nextjs"` | Pins the Next.js preset explicitly. |
| `installCommand` | `"cd ../.. && bun install"` | **Required.** The only lockfile is the repo-root `bun.lock`; there is no lockfile inside `apps/web/`. Vercel runs install from the Root Directory, so without this it would install inside `apps/web/` and miss the workspace. Install must run at the repo root so Bun resolves the whole workspace. |
| `buildCommand` | `"bun run build"` | Runs `next build` in `apps/web/` (its `build` script). Explicit so the build stays on Bun. |

What was deliberately **not** set: `outputDirectory` (Vercel auto-detects `.next` for Next.js),
`ignoreCommand`, `bunVersion` (Bun version is already pinned by `"packageManager": "bun@1.2.18"`
in both `package.json` files).

## Layout facts

- **App root (Root Directory): `apps/web`.** The repo root has no Next.js app — deploying from
  the repo root fails ("No Next.js version detected").
- **Package manager: Bun 1.2.18**, lockfile `bun.lock` at repo root. `apps/web` has no lockfile.
- **Orchestrator is Turborepo** (`turbo.json`), not Moon — there is no `.moon/` in this repo.
  Vercel does not need Turbo; it builds `@opencut/web` directly.
- **No workspace dependencies:** `@opencut/web` imports nothing from `packages/*` or `apps/desktop`
  (desktop is a Rust/Tauri app, no `package.json`), so no shared-package build step is needed.
- **Next.js 16.1.3, React 19.** Needs Node ≥ 20.9; Vercel's default Node 22.x covers it.
  No `engines` field / `.nvmrc` — nothing to set (optionally pick 22.x in dashboard).
- **`output: "standalone"` in `apps/web/next.config.ts`: leave it.** It only affects the Docker
  build (`apps/web/Dockerfile`); Vercel builds its own serverless output and ignores it.
  Removing it would break the Docker path for no benefit.
- **Inter font (`next/font/google` in `src/app/layout.tsx`):** fetched from Google Fonts at build
  time. Fine on Vercel — the VM-proxy TLS issue does not apply there.
- **Cloudflare files are inert on Vercel:** `open-next.config.ts`, `wrangler.jsonc`,
  `preview`/`deploy` scripts target Cloudflare; Vercel ignores them.

## Environment variables — read this first

The app **cannot build with zero env vars**. `apps/web/src/env/web.ts` parses `process.env`
with Zod at import time, and the root layout (`src/app/layout.tsx`) imports it — so the parse
runs during `next build` and a missing required var fails the build. This is a real
"zero secrets" contradiction, with a $0 workaround:

**All 9 values below can be non-secret placeholders.** The editor itself is client-side /
local-first and works without any backend. Placeholders only disable the online extras
(sign-in, sounds search, blog). The Dockerfile already uses this exact pattern
("Build-time env stubs to pass zod validation").

| Variable | Value to set for a $0 deploy | Required? | What breaks with a placeholder |
|---|---|---|---|
| `NODE_ENV` | *(do not set — Vercel sets `production` automatically)* | Yes (schema enum) | — |
| `NEXT_PUBLIC_SITE_URL` | `https://<your-project>.vercel.app` (see note) | Has default `http://localhost:3000`, but **must override** or auth links point at localhost | Auth client base URL wrong |
| `NEXT_PUBLIC_MARBLE_API_URL` | `https://api.marblecms.com` | Yes, must be a URL | Blog empty |
| `DATABASE_URL` | `postgresql://user:placeholder@localhost:5432/opencut` | Yes, must start `postgres://` / `postgresql://` | Sign-in / sign-up fail (no real Postgres). DB client is lazy — never connects at build. |
| `BETTER_AUTH_SECRET` | Any random string, e.g. `placeholder-not-a-real-secret-change-before-auth` | Yes, any non-empty string | Auth unusable until a real secret + real DB |
| `UPSTASH_REDIS_REST_URL` | `http://localhost:8079` | Yes, must be a URL | Rate limiting fails |
| `UPSTASH_REDIS_REST_TOKEN` | `placeholder` | Yes, any non-empty string | Rate limiting fails |
| `MARBLE_WORKSPACE_KEY` | `placeholder` | Yes, any non-empty string | Blog renders empty (code has an empty-list fallback; build does not fail) |
| `FREESOUND_CLIENT_ID` | `placeholder` | Yes, any non-empty string | Sounds search (`/api/sounds/search`) fails |
| `FREESOUND_API_KEY` | `placeholder` | Yes, any non-empty string | Sounds search fails |

Optional (leave unset): `ANALYZE`, `NEXT_RUNTIME`.

**When real services are wanted later** (each is its own step, none needed for the editor):
real Postgres → `DATABASE_URL`; real random secret → `BETTER_AUTH_SECRET`;
Upstash Redis → `UPSTASH_*`; Marble CMS workspace key → `MARBLE_WORKSPACE_KEY`;
Freesound app credentials → `FREESOUND_*`. Set them in Vercel → Project Settings →
Environment Variables and redeploy.

**`NEXT_PUBLIC_SITE_URL` note:** `NEXT_PUBLIC_*` vars are inlined at build time. On the first
deploy you don't know the URL yet — set it to the URL Vercel assigns during import
(shown as `https://<project-name>.vercel.app`), or deploy once with a guess, then correct it
in Settings → Environment Variables and redeploy. If a custom domain is added later,
update this var to it and redeploy.

## Import steps (Anthony, in the Vercel dashboard)

Prereqs: the fork is pushed to GitHub under `ahenrich56` (repo name TBD at push time),
and your Vercel account is connected to GitHub (OAuth — only you can do this).

1. **Connect GitHub (one-time).** In Vercel: Settings → Git / or the import flow → connect the
   `ahenrich56` GitHub account and grant access to the fork repo.
2. **Add New → Project → Import Git Repository.** Pick the fork
   (`github.com/ahenrich56/<repo-name>`). Do **not** import the upstream `OpenCut-app/opencut-classic`.
3. **Framework Preset: Next.js.** Vercel should auto-detect this once the Root Directory is set;
   if it doesn't, pick Next.js manually.
4. **Root Directory: `apps/web`.** This is the #1 mistake — leaving it at the repo root fails
   the build because the repo root has no Next.js app. Type exactly `apps/web`.
5. **Enable "Include source files outside of the Root Directory in the Build Step."**
   (Project Settings → General → Root Directory section.) Required: the install command
   (`cd ../.. && bun install`) needs the repo-root `bun.lock` and root `package.json`,
   which Vercel otherwise does not upload.
6. **Build & Development Settings: leave as-is.** `apps/web/vercel.json` already supplies
   Install Command (`cd ../.. && bun install`) and Build Command (`bun run build`).
   Do not type them in the dashboard — the file wins and duplicating them risks drift.
   Output Directory: leave default (`.next`, auto-detected).
7. **Environment Variables:** add the 9 values from the table above (Production scope is enough;
   adding them to Preview too is fine). `NODE_ENV` — do not add, Vercel sets it.
8. **Deploy.** Click Deploy and watch the build log.

## What success looks like

- Build log: `bun install` at the repo root, then `next build` in `apps/web/`, ending with
  `✓ Compiled successfully` / `✓ Generating static pages` and no Zod errors.
  (If the log shows a Zod validation error naming an env var, that var is missing or malformed —
  check step 7. If it shows the `isShortcutKey` import error, the parallel fix hasn't landed yet.)
- Vercel assigns a URL like `https://<project>.vercel.app` — the editor loads there.
- Smoke test: open the URL, confirm the editor UI renders. Expect sign-in, sounds search,
  and blog to be dead/empty with placeholder env vars — that is the known $0 tradeoff, not a
  failed deploy. The Inter font loads (no font errors in the log).
- After the first deploy, if `NEXT_PUBLIC_SITE_URL` doesn't match the assigned URL, fix it in
  Settings → Environment Variables and redeploy (Deployments → ⋯ → Redeploy).

## Gotchas recap

- Root Directory `apps/web` — not the repo root. (Most common failure.)
- "Include files outside Root Directory" must be on, or `cd ../.. && bun install` has nothing to install from.
- Env vars are required at **build** time, not just runtime — a missing one fails the build with a Zod error.
- Placeholders are fine for a $0 deploy, but they are placeholders: auth/sounds/blog stay dead until real services are wired.
- `output: "standalone"` stays — Vercel ignores it, Docker needs it.
- Do not deploy from the upstream repo; deploy from the `ahenrich56` fork.

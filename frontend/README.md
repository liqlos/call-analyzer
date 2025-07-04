# Call-Analyzer Frontend

This directory contains the **Next.js 14** web UI for the Call-Analyzer system.  It provides three main pages:

| Page | Path | Purpose |
| ---- | ---- | ------- |
| **Upload** | `/upload` | Upload one or many audio files and monitor transcription / diarization progress. |
| **Search** | `/search` | Perform semantic search over completed transcriptions. |
| **Speakers** | `/speakers` | Manage known speakers (rename, add metadata). |

---

## Development

```bash
# from repository root
pnpm install          # or npm / yarn
pnpm --filter frontend dev
```

A dev server will start on `http://localhost:3000` with hot-reload.

**Env vars** (create `.env.local`):

```ini
NEXT_PUBLIC_API_URL=http://localhost:8000   # backend FastAPI base
```

If you run via `docker compose up`, the env is injected automatically.

---

## Production / Docker

The production Dockerfile builds a standalone Next.js bundle and uses `node server.js` as the entry-point (matching the backend health-check logic).

```bash
# rebuild only the frontend service
docker compose build frontend
# or build & run everything
docker compose up -d --build
```

The container listens on port **3000** and waits for the backend service to be **healthy** before starting.

---

## Useful Scripts

| Command | Description |
| ------- | ----------- |
| `pnpm dev` | Start dev server with hot-reload |
| `pnpm build` | Build production bundle (standalone mode) |
| `pnpm start` | Run the standalone bundle locally |
| `pnpm lint` | Run ESLint (disabled during Docker production build to speed up CI) |

---

## Project Conventions

* API helpers live in `src/lib/api.ts`.
* Global state is managed with **Zustand** (`src/store/`).
* TailwindCSS is used for styling; custom components in `src/components/`.

See the backend `README.md` and OpenAPI spec for the complete API surface.

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

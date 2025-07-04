# Call Analyzer — Frontend

Next.js 15 / React 19 UI for the Call Analyzer backend.

| Page | Path | Purpose |
|------|------|---------|
| Home | `/` | Library of processed calls with search |
| Upload | `/upload` | Batch upload and transcription progress |
| Speakers | `/speakers` | Manage known speakers |
| Settings | `/settings` | Whisper model, language, HuggingFace token |

## Development

```bash
npm install
npm run dev
```

Dev server runs on http://localhost:3000 with hot reload. The backend URL is taken from `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`) — set it in `.env.local` if the backend runs elsewhere:

```ini
NEXT_PUBLIC_API_URL=http://localhost:8000
```

## Production

The Dockerfile builds a standalone Next.js bundle served by `node server.js`. From the repository root:

```bash
docker compose up -d --build frontend
```

API helpers live in `src/lib/api.ts`, shared audio state in `src/contexts/AudioContext.tsx`, components in `src/components/`.

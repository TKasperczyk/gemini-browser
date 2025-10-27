# Gemini Browser UI

This workspace contains the Svelte 5 front‑end that pairs with the FastAPI backend in the repository root. It replaces the legacy static dashboard with real‑time status indicators, confirmation handling, and action history for the Gemini Computer Use pilot.

## Local development

```bash
pnpm install
pnpm run dev
```

The dev server listens on <http://localhost:5173>. Keep the FastAPI app running (`uvicorn app.main:app --reload`) so the WebSocket bridge at `/ws` stays available while you iterate.

### Quality gates

- `pnpm run guard:derived` — custom check that enforces consistent `$derived` usage with Svelte 5’s reactivity helpers.
- `pnpm run check` — runs the guard, `svelte-kit sync`, and `svelte-check` for type safety.
- `pnpm run lint` / `pnpm run format` — ESLint and Prettier with the project presets.

## Production build

```bash
pnpm run build
```

The optimized assets land in `ui/build/`. The Python backend serves `index.html`, the hashed bundle under `/_app`, and configuration assets under `/config`.

## Project layout

- `src/routes/+page.svelte` — main dashboard shell and interaction logic.
- `src/lib/components` — reusable UI building blocks (chat log, action log, confirmation panel, etc.).
- `src/lib/client` — WebSocket connection manager and event typings.
- `static/` — files copied verbatim into the Vite output (including default task templates).

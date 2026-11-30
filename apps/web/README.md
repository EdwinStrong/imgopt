# imgopt web

Astro 7 static site with one React 19 island. No client router: the uploader
state must survive while the job is being polled.

## Commands

```bash
pnpm install
pnpm --filter @imgopt/web types:api   # from packages/contracts/openapi.json
pnpm --filter @imgopt/web dev
pnpm --filter @imgopt/web build
pnpm --filter @imgopt/web check
pnpm --filter @imgopt/web test
```

The dev server proxies `/api` to `http://localhost:8000`, so the browser stays
same-origin and the uploader exercises the real API. The API's `local` profile
stores the upload on disk; a deployed development environment runs the Rust
worker.

## Environment

`PUBLIC_TURNSTILE_SITE_KEY` is required. `PUBLIC_API_BASE_URL` defaults to an
empty string (same-origin). Both are read from the repo root `.env` during local
development and from the workflow environment during deploys.

## Accessibility

- Native `<progress>` with a single polite status region; completion never steals
  focus.
- Native file input inside its label; drag and drop is an enhancement.
- One alert per page for failures; focus moves to the alert after a failed submit.
- 48 px minimum targets, visible focus, reduced-motion support, and no
  third-party fonts.

# 0004 — Static Astro with a single React island

- Status: Accepted
- Date: 2026-11-29

## Context

The landing page is mostly static copy and legal pages. The uploader needs
client state, XHR progress, Turnstile and polling. A full SPA would add client
routing and hydration cost for no benefit.

## Decision

Astro 7 with `output: "static"` and one React 19 island (`client:load`). No
Astro adapter, no `ClientRouter` on the uploader page, and no nanostores. A pure
reducer owns the uploader state.

## Consequences

- The hero, legal pages and SEO content ship as HTML.
- The island is the only JavaScript that can block interaction; its size is a
  budget (< 60 KB gzip).
- The uploader state survives navigation only through `sessionStorage` (job id)
  and a server poll; there is no client router to remount it.
- i18n is two static trees (`/es/`, `/en/`) rather than runtime translation.
